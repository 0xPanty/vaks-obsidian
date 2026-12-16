"""Optional, offline Chinese-to-English query rewriting. The output is never evidence."""
from __future__ import annotations
import hashlib
import re
import numpy as np
from .common import ROOT,IntegrityError,read_json
from .language import norm

ASSETS=ROOT/"models/mt"


class Translator:
    def __init__(self,threads=2):
        import sentencepiece
        import onnxruntime as ort
        info=read_json(ASSETS/"sources.json")
        if info["revision"]!="39d480d52a9ea3065a1f117adfe4dbc55de10e6f":
            raise IntegrityError("unexpected query translator")
        for f in info["files"]:
            path=ASSETS/f["rfilename"].split("/")[-1]
            if path.is_symlink() or path.stat().st_size!=f["size"]:
                raise IntegrityError("translation model size mismatch")
            if "lfs" in f:
                with path.open("rb") as stream:
                    valid=hashlib.file_digest(stream,"sha256").hexdigest()==f["lfs"]["sha256"]
            else:
                raw=path.read_bytes()
                valid=hashlib.sha1(("blob %d\0"%len(raw)).encode()+raw).hexdigest()==f["blobId"]
            if not valid:
                raise IntegrityError("translation model hash mismatch")
        self.spm=sentencepiece.SentencePieceProcessor(model_file=str(ASSETS/"source.spm"))
        self.target=sentencepiece.SentencePieceProcessor(model_file=str(ASSETS/"target.spm"))
        self.ids=read_json(ASSETS/"vocab.json")
        self.vocab={v:k for k,v in self.ids.items()}
        cfg=ort.SessionOptions()
        cfg.intra_op_num_threads=threads
        cfg.inter_op_num_threads=1
        for kind in ("inter","intra"):
            cfg.add_session_config_entry("session."+kind+"_op.allow_spinning","0")
        session=lambda name:ort.InferenceSession(str(ASSETS/(name+"_quantized.onnx")),cfg,providers=["CPUExecutionProvider"])
        self.enc=session("encoder_model")
        self.dec=session("decoder_model_merged")
        self.past=[i.name for i in self.dec.get_inputs() if i.name.startswith("past_key_values")]
        self.output=[i.name for i in self.dec.get_outputs() if i.name.startswith("present")]
        if len(self.output)!=len(self.past) or len(self.output)!=24:
            raise IntegrityError("unexpected translation graph")

    def translate(self,text,max_steps=112):
        if not re.search(r"[\u3400-\u9fff]",text):
            return text
        tokens=self.spm.encode(norm(text),out_type=str)
        ids=np.array([[self.ids.get(w,1) for w in tokens[:280]]+[0]],dtype=np.int64)
        mask=np.ones_like(ids)
        states=self.enc.run(None,dict(input_ids=ids,attention_mask=mask))[0]
        feed=dict(encoder_attention_mask=mask,encoder_hidden_states=states)
        dummy=np.zeros((1,8,0,64),dtype=np.float32)
        feed.update({name:dummy for name in self.past})
        generated=[]
        token=65000
        for i in range(min(max_steps,2*len(tokens)+24)):
            feed["input_ids"]=np.array([[token]],dtype=np.int64)
            feed["use_cache_branch"]=np.array([bool(i)],dtype=np.bool_)
            logits,*cache=self.dec.run(None,feed)
            scores=logits[0,-1,:65000]
            if not np.isfinite(scores).all():
                raise IntegrityError("invalid translation logits")
            token=int(np.argmax(scores))
            if token==0:
                break
            if i>=6 and generated[-6:-3]==generated[-3:] and generated[-3]==token:
                break
            generated.append(token)
            for name,arr in zip(self.output,cache):
                if not i or ".decoder." in name:
                    feed[name.replace("present.","past_key_values.")]=arr
        pieces=[self.vocab.get(w,"") for w in generated if w>1]
        return self.target.decode(pieces)

