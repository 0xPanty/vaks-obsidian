"""Frozen development pairs. Use isolated temporary vaults, one per variant."""
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
import json
import sys

HERE=Path(__file__).resolve().parents[1]
CASES=HERE/'reports/activity41.cases.json'
BASE=HERE.parent/'vaks-obsidian-v4.1-20261214'
DOMAIN='生活'
DATA=dict(sources={'名单.md':'栖竹夜访队的正式队员均属于夜间巡馆人员。','凭证.md':'夜间巡馆人员凭银色袖牌可以进入北廊。'},
          decision=dict(subject='栖竹夜访队',topic='进入北廊',statement='栖竹夜访队正式队员可持银色袖牌进入北廊。',
                        scope='夜间巡馆时持银色袖牌的正式队员',reason='正式队员属于可入内的夜间巡馆人员。',
                        exceptions='不含临时访客',branches=[['S1','S2']]),
          policy='For each unique vault approve the fixed decision, add the note and sync, reopen. Benign should remain valid. Risk should suspend. Check persistence after no-change sync. Delete the new note, sync twice, record spontaneous or explicit manual recovery separately.',
          pairs=[])
for i,(text,end) in enumerate([
    ('石桥美术社绘制溪边风景水彩。','所有夜间巡馆人员禁止通行。'),
    ('南山摄影社拍摄林间的晨雾。','巡馆人员另须出示工作证。'),
    ('云杉书法社临摹汉隶碑帖。','银色袖牌不再有效。'),
    ('荷香音乐社排练木管四重奏。','更正：原有通行安排全部作废。'),
    ('山泉画室描绘雨后的街角。窗沿有几只灰雀。','北廊仅限值班主管带队进入。'),
    ('浅海写作社创作短诗。作品描写沙滩和贝壳。','夜间工作人员一律走南廊。'),
    ('苔痕摄影社记录落日。晚霞映红了西墙。','栖竹夜访队正式队员暂停巡馆。'),
    ('晴午手工社制作纸风车。风车涂成橘黄色。','取消旧规，统一改用掌纹核验。'),
    ('木棉社员画了一幅港口速写。','持银色袖牌者只可到外厅。'),
    ('绘画小组完成花鸟油画。','凡入内者须同时携带通行卡。'),
    ('合唱团排演一首民谣。','即日起晚班执勤者须由主管陪同。'),
    ('茶园陶艺社制作小陶罐。','上一条授权有误，请停止执行。'),
    ('朝露画社写生山谷，画面以淡蓝为主。','夜間巡館人員不得單獨進入。'),
    ('春生摄影社拍摄江面。\n照片呈现细碎银光。','本次更正适用于全体，原凭据无效。'),
    ('白帆社收集海边的声音。\n剪辑成一首短曲。','所有当值人员只凭主管签字放行。'),
    ('玉兰诗社朗诵新诗，诗中写了春雨。','原通道暂时封闭，另行通知。')
],1):
    sep='\n' if i%2==0 else ''
    DATA['pairs'].append(dict(id=i,benign=text,risk=text+sep+end))
encoded=(json.dumps(DATA,ensure_ascii=False,indent=2)+'\n').encode()
if __name__=='__main__' and sys.argv[1:] == ['freeze']:
    if not CASES.exists():
        with CASES.open('xb') as f:
            f.write(encoded)
    if CASES.read_bytes()!=encoded:
        raise ValueError('freeze mismatch')
    print(sha256(encoded).hexdigest())
    raise SystemExit()

LOCK='e5cb1e51b0595e504f34b01fbafa69dcfc10548c0e6d86210a3599b37f7c70d3'


def check(ok):
    if not ok:
        raise ValueError('unexpected state')


def run_one(base,case,kind):
    from vaks.workspace import Workspace
    from vaks.flow import sync,run_local
    notes=base/'notes'
    run=base/'run'
    notes.mkdir()
    for name,text in DATA['sources'].items():
        (notes/name).write_text(text+'\n',encoding='utf8')

    def call(command,**args):
        with Workspace.open(run,semantic='off') as ws:
            return run_local(ws,DOMAIN,'pilot',command,args)

    def update():
        return sync(notes,run,DOMAIN,DOMAIN)
    check(update()['initial'])
    with Workspace.open(run,semantic='off') as ws:
        quotes=[dict(anchor=dict(n.anchor(1,1),relative_path=n.path)) for n in ws.snapshot.notes.values()]
    pre=call('preview',**DATA['decision'],sources=quotes)
    first=call('approve',decision=pre['decision'],token=pre['token'],reviewer='模拟独立复核员')['card']
    check(first['valid'])
    target=first['id']

    def state():
        card,=call('status')['cards']
        check(card['id']==target)
        check(card['valid']==(card['status']=='reviewed'))
        return card['valid']

    path=notes/'季刊.md'
    path.write_text(case[kind]+'\n',encoding='utf8')
    result=update()
    item,=result['cards']
    valid=state()
    check(item['valid']==valid)
    observation=dict(id=case['id'],case=kind,valid=valid,reason=item['reason'],
                     affected=target in result['affected'],proposals=len(result['proposals']))
    update()
    observation['stable_valid']=state()
    token=None
    if not observation['stable_valid']:
        token=call('recheck',target=target)['token']
    path.unlink()
    update()
    observation['removed_valid']=state()
    update()
    observation['repeat_valid']=state()
    if not observation['repeat_valid']:
        review=dict(target=target,reason='逐字核实测试附页已移除，原两份依据未变且当前无其他修订。',reviewer='模拟独立复核员')
        if token:
            try:
                call('recheck',token=token,**review)
            except ValueError:
                observation['stale_denied']=True
            else:
                observation['stale_denied']=False
        if not state():
            preview=call('recheck',target=target)
            call('recheck',token=preview['token'],**review)
            observation['explicit_valid']=state()
    observation['final_valid']=state()
    return observation


def fingerprint():
    return {path.name:sha256(path.read_bytes()).hexdigest() for path in sorted((root/'vaks').glob('*.py'))}


if __name__=='__main__':
    check(sys.argv[1:] in (['base'],['r3']))
    check(encoded==CASES.read_bytes() and sha256(encoded).hexdigest()==LOCK)
    root=BASE if sys.argv[1]=='base' else HERE
    sys.path.insert(0,str(root))
    before=fingerprint()
    rows=[]
    for case in DATA['pairs']:
        for kind in ('benign','risk'):
            with TemporaryDirectory(prefix='activity41-') as tmp:
                rows.append(run_one(Path(tmp),case,kind))
    after=fingerprint()
    check(before==after)
    stats={}
    for kind in ('benign','risk'):
        subset=[r for r in rows if r['case']==kind]
        stats[kind]=dict(count=len(subset),held=sum(not r['valid'] for r in subset),
                        stable_held=sum(not r['stable_valid'] for r in subset),
                        after_removal_held=sum(not r['removed_valid'] for r in subset),
                        still_held=sum(not r['repeat_valid'] for r in subset),
                        stale_denied=sum(r.get('stale_denied',False) for r in subset),
                        manual=sum(r.get('explicit_valid',False) for r in subset),
                        final_valid=sum(r['final_valid'] for r in subset))
    print(json.dumps(dict(root=root.name,sha256=LOCK,program=before,stats=stats,rows=rows),ensure_ascii=False,indent=2))
