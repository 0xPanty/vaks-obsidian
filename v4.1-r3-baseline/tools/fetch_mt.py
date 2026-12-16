"""Optional one-time download of fixed public translation-model files, with no note access."""
from pathlib import Path
import hashlib,json,subprocess,os,tempfile
ROOT=Path(__file__).resolve().parents[1]/'models'/'mt'
def main():
    os.umask(0o077)
    src=json.loads((ROOT/'sources.json').read_bytes())
    assert src['name']=='Xenova/opus-mt-zh-en'
    assert src['revision']=='39d480d52a9ea3065a1f117adfe4dbc55de10e6f'
    for row in src['files']:
        name=row['rfilename']
        target=ROOT/Path(name).name
        def valid(p):
            if not p.is_file() or p.stat().st_size!=row['size']:return False
            if "lfs" not in row:
                git_blob=("blob %d\0"%row["size"]).encode()+p.read_bytes()
                return hashlib.sha1(git_blob).hexdigest()==row["blobId"]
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
