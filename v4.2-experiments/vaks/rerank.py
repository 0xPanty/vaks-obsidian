"""Optional local cross-encoder. No network access or auto-download.

Cache keys bind the ordered inputs, model, tokenizer, and dynamic batch policy.
Logits are ordering signals only and must not be treated as evidence of truth.
"""
from __future__ import annotations
import hashlib
import os
from pathlib import Path

import numpy as np

from .common import ROOT, IntegrityError, canonical, digest, open_db

WEIGHTS = "1825907d6c1a9001ff78124780bbde20a614a8c3df3b63409cf3c72c6fe5c8b4"
VOCAB = "62c24cdc13d4c9952d63718d6c9fa4c287974249e16b7ade6d5a85e7bbb75626"
FOLDER = ROOT / "models/rerank"
LIMIT=448
BATCH=4
SPEC=digest(canonical([WEIGHTS,VOCAB,LIMIT,BATCH,"pair-v1"]))


class Reranker:
    def __init__(self, threads=2, cache:Path|None=None):
        os.environ.setdefault("TOKENIZERS_PARALLELISM","false")
        from tokenizers import Tokenizer
        import onnxruntime as ort
        model=FOLDER/"model_qint8_arm64.onnx"
        tokenizer=FOLDER/"tokenizer.json"
        for p,h in ((model,WEIGHTS),(tokenizer,VOCAB)):
            with p.open("rb") as f:
                if hashlib.file_digest(f,"sha256").hexdigest()!=h:
                    raise IntegrityError("invalid local cross-encoder file")
        opts=ort.SessionOptions()
        opts.intra_op_num_threads=threads
        opts.inter_op_num_threads=1
        opts.add_session_config_entry("session.intra_op.allow_spinning","0")
        opts.add_session_config_entry("session.inter_op.allow_spinning","0")
        self.session=ort.InferenceSession(str(model),opts,providers=["CPUExecutionProvider"])
        self.inputs={x.name for x in self.session.get_inputs()}
        self.tokenizer=Tokenizer.from_file(str(tokenizer))
        self.tokenizer.enable_padding(pad_id=1,pad_token="<pad>")
        self.tokenizer.enable_truncation(max_length=LIMIT)
        self.cache=open_db(cache) if cache else None
        if self.cache is not None:
            self.cache.execute("CREATE TABLE IF NOT EXISTS logits(k TEXT PRIMARY KEY,h TEXT,data BLOB)")

    def score(self,pairs:list[tuple[str,str]]) -> np.ndarray:
        scores=[]
        for a in range(0,len(pairs),BATCH):
            batch=pairs[a:a+BATCH]
            k=digest(canonical([SPEC,batch]))
            raw=None
            if self.cache is not None:
                row=self.cache.execute("SELECT data,h FROM logits WHERE k=?",(k,)).fetchone()
                if row and digest(row["data"])==row["h"] and len(row["data"])==len(batch)*4:
                    raw=row["data"]
            if raw is not None:
                scores.extend(np.frombuffer(raw,dtype="<f4"))
                continue
            x=self.tokenizer.encode_batch(batch)
            inputs={"input_ids":np.asarray([e.ids for e in x],dtype="int64"),
                    "attention_mask":np.asarray([e.attention_mask for e in x],dtype="int64"),
                    "token_type_ids":np.asarray([e.type_ids for e in x],dtype="int64")}
            logits=self.session.run(None,{name:inputs[name] for name in self.inputs})[0]
            if logits.size!=len(batch) or not np.isfinite(logits).all():
                raise IntegrityError("reranker model shape or logits invalid")
            part=logits.reshape(-1).astype("<f4")
            scores.extend(part)
            if self.cache is not None:
                raw=part.tobytes()
                self.cache.execute("INSERT OR REPLACE INTO logits VALUES (?,?,?)",(k,digest(raw),raw))
        return np.asarray(scores,dtype=np.float32)

    def close(self):
        if self.cache is not None:
            self.cache.close()
            self.cache=None

