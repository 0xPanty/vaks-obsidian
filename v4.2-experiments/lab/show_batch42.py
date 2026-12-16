"""Build a self-contained, read-only walkthrough from exact AI2 development replays."""
from argparse import ArgumentParser
import json
from pathlib import Path

from lab.batch_challenge42 import readers, selection
from lab.batch_recheck42 import recheck
from lab.try_batch42 import replay, replay_large, replay_transfer
from lab.verify_batch42 import verify_readers, verify_selection
from vaks.learning import require

HERE=Path(__file__).parent
OUTPUT=HERE.parent/'试用批量联想.html'
TITLES=(
    '白帆社还能凭确认函入馆吗？','17 位演员能全部从侧门登场吗？','观察队集合了，路就能走吗？',
    '纸艺工具能解决舞台换景的麻烦吗？','今晚的展板放得下吗？','合奏时间还差多久？',
    '南门明天开还是关？','交了申请就能上天台吗？','靠窗的几条记录有联系吗？',
)


def example(record):
    result=record['output']
    draft=result['groups'][0]['draft']
    source=[row for row in record['trace'] if row['stage']=='source']
    originals={tag:dict(text=ref['text'],file=ref['relative_path'],line=ref['start'],
                        reason=draft['basis'][tag]) for tag,ref in draft['evidence'].items()}
    screened=[dict(text=row['text'],reason=draft['apart'][t],quote=draft['screen_quotes'][t])
              for t,row in draft['considered'].items() if t.startswith('X')]
    updates=result['groups'][0]['update']
    checks=[] if not updates else [
        dict(text=r['citation']['text'],quote=r['quote'],verdict=r['verdict'],reason=r['reason'])
        for r in updates['checks'].values()]
    return dict(raw=record['inputs'],calls=sum(result['calls'].values()),controls=record.get('controls',[]),
                size=sum(result['input_bytes'].values()),parts=result['input_bytes'],
                opinions=[dict(text=x['rows']['C']['text'],first=x['answer'].get('idea',x['answer'].get('reason')),
                               rows=[row['text'] for tag,row in x['rows'].items() if tag!='C'])
                          for x in source],originals=originals,screened=screened,updates=checks,
                result={k:draft[k] for k in ('idea','risk','scope','check')},coverage=draft['coverage'])


def payload():
    scores=verify_readers()
    for title,item in zip(TITLES,scores['cases'],strict=True):
        item['title']=title
    checks=recheck()
    short,detail,full=(checks[k] for k in ('V','U','S'))
    result=detail['ideas'][0]
    studio=dict(originals=result['evidence'],result=result,calls=detail['calls'],size=detail['size'],
                short=short,notices=[r['source'] for r in detail['trace'][:2]],
                parts=dict(source=sum(r['size'] for r in detail['trace'][:2]),joint=detail['trace'][2]['size']))
    return dict(**scores,walks=[example(replay_large()),example(replay()),example(replay_transfer()),studio],
                follow=dict(calls=full['calls'],size=full['size'],ideas=full['ideas'],
                            bridge=full['trace'][2]['source'],seed_size=full['trace'][4]['size']),
                selection=verify_selection(),challenge=dict(**readers(),selection=selection()))


def render(data):
    tpl=(HERE/'batch42.html').read_text(encoding='utf-8')
    require(tpl.count('__PAYLOAD__')==1,'缺少回放数据位置。')
    raw=json.dumps(data,ensure_ascii=False,allow_nan=False,separators=(',',':'))
    return tpl.replace('__PAYLOAD__',raw.replace('<','\\u003c').replace('>','\\u003e')
                       .replace('&','\\u0026').replace('\u2028','\\u2028').replace('\u2029','\\u2029'))


if __name__=='__main__':
    p=ArgumentParser(description=__doc__)
    p.add_argument('--check',action='store_true')
    args=p.parse_args()
    html=render(payload()).encode('utf-8')
    if args.check:
        require(OUTPUT.read_bytes()==html,'离线页与重新检索的结果不同。')
        print('四个批量案例、借纸回查、63 份单件对照及选段复测均与离线页一致。')
    else:
        OUTPUT.write_bytes(html)
        print('已生成',OUTPUT.name)
