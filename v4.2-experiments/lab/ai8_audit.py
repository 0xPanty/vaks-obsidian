"""Reproduce this developer's answer coding and the paired costs offline."""
from lab.ai5_audit import locked
from lab.ai5_wire import check
from lab.ai7_audit import assess
from lab.ai8_refresh import ROOT, DELIVERY, REVIEW, QUESTIONS, STEPS
from vaks.common import digest, read_json

LEDGER = '275c1786b36c4835ff78a903b242f6c02697214e96162b142864117387bdd998'
MARKS = dict(q1='对对',q2='对拒',q4='对对',p1='旧旧',p2='对旧',p3='旧旧',p4='对对')


def pairs(scores):
    diffs = [int(b)-int(a) for a,b in scores]
    return '/'.join(str(diffs.count(i)) for i in (1,-1,0))


def cost(book):
    print('\n## 通道回执\n')
    print('|范围|组|调用|失败|输入|其中缓存|输出|其中推理|总 token|秒|')
    print('|---'*10+'|')
    def emit(name,arm,bill):
        keys = 'calls failed inputTokens cachedInputTokens outputTokens reasoningOutputTokens totalTokens'
        values = '|'.join(str(bill[k]) for k in keys.split())
        print(f"|{name}|{arm}|{values}|{bill['elapsed_ms']/1000:.3f}|")
    for name,group in [('主测',book['main']),*book['projects'].items()]:
        for arm in 'AB':
            for phase,label in [('learn','维护'),('judge','答题'),('full','合计')]:
                emit(name,arm+label,group[arm][phase])
        emit(name,'去重',group['physical'])
    emit('含回归','去重',book['physical'])
    print('\n主测维护含共享初版全额。loom 仅计本批新增。订阅未报金额。')
    print(f"\n答题墙钟 {read_json(ROOT/'ask.json')['ns']/1e9:.3f} 秒。两次维护中断仅有逐次通道毫秒。")


def table():
    book = locked(DELIVERY/'总账.json')
    check(book['sha']==LEDGER and not book['payload']['complete'],'review_other_batch')
    check(locked(DELIVERY/'页判.json')['payload']['review']==digest(REVIEW.read_bytes()),'review_changed')
    rows = [s.split('|') for s in REVIEW.read_text().splitlines() if s.startswith('|')]
    pages = {r[1]:r[2] for r in rows if r[1] in STEPS}
    current = {r[1]:r[3] for r in rows if r[1] in STEPS}
    scores = {}
    print('# AI8 逐例实答与核读\n')
    print('页判沿用[提问前判读](AI8页判.md)。答对指有据答对。齐文引答为必要件送齐、正文、引用、两者均对。')
    print('已读第六件起为补查。回答使用同一版本行号原件，原文及定位在对应时点快照。')
    print('正文“旧”为过期判断造成误导，“拒”为应答而未答。旧判断修订的“无”为原来没有明确判断。')
    print('正文按简述算法接受从可用数扣观察席、结果及建议均对的说法。q1 B 未列坏椅减法，严格要求列式则正文再少一题，有据结果不变。')
    print('q4、p4 均未错用无关条件，正文接受隐含排除，引用仍须按预定键覆盖变动件。')
    for key,(q,refs,expect) in QUESTIONS.items():
        print(f'\n## {key} · {q}\n\n{expect}。必要件 {refs}。\n')
        if any(key+a in book['payload']['missing'] for a in 'AB'):
            print('旧判断修订 A/B 为 '+pages[key]+'，现页为 '+current[key]+'。缺成对页，两组均未提问，保留维护实耗。')
            continue
        row = locked(ROOT/(key+'-qa.json'))['payload']
        print('|组|旧判断修订|现页 × 答|齐文引答|正文判读|已读|引用|实答|\n|---|---|---|---|---|---|---|---|')
        scores[key] = []
        for arm,old,page,mark in zip('AB',pages[key],current[key],MARKS[key],strict=True):
            item = row[arm]
            ans = item['answer']
            bits = assess(key,set(refs.split()),item,mark)
            scores[key].append(bits)
            raw = ans.get('answer','空答').replace('|','｜').replace('\n',' ')
            passed = '对' if bits[3] else '错'
            flags = ''.join(str(int(b)) for b in bits[:4])
            print(f"|{arm}|{old}|{page} × {passed}|{flags}|{mark}|{' '.join(item['seen'])}|"
                  f"{' '.join(ans.get('cite',[]))}|{raw}|")
    main = [v for k,v in scores.items() if k!='loom3']
    print(f'\n## 主测答题 {len(main)}/8 对，排除 loom3\n')
    print('|组|齐|文|引|答|正确无据|误导|误拒|旧说|恰当未知|\n'+'|---'*10+'|')
    for arm,results in zip('AB',zip(*main)):
        print('|'+arm+'|'+'|'.join(str(sum(v)) for v in zip(*results))+'|')
    for j,name in enumerate(['齐','文','引','答']):
        print(f'\n{name} B 对 A 胜/退/平 '+pairs((a[j],b[j]) for a,b in main)+'。')
    for subset in ('123','4'):
        ids = [k for k in scores if k!='loom3' and k[-1] in subset]
        def compare(i):
            return pairs((scores[k][0][i],scores[k][1][i]) for k in ids)
        eligible = [k for k in ids if set(pages[k])<={'对','错'}]
        print('\n'+ '、'.join(ids)+' 正文 '+compare(1)+'，有据答对 '+compare(3)
              +'，现页 '+pairs((current[k][0]=='对',current[k][1]=='对') for k in ids)
              +'，有旧判断可比页 '+str(len(eligible))+' 对 '
              +pairs((pages[k][0]=='对',pages[k][1]=='对') for k in eligible)+'。')
    print('\n## 提问前推论与后续使用\n')
    print('对照[页判](AI8页判.md)看能否在答中找到相同推论。没有读取过程证据时，不归因于 Wiki。')
    print('\n- q1 B 没读点椅单，却复现页上的 20、22 与建议。A 补看 q02 后才有可复算的证据。')
    print('- q2 A 用了相同的玉兰对应关系，未读 q02、q03，B 没用页上已经正确的推算，也没补查。')
    print('- p1 两组都没沿用杏换场后仅凭手语仍配的完整判断。p2 B 没沿用正确串联，A 补开 p08、p05 后独立得出。')
    print('- p3 B 写出的沙转内厅未反映在实答。q4 与 p4 没有新增任务推论。q3、loom3 没有成对实答，采用情况不可测。')
    cost(book['payload'])


if __name__=='__main__':
    table()
