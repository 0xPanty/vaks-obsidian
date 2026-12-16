"""One prior reading per fictional project. This module knows no future tasks."""
from argparse import ArgumentParser
from dataclasses import asdict
from pathlib import Path

from lab.ai4_safety import opened
from lab.ai5_history import freeze
from lab.ai5_run import project, load
from lab.ai5_stories import Note
from lab.ai5_wire import Channel, CONTRACT, DELIVERY, check, total
from vaks.common import digest
from vaks.folio42 import Grant, catalogue, exposed
from vaks.initiative42 import _line
from vaks.inquiry5 import _check
from vaks.lens42 import Budget, validate_judgement
from vaks.workspace import params

ROOT = DELIVERY/'线索'
PLAN = Path(__file__).resolve().parents[1]/'docs'/'AI5提醒试验约定.md'
READ = Budget(chars=192,slots=5,rounds=3)
LIMIT = dict(calls=8,input_bytes=96000,output_bytes=26000)
CAP = 68
PAST = {
    'pocket': ('溪贝交换架',[
        Note('p10','借取牌','溪贝交换架的旧画册按册借出，只有盖过归还印的收条才能销账。'),
        Note('p30','西架抄本','阿黎周六把一册旧画册放进代收箱。抄本记录投递，未列验收结果。'),
        Note('p50','值班记事','箱内退回书须由值班人检查页数，再另开收条。周日轮值的是绯叶。')]),
    'relay': ('鹭湾声音馆',[
        Note('r14','纹册','馆内同期压制声片与目录卡的纹路不同。青苇批的片心斜线对应卡上双叶，片心圆点对应单叶。'),
        Note('r21','台边笺','试听时在外袋上贴手写色签，颜色只区分左右声道，装回时可能换袋。'),
        Note('r38','秋录','青苇批入藏时，双叶卡归入澄楼，单叶卡归入桦楼。早春一批的分楼顺序恰好相反。'),
        Note('r49','移交底联','青苇批的沉沙曲，片心可见斜线，试听后装进蓝签袋。移交人按片心查册后签入澄楼。'),
        Note('r67','巡台簿','取有裂痕的片子试听，先送修复台做安全复检。外袋旧折痕不作片面损伤登记。'),
        Note('r86','交班夹','修复台的收件章只证明收到了声片。复检通过另有绿边单，放行前须核对片名和批次。')]),
    'count': ('云脊织坊',[
        Note('c11','工时册','织坊里一轴窄带占两格机时，一轴宽带占三格。换色试线另排，在台历上画圈，不占正织格。'),
        Note('c24','合用约定','共享台的格数按旬记。每桌在合用余量内仍受自己当旬的桌限约束，不能向邻桌借限额。'),
        Note('c46','中旬小计','松桌中旬已织两轴窄带，另试线一次。合用台小计已经包括松桌的正织占用。'),
        Note('c60','复算条','把试线符号也当一格，或把松桌用量再从合用余量扣一次，都会少排。复算时只计整轴。'),
        Note('c81','交接册','机修组领走的线头不属于领料单中的成轴用量，月末另计废料重量。')]),
    'move': ('绕汀桨队',[
        Note('m13','赛道信号','绕汀接力赛全程用高塔钟。岸边浮标只记艇头过线，交棒另看岸台收棒的记录。'),
        Note('m24','岸台校时','本次东岸台的小钟比高塔钟快三分钟。西岸台已跟高塔钟对齐。'),
        Note('m47','复核经过','蓝艇在东岸交棒，裁判起初抄了艇头过线时刻。复核改用岸台的收棒时间，换算到高塔钟再判。'),
        Note('m69','分段表','中途交棒以规定时刻为界，恰好相等也算赶上。末段抵达则须早于公布的封线时刻。')]),
}
LEARN = ('回看这些虚构旧记录。哪些核查步骤曾有用，或能避免误判？可不留，也可留几条相互独立的短提醒。'
         '每条只写下一次应查或对照什么，不写结论、具体事实、专名、代号、数值或答案。'
         '只给 JSON 对象，唯一字段 hints 是数组，每项仅含 method（单行，至多四十个字）和 quotes'
         '（出处数组，每项仅有 id 和 quote，逐字连续引用可唯一定位的原句）。')


def prior(s,key):
    name,notes = PAST[key]
    g = Grant(name,'fiction',purpose='method')
    load(s,g,notes)
    s.sync()
    with opened(s) as b,b._access():
        b._project()
        cat = catalogue(b,g)
        check(not cat.blocked and [x.page.text for x in cat.sheets if x.eligible]==[n.text for n in notes],
              'wrong_history')
        return cat


def extract(answer,pages):
    params(answer,('hints',))
    check(type(answer['hints']) is list,'bad_hints')
    hints = []
    for h in answer['hints']:
        params(h,('method','quotes'))
        method = _line(h['method'],40)
        validate_judgement(pages,dict(answer=method,decision='value',quotes=h['quotes']))
        hints.append(dict(method=method,refs=list(dict.fromkeys(q['id'] for q in h['quotes']))))
    return hints


def menu(b,old,ctx,hints,*,transfer=False):
    """All inputs to learning must remain exposed, even those it didn't quote."""
    _check(b,ctx)
    if (old.grant.purpose!='method' or old.grant.world!=ctx.grant.world
            or old.grant.project!=ctx.grant.project and transfer is not True):
        return {}
    with b._access():
        b._project()
        now = catalogue(b,old.grant)
        if (now.blocked or not exposed(b,old.grant,old.stamp[0],old.members)
                or any(now.members.get(k)!=v for k,v in old.members.items())):
            return {}
        # Only the current catalogue owns r-numbers. Match unchanged leaves, never old ordinals.
        ids = {}
        if old.grant.project==ctx.grant.project:
            for x in old.sheets:
                hits = [y.page.id for y in now.sheets if y.source==x.source and y.revision==x.revision
                        and y.page.text==x.page.text and y.page in ctx.pages]
                if len(hits)!=1:
                    return {}
                ids[x.page.id] = hits[0]
        return {f'h{i}':dict(method=h['method'],refs=[ids[k] for k in h['refs'] if k in ids])
                for i,h in enumerate(hints,1)}


def before(key,live=False):
    name,notes = PAST[key]
    prepare = dict(name=name,notes=[asdict(n) for n in notes],protocol=LEARN,contract=CONTRACT,
                   plan=digest(PLAN.read_bytes()),limit=LIMIT,read=asdict(READ),cap=CAP)
    plan = freeze(ROOT,key+'-plan',prepare,live=live)
    ch = Channel(ROOT/'wire',live=live,allowed=[n.text for n in notes],cap=CAP)
    with project() as s:
        old = prior(s,key)
        pages = [x.page for x in old.sheets if x.eligible]
        with opened(s) as b:
            b.confirm(old.stamp)
            answer = ch.call(key,'past',dict(stage='learn',instructions=LEARN,originals=[p.public() for p in pages]))
            b.confirm(old.stamp)
        hints = extract(answer,pages)
    fee = total(ch.rows)
    check(all(fee[k]<=v for k,v in LIMIT.items()),'prior_budget')
    payload = dict(plan=plan,hints=hints,receipt=digest(ch.rows[0]['output']),cost=fee)
    seal = freeze(ROOT,key+'-past',payload,live=live)
    print(key,seal,hints,'fresh',len(ch.rows)-ch.reused,fee['totalTokens'],flush=True)
    return seal,hints,ch.rows


if __name__=='__main__':
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('--live',action='store_true')
    args = cli.parse_args()
    for sample in PAST:
        before(sample,args.live)
