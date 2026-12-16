"""Implementation-informed counterfactuals, separate from all 24 sealed questions."""
from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE))
from lab.phrases41 import snapshot,probe,hash_file

subject='岩海工坊'
fixtures=[
    ('direction','开课前3天','退款','在开课前3天可以申请退款','在开课后3天可以申请退款吗'),
    ('negation','在场家长','领用','在场家长签名可以领用材料','在场家长不签名可以领用材料吗'),
    ('quantity','材料','材料','课程人数为3人，每人可领2件材料','课程人数为2人，每人可领3件材料吗'),
    ('association','登记日','午餐','上午和下午入校都要登记，上午来访者可以领取午餐','下午来访者可以领取午餐吗'),
]


def main():
    engine=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else BASE
    sys.path.insert(0,str(engine))
    start=snapshot(engine)
    rows=[]
    for key,scope,topic,rule,question in fixtures:
        full=subject+rule+'。'
        d=dict(subject=subject,scope=subject+scope,topic=topic,statement=full,exceptions='无',
            reason='按该活动适用的办法逐项复核。',a=full,b=subject+'本次活动遵照该办法执行。',
            questions=[['P','same',subject+rule+'吗？'],['N','different',subject+question+'？']])
        with TemporaryDirectory(prefix='vaks41-boundary-') as folder:
            observed=list(probe(dict(domain='活动'),d,Path(folder)))
        rows.append(dict(kind=key,spec=d,observed=observed))
    assert snapshot(engine)==start
    print(json.dumps(dict(snapshot=start,driver=hash_file(Path(__file__)),results=rows),
                     ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
