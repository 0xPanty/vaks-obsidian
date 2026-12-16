"""Small foreground demo. Only disposable fictional notes, no service by default."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
import json

from lab.scenario42 import sandbox
from lab.discovery_read42 import Playback
from vaks.ai3 import run
from vaks.initiative42 import _stdin, NO_AUTHORITY
from vaks.learning import require
from vaks.notebook import Book
from vaks.workspace import Workspace

BEFORE = {
    'dock':'溪园童书节北台只在上午演示纸船。已经报名的社团可以在现场领一套折纸材料。',
    'hour':'溪园童书节南台下午只展出成品，不安排任何现场制作。',
    'plan':'溪园童书节的鹭羽社原定周六上午参加北台纸船活动，需要带材料吗还没确定。',
    'brochure':'溪园童书节报名处用红色桌布，纸质节目单在入口取。',
    'sketch':'溪园周末速写班的北台在另一个场馆，提供画笔和速写本。',
    'studio':'岭南折纸社去年曾在礼堂开设纸船讲座。',
    'shirt':'鹭羽社志愿者开工前在管理室领取背心。',
    'music':'鹭羽社每周二晚排练合唱。新成员可以向领队借用曲谱。',
    'boat':'回湖小学的纸船展览邀请家长出席。',
    'poster':'市图书馆童书节的折纸海报由南山美术组绘制。',
    'photo':'纸船和剪纸作品展示的照片由小组长归档。'
}
ARRIVAL = {
    'ok':'溪园童书节回执，鹭羽社报名本周六上午北台纸船活动成功。',
    'notice':'溪园童书节主办方通知，本周六上午北台只展示纸船，不再发放材料，报名成功的社团也要自备纸张。',
    'label':'花市义卖摊本周六更换价格标签，收摊时请把标签装回信封。'
}
ASK = '鹭羽社本周六上午参加溪园童书节北台的活动，需要自备纸张吗？'


def run_scene(reader):
    with sandbox(domain='见闻') as s:
        for k,t in BEFORE.items():
            s.put(k,t)
        s.sync()
        for k,t in ARRIVAL.items():
            s.put(k,t)
        revision = s.sync()['revision']
        with Workspace.open(s.run,semantic='off') as ws:
            b = Book(ws,s.domain)
            first = run(b,dict(operation='discover',revision=revision,method='active'),reader)
            answer = run(b,dict(operation='ask',question=ASK,links=first.get('links',[])),reader)
            direct = run(b,dict(operation='find',question=ASK),reader)
        require(not s.call('status')['cards'], '多出了知识卡。')
    report = first.get('report',first)
    proposals = []
    for item in report['findings']:
        src = item.get('review', item)
        proposals.append(dict(kind=item['kind'], idea=src['idea'], uses=item.get('uses',{}),
                              sources={k:r['doc_id'] for k,r in src.get('evidence',{}).items()}))
    require(not any(row[k] for row in [first, answer, direct] for k in NO_AUTHORITY),
            '只读入口授予了事实权限。')
    return dict(sources=len(BEFORE)+len(ARRIVAL), changed=len(ARRIVAL), status=report['status'],
                proposals=proposals, cost={k:v for k,v in report['cost'].items() if k!='model_ms'},
                normal=direct.get('direct',[]), selected=[r['doc_id'] for r in answer.get('anchors',{}).values()],
                added=answer.get('added',[]), state=answer['status'], draft=answer.get('draft'),
                displaced=answer.get('displaced',[]))


def replay():
    raw = Path(__file__).with_name('discovery_batch42.json').read_bytes()
    require(sha256(raw).hexdigest() ==
            'b4a17ba11c9148d0bc7cb82aa0d5aaa5ae54e7d0f1029609397e1c62fb4a2390',
            '同批记录已变化。')
    reader = Playback(json.loads(raw))
    result = run_scene(reader)
    reader.finish()
    return result


def main():
    parser = ArgumentParser(description='同批报名与例外。默认只做本地重放。')
    parser.add_argument('--live',action='store_true',help='使用标准输入的本机阅读器，无网络调用。')
    args=parser.parse_args()
    if args.live:
        result = run_scene(_stdin)
    else:
        result = replay()
    print(json.dumps(dict(question=ASK,result=result),ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
