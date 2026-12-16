"""Reproduce the annotated table and actual cost breakdown, offline only."""
from itertools import groupby
from types import SimpleNamespace

from lab.ai5_audit import locked
from lab.ai5_meter import decode
from lab.ai5_wire import check, total
from lab.ai7_cases import BOOKS, ITEMS, UNKNOWN
from lab.ai7_wiki import DELIVERY, ROOT, reconcile
from vaks.common import canonical, parse_message

# Local reading of the exact wording. One mark per arm in ABC order.
LEDGER = '2270e47287c4ed9e33086519233ee47931b45fe4e4c22c544eb5e09228082277'
MARKS = {
    'bay1':'对对对', 'bay2':'对对对', 'bay3':'对对对', 'bay4':'对对对', 'bay5':'对对对',
    'loom1':'误对对', 'loom2':'对对对', 'loom3':'拒对对', 'loom4':'对对对', 'loom5':'对对对',
}
ARMS = 'ABC'
CODES = ['齐','文','引','主','无据','误导','误拒','过期','知缺']


def assess(case,need,path,mark):
    answer = path['answer'] or {}
    read = set(path['seen'])
    refs = set(answer.get('cite',[]))
    enough = need <= read
    cited = need <= refs <= read
    correct = mark=='对'
    check(mark in ('对','误','拒','旧','空') and (not correct or answer.get('answer')),'mark')
    return [enough, correct, cited, correct and cited, correct and not cited,
            mark in ('误','旧'), mark=='拒' or mark=='空' and case not in UNKNOWN,
            mark=='旧', correct and case in UNKNOWN]


def table():
    print('# 实答与逐题判读')
    print('\n齐、文、引、主依次为必要原件送齐、正文符合、引齐有效原件、有据答对。1 表示通过。')
    print('引按单行原件定位，证据必须进入问答请求。下列编号顺序按实际送达，前五件之后是补查。')
    print('C 复用 B 全部问答，逐次核查，表内“沿用”表示未触发重答。')
    totals = {a:[] for a in ARMS}
    for key,items in ITEMS.items():
        print('\n## '+BOOKS[key][0])
        for n,(v,q,refs,expect,_) in enumerate(items,1):
            case = key+str(n)
            row = locked(ROOT/(case+'-qa.json'))['payload']
            marks = MARKS[case]
            print(f'\n### {case} · {"修订后" if v else "初版"} · {q}')
            print(f'\n核读要求为{expect}。必要原件为 {refs}。')
            print('\n|组|齐文引主|已读|引用|实答|')
            print('|---|---|---|---|---|')
            for arm,mark in zip(ARMS,marks,strict=True):
                item = row[arm]
                out = item['answer'] or {}
                same = arm=='C' and not item['errors']
                score = assess(case,set(refs.split()),item,mark)
                totals[arm].append(score)
                bits = ''.join(str(int(v)) for v in score[:4])
                seen = '同 B' if arm=='C' else ' '.join(item['seen'])
                cite = '同 B' if same else ' '.join(out.get('cite',[]))
                raw = '沿用 B' if same else out.get('answer','空答').replace('|','｜').replace('\n',' ')
                print(f'|{arm}|{bits}|{seen}|{cite}|{raw}|')
            if row['C']['errors']:
                print('\nC 触发复查。'+'，'.join(row['C']['errors'])+'。')
            if case=='loom1':
                print('\nA 答对地点，但笼统说色卡不随寄。s01 指定随包，s06 只限另订的六套。'
                      '额外断言会改变打包操作，按正文有实质错述计误导。若只判收件地，A 本题也过。')
            if case=='loom3':
                print('\nA 只据首五件停答，未补查。B 选择的三件补齐每包片数、损耗和下机数，重算后答对。')
    print('\n## 核读合计\n')
    print('|组|'+'|'.join(CODES)+'|')
    print('|---'*(len(CODES)+1)+'|')
    for a,values in totals.items():
        print('|'+a+'|'+'|'.join(str(sum(col)) for col in zip(*values))+'|')
    for a,b in ('BA','CB','CA'):
        diff = [x[3]-y[3] for x,y in zip(totals[a],totals[b])]
        print(f'\n{a} 对 {b} 胜 {diff.count(1)}，退 {diff.count(-1)}，平 {diff.count(0)}，净 {sum(diff):+}。')


def phase(row):
    s = row['slot']
    return s if s[0]=='W' else s[0]+('补查' if '.more' in s else '复查' if s[0]=='C' else '首问')


def receipt():
    records = [decode(p) for p in sorted((ROOT/'wire').glob('*--*.json'))]
    by_key = {k:SimpleNamespace(rows=[r for r in records if r['project']==k]) for k in BOOKS}
    book = reconcile(by_key,True)
    check(canonical(book)==canonical(locked(DELIVERY/'总账.json')['payload']),'changed_book')
    print('\n## 回执核算\n')
    print('W0 为初编，W1 为增量更新。B、C 独立核算时各付全部维护和 B 问答成本。')
    print('秒数来自通道回执，缓存已含在输入中，推理已含在输出中。')
    print('\n|阶段或组别|调用|失败|输入|缓存|输出|推理|合计 token|秒|')
    print('|---|---:|---:|---:|---:|---:|---:|---:|---:|')
    def show(k,b):
        fields = ['calls','failed','inputTokens','cachedInputTokens','outputTokens',
                  'reasoningOutputTokens','totalTokens']
        print('|'+k+'|'+'|'.join(str(b[f]) for f in fields)+f"|{b['elapsed_ms']/1000:.3f}|")
    for k,rows in groupby(sorted(records,key=phase),phase):
        show(k,total(rows))
    show('实际去重',book['physical'])
    for k,arms in book['logical'].items():
        for a,b in arms.items():
            show(k+' '+a,b)
    for a,b in book['groups'].items():
        show('独立 '+a,b)
    times = parse_message((ROOT/'timing.json').read_bytes())
    print(f"\n本批墙钟 {times['total_ns']/1e9:.3f} 秒。")
    for k,v in times['projects'].items():
        print(f"\n{k} 排序 {sum(v['rank'])/1e6:.3f} 毫秒，C 原件核对 {len(v['verify'])} 次共 {sum(v['verify'])/1e6:.3f} 毫秒。")
    print('\n## 实模同页对照 · 栎原织样铺\n')
    print('下方保留原始 Markdown 正文与当次日志。修订版保留的丁批四包推算与新增耐洗留样规则冲突。')
    for v,label in enumerate(['初版','修订']):
        wiki = locked(ROOT/f'loom{v}.json')['payload']['wiki']
        print(f'\n### {label}\n\n```md')
        print(wiki['pages']['封包与周转'])
        print('\n更新记录\n'+wiki['log'][-1]+'\n```')


if __name__=='__main__':
    check(locked(DELIVERY/'总账.json')['sha']==LEDGER,'different_run')
    table()
    receipt()
