"""Rebuild the small offline POS table from jieba's published MIT sdist. No package execution."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import tarfile
from urllib.request import urlopen
from collections import Counter

URL='https://files.pythonhosted.org/packages/c6/cb/18eeb235f833b726522d7ebed54f2278ce28ba9438e3135ab0278d9792a2/jieba-0.42.1.tar.gz'
SHA='055ca12f62674fafed09427f176506079bc135638a14e23e25be909131928db2'
if __name__=='__main__':
    data=urlopen(URL,timeout=30).read()
    if sha256(data).hexdigest()!=SHA:
        raise ValueError('Unexpected jieba release')
    with tarfile.open(fileobj=BytesIO(data)) as t:
        table=t.extractfile('jieba-0.42.1/jieba/dict.txt').read()
        print([n for n in t.getnames() if n.lower().endswith('license')],sha256(table).hexdigest())
        labels={}
        for row in table.decode().splitlines():
            word,count,tag=row.split()
            if len(word)>4 or not re.fullmatch(r'[\u3400-\u9fff]+',word):
                continue
            if tag in {'v','p','d','c','r','u','y','e','ul','uj','uv','uz','ud','ug'}:
                labels[word]=tag
        print(Counter(labels.values()))
        print({s:labels.get(s) for s in '可以 申请 打卡 预约 入场 进场 访客 亲属 陪同 同行 旁听 外聘 临时 代理 免交 要求 能 交 拿 带 是 得 要 还有 直接 旁观 改用 现场 退出 领取'.split()})
        path=Path(__file__).resolve().parents[1]/'vaks'
        (path/'jieba-pos.json').write_text(json.dumps(labels,ensure_ascii=False,sort_keys=True,separators=(',',':')))
        # The sdist omits the license file. Use the copyright holder's repository.
        license_data=urlopen('https://raw.githubusercontent.com/fxsjy/jieba/master/LICENSE',timeout=20).read()
        assert sha256(license_data).hexdigest()=='18ba0984839f85853b29fadaf992f7dba8fd0ca0fbeae34de2b8735222dc7a37'
        (path/'jieba-LICENSE.txt').write_bytes(license_data)
