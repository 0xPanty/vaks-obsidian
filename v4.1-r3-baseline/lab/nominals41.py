"""Build the optional offline 2-4 character nominal supplement from jieba's MIT sdist.
Only run when regenerating the vocabulary. Does not execute upstream code.
"""
from io import BytesIO
from hashlib import sha256
from pathlib import Path
import re
import tarfile
from urllib.request import urlopen
from zlib import compress
from lab.lexicon41 import URL, SHA

if __name__=='__main__':
    with urlopen(URL,timeout=60) as stream:
        data=stream.read()
    if sha256(data).hexdigest()!=SHA:
        raise ValueError('unexpected dictionary source')
    with tarfile.open(fileobj=BytesIO(data)) as archive:
        table=archive.extractfile('jieba-0.42.1/jieba/dict.txt').read().decode()
    candidates=set()
    for row in table.splitlines():
        word,_,tag=row.split()
        if tag in {'n','a'} and re.fullmatch('[\u3400-\u9fff]{2,4}',word):
            candidates.add(word)
    body='\n'.join(sorted(candidates)).encode()
    packed=compress(body,9)
    Path(__file__).resolve().parents[1].joinpath('vaks/jieba-nominal.zlib').write_bytes(packed)
    print(len(candidates),len(body),sha256(body).hexdigest(),len(packed),sha256(packed).hexdigest())
