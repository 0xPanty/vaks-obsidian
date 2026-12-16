"""Owner-facing offline walk-through and a fixed, local manual control panel."""
from argparse import ArgumentParser
from pathlib import Path
from types import SimpleNamespace

from lab.ai4_safety import opened
from lab.ai5_audit import locked
from lab.ai5_meter import decode,measure
from lab.ai5_run import ROOT, COLD, load, Reader, study
from lab.ai5_wire import Channel,check
from vaks import ai5
from vaks.session42 import control
from vaks.common import parse_message
from vaks.flow import sync

ACTIONS = {'new':'另开','revise':'修订','split':'拆分','counter':'并列',
           'withdraw':'撤回','keep':'保留','defer':'暂缓'}
STATES = {'updated':'已记候选','declined':'未通过','incomplete':'未完成',
          'no_yield':'已查完，没有新收获','uncovered':'仍有未读项','covered':'已覆盖',
          'scheduled':'尚未生效','empty':'范围内没有可读条目','blocked':'有条目无法核验',
          'unconfirmed':'上次调用未确认','busy':'已有前台研究正在运行',
          'no_new_direction':'没有新方向','paused':'已暂停','cancelled':'已取消'}
BLOCKS = {'missing_delta':'缺少逐项变化说明','invalid_parent':'把原件错当成了可改的旧观点',
          'missing_fields':'修订缺少完整的认识、范围或反例条件',
          'ambiguous_or_paraphrase':'可能是重复表述，未另建','no_substantive_change':'未说明实质差异',
          'protected_or_duplicate':'旧说法已受保护或重复，未写入'}
CASES = {'dock':('纸偶节','p1 p2 zero p3'),'twin':('夏展','first second third zero'),
         'cold':('纸坊','zero'),'quiet':('箱册','zero')}
LAB = Path(__file__).resolve().parents[1]/'run'/'ai5-foreground'


def story(key):
    title,phases = CASES[key]
    print('\n'+title+' · 已完成的本机开发记录')
    plan = locked(ROOT/(key+'-plan.json'))['payload']
    notes = plan['notes'] if key=='twin' else [n for group in plan['notes'] for n in group]
    if key=='twin':
        periods = locked(ROOT.parent/'连续'/'plan.json')['payload']['periods']
        check(notes==periods[0]+periods[1],'first_periods_changed')
        notes.extend(periods[2])
    for note in notes:
        print('  原件',note['tag'],note['text'])
    prior = []
    for phase in phases.split():
        folder = ROOT
        if key=='twin' and phase=='third':
            folder = ROOT.parent/'连续'
            sealed = locked(folder/'p3-sealed.json')['payload']
            out = dict(snapshot=sealed['C'],versions=sealed['versions'],paid=sealed['used']['C'])
        else:
            out = locked(ROOT/(key+'-'+phase+'.json'))['payload']
        r = out['snapshot']['report']
        receipts = [decode(p) for p in sorted((folder/'wire').glob(key+'--'+phase+'.*.json'))]
        check(out['paid']['calls']==len(receipts),'missing_step')
        order = {'first':'第一批','second':'第二批','third':'第三批','p1':'第一批','p2':'第二批','p3':'第三批'}
        label = '同批零新增研究' if phase=='zero' else '显式导入 '+order[phase]
        print('\n ',label,'·',STATES.get(r['status'],r['status']),'· 列出',r['listed'],'读到',r['read'],
              '候选',r['candidates'],'实际变更',r['changes'])
        print('    原运行',out['paid']['calls'],'次调用，',out['paid']['totalTokens'],'token')
        for t in receipts:
            if t['stage']=='explore':
                a = parse_message(t['output'])
                print('    自选方向',a.get('focus'),'· 取',','.join(a.get('read',[])) or '无')
        for skip in r.get('skipped',[]):
            reason = skip if isinstance(skip,str) else skip['reason']
            print('    被挡下',BLOCKS.get(reason,reason))
        if r.get('reason'):
            print('    本轮说明',r['reason'])
        for card in out['versions']:
            if card['revision']!=r['batch'] or not r['changes'] or any(
                    all(old[k]==card[k] for k in ('id','revision','delta','quotes','proposal')) for old in prior):
                continue
            print('   ',ACTIONS.get(card['decision'],card['decision']),card['id'],card['delta'])
            if card['proposal']:
                p = card['proposal']
                print('      待核',p['idea'])
                print('      适用',p['scope'],'· 反例',p['risk'],'· 下一查',p['check'])
            for q in card['quotes']:
                print('      引自',q['source'],'「'+q['quote']+'」')
        if r.get('uncovered'):
            print('    本轮未覆盖',r['uncovered'])
        prior = out['versions']
    if key=='twin':
        print('  开发核读 · 同件改旧开新成立。零新增时补齐旧依据，重复一项被拦，令文所指仍未解决。')
    if key=='quiet':
        print('  开发核读 · 没有后续提问。只留了一个低价值问题，首次研究仍计成本。')
    repeat = ROOT/(key+'-repeat.json')
    if repeat.exists():
        row = locked(repeat)['payload']
        print('  再次前台运行',STATES.get(row['status'],row['status']),'· 新调用',row['cost']['calls'])


def demo():
    print('AI5 离线阅读 · 仅虚构材料 · 不接入笔记库或模型')
    print('以下是候选和失败记录。可定位引文不等于推论成立。')
    for key in ('twin','dock','cold','quiet'):
        story(key)
    print('\n模型调用只发生在先前明确开启的实验。此次重看没有新调用，后台保持关闭。')


def panel(action,root=LAB):
    """An explicitly opened lab bank. This path can only replay cold receipts."""
    domain = '展务'
    g = ai5.Grant('山眠纸坊')
    root = Path(root)
    check(not root.is_symlink() and not root.parent.is_symlink(),'unexpected_sandbox')
    if action=='init' and not root.exists():
        root.mkdir(mode=0o700,parents=True,exist_ok=False)
        from lab.scenario42 import Sandbox
        s = Sandbox(root)
        load(s,g,COLD[0])
        sync(s.notes,s.run,domain,domain,defer=True)
    s = SimpleNamespace(notes=root/'notes',run=root/'run',domain=domain)
    check(s.notes.is_dir() and s.run.is_dir() and not s.notes.is_symlink()
          and not s.run.is_symlink(),'请先运行一次 init。')
    expected = {n.tag+'.md' for n in COLD[0]}
    check({p.name for p in s.notes.iterdir()}==expected and
          not any(p.is_symlink() for p in s.notes.iterdir()),'演示原件已变化，停止。')
    if action=='study':
        ch = Channel(ROOT/'wire',live=False,allowed=[n.text for n in COLD[0]])
        out = study(s,g,Reader(ch,'cold','zero'))
        print('本地研究',STATES.get(out['status'],out['status']),'· 旧回执',ch.reused,'· 实际新请求 0')
    elif action in ('pause','resume','cancel'):
        with opened(s,write=True) as b:
            control(b,g,action,experimental=True)
    with opened(s) as b:
        state = ai5.inspect(b,g,experimental=True,archive=action=='archive')
    print('批次',state['batch'],'· 暂停',state['paused'],'· 未完成',state['unfinished'],
          '· 未读',len(state['uncovered']),'· 待追',state['directions'],
          '· 当前可查看版本',len(state['views']))
    for row in state['views']:
        print('  ',row['id'],ACTIONS.get(row['decision'],row['decision']),row['delta'])
    print('已使用离线回执',state['project']['replay'],'· 新调用',state['project']['fresh'])
    return state


def main():
    cli = ArgumentParser(description='本机虚构资料演示。所有命令均离线。')
    cli.add_argument('action',nargs='?',default='demo',choices=(
        'demo','cost','init','study','pause','resume','cancel','status','archive',*CASES))
    args = cli.parse_args()
    if args.action=='demo':
        demo()
    elif args.action in CASES:
        story(args.action)
    elif args.action=='cost':
        m = measure()
        print('已预留',m['physical']['attempts'],'有终态',m['physical']['confirmed'],
              '确认 token',m['physical']['confirmed_only']['totalTokens'],'金额未知')
        for name,v in m['layers'].items():
            print(name,'原调用',v['calls'],'确认 token',(v['confirmed_only'] or {}).get('totalTokens'))
    else:
        panel(args.action)


if __name__=='__main__':
    main()
