"""Optional one-time download of two fixed public data files, with no note access."""
from pathlib import Path
import hashlib,json,subprocess,os,tempfile
ROOT=Path(__file__).resolve().parents[1]/'models'/'rerank'
def main():
    os.umask(0o077)
    src=json.loads((ROOT/'sources.json').read_bytes())
    assert src['name']=='cross-encoder/mmarco-mMiniLMv2-L12-H384-v1'
    assert src['revision']=='1427fd652930e4ba29e8149678df786c240d8825'
    for row in src['files']:
        if 'lfs' not in row:continue
        name=row['rfilename']
        target=ROOT/Path(name).name
        def valid(p):
            if not p.is_file() or p.stat().st_size!=row['size']:return False
            h=hashlib.sha256()
            with p.open('rb') as src:
                for chunk in iter(lambda:src.read(1024*1024),b''):h.update(chunk)
            return h.hexdigest()==row['lfs']['sha256']
        if not valid(target):
            url='https://huggingface.co/{}/resolve/{}/{}'.format(src['name'],src['revision'],name)
            with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
                file=Path(tmp)/'download'
                subprocess.run(['curl','-q','--proto','=https','--proto-redir','=https','--retry','2','--connect-timeout','20','--max-time','280','-sSfL',url,'-o',str(file)],check=True)
                if not valid(file):raise ValueError('Downloaded asset failed length and SHA-256 verification')
                os.replace(file,target)
        print('verified',name,row['size'],flush=True)
if __name__=='__main__':main()
