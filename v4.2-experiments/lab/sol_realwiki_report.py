"""Render a public aggregate from the privately replayed ledger."""
from collections import Counter
from pathlib import Path
import sys

from lab.sol_realwiki import private_path, private_read

LABELS = {'map':'地图层级', 'security':'虚构规则与权限',
          'music':'音乐索引', 'publication':'出版资料的范围'}
COLUMNS = ('正文','证据','误导','复用')


def pair_result(k, v):
    if k is None or v is None:
        return '缺'
    left, right = (int(k[0] and k[1]), int(k[0])), (int(v[0] and v[1]), int(v[0]))
    return '胜' if right > left else '退' if right < left else '平'


def render(result, adjudication):
    attempts = {(r['theme'],r['q'],r['repeat'], arm): data
                for r in result['direct'] for arm,data in r['arms'].items()}
    by_score = {}
    for row in result['scores']:
        key = (row['theme'],row['q'],row['repeat'],row['arm'])
        data = attempts[key]
        cited_pages = data['reply'].get('used', [])
        observed = isinstance(cited_pages,list) and any(
            isinstance(page,str) and page in data['read_pages'] for page in cited_pages)
        body, evidence, misleading, reuse = row['score']
        by_score[key] = [body,evidence,misleading,reuse and observed]
    raw = dict(by_score)
    for row in adjudication:
        key = (row['theme'],row['q'],row['repeat'],row['arm'])
        score = by_score[key]
        by_score[key] = [row['body'],row['evidence'],*score[2:]]
    finished = Counter()
    reread = Counter()
    quality = {label:Counter() for label in 'KV'}
    wins = Counter()
    print('# Sol 实测逐题表\n')
    print('每格依次列三轮 K/V，采用人工等价证据复核口径。分数写为正文/证据/误导/明确复用四位布尔值。'
          '胜退平按有据答对优先、正文答对次之，均从 V 的方向看。'
          '“缺”表示至少一臂没有完整评分，“—”表示无该臂评分。\n')
    print('|主题|题|类型|第 1 轮 K/V|第 2 轮 K/V|第 3 轮 K/V|V 胜退平|三次同向|')
    print('|---|---|---|---|---|---|---|---|')
    types = {
        'map':('跨资料','例外','应用','无关对照','版本'),
        'security':('跨资料','例外','应用','无关对照','跨资料'),
        'music':('跨资料','例外','应用','无关对照','跨资料'),
        'publication':('跨资料','例外','应用','无关对照','版本'),
    }
    for group,name in LABELS.items():
        for q in range(1,6):
            values, outcomes = [], []
            for rep in range(1,4):
                k,v = (by_score.get((group,q,rep,label)) for label in 'KV')
                outcome = pair_result(k,v)
                outcomes.append(outcome)
                wins[outcome] += 1
                values.append(' / '.join('—' if item is None else ''.join(str(int(x)) for x in item)
                                         for item in (k,v)))
                for label,item in zip('KV',(k,v)):
                    if item is not None:
                        quality[label].update({c:int(x) for c,x in zip(COLUMNS,item)})
                        quality[label]['样本'] += 1
                        quality[label]['有据答对'] += int(item[0] and item[1])
            stable = '是' if len(set(outcomes))==1 and '缺' not in outcomes else '否'
            print('|'+ '|'.join([name,str(q),types[group][q-1],*values,'／'.join(outcomes),stable])+'|')
    for pair in result['direct']:
        if all('reply' in pair['arms'].get(label,{}) for label in 'KV'):
            finished[pair['theme']] += 1
        for label, data in pair['arms'].items():
            reread[label+'页']+=len(data.get('read_pages', []))
            reread[label+'件']+=len(data.get('read_sources', []))
    print('\n## 汇总\n')
    print('|组|评分答数|正文对|出处充分|有据答对|误导|自报且判为复用|展开页|展开原件|')
    print('|---|---:|---:|---:|---:|---:|---:|---:|---:|')
    for label,c in quality.items():
        print('|'+ '|'.join(map(str,[label,c['样本'],c['正文'],c['证据'],c['有据答对'],c['误导'],
                                     c['复用'], reread[label+'页'],reread[label+'件']]))+'|')
    print()
    print('完成配对 '+str(sum(finished.values()))+'。'+ '，'.join(
          LABELS[k]+' '+str(finished[k]) for k in LABELS)+'。')
    print('配对评分 '+ '、'.join(x+' '+str(wins[x]) for x in ('胜','退','平','缺'))+'。')
    raw_wins = Counter(pair_result(raw.get((theme,q,rep,'K')), raw.get((theme,q,rep,'V')))
                       for theme in LABELS for q in range(1,6) for rep in range(1,4))
    print('原匿名模型配对评分 '+ '、'.join(
          x+' '+str(raw_wins[x]) for x in ('胜','退','平','缺'))+'。')
    print('人工复核改判 '+str(len(adjudication))+' 条，集中在同一道地图适用边界题。'
          '两项独立限制均有直接依据，接受措辞和辅证不同的等价回答。')
    print('触发核验提示的已登记配对 '+str(sum(bool(r['prompted']) for r in result['direct']))+'。')
    print('离线核验异常主题 '+str(sum(bool(v) for v in result['checked'].values()))+'。')
    print('维护及检查均成形 '+str(len(result['maintenance']))+' 臂，实际写回 '+str(len(result['filed']))+' 臂。')
    print('模型评分为同模型匿名复判，复用需匿名评分认可、答复明确列出页面，且读取回执确认该页已展开。')
    print('\n## 请求用量\n')
    print('|归属|已提交|失败|重试|用量缺失|输入 token|缓存读取 token|输出 token|总 token|通道秒|')
    print('|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|')
    bills = {name:Counter() for name in ('共用建页','K 问答','V 问答','K 维护','V 维护','匿名评分','物理合计')}
    for slot,row in result['slots'].items():
        if '-build' in slot:
            group='共用建页'
        elif '-score-' in slot:
            group='匿名评分'
        else:
            label=next(k for k in 'KV' if f'-{k}-' in slot)
            group=label+(' 问答' if '-read' in slot else ' 维护')
        usage = row.get('usage') or {}
        values=dict(calls=int(bool(row['submitted'])), failed=int(row['status']!='complete'),
                    retries=int(slot.endswith('-retry')),
                    missing=int(bool(row['submitted']) and not usage),
                    ms=row['elapsed_ms'],**{k:usage.get(k) or 0 for k in
                    ('inputTokens','cachedInputTokens','outputTokens','totalTokens')})
        bills[group].update(values)
        bills['物理合计'].update(values)
    for label in 'KV':
        bills[label+' 维护'].update(bills['共用建页'])
    for name,bill in bills.items():
        print('|'+ '|'.join(map(str,[name]+[bill[k] for k in
              ('calls','failed','retries','missing','inputTokens','cachedInputTokens','outputTokens','totalTokens')]+
              [f'{bill["ms"]/1000:.3f}']))+'|')
    print('\n各臂维护全额计入共享建页，物理账去重。token 为已回执用量，用量缺失的请求可能实际有消耗。通道秒为请求合计，进程并发时与墙钟不同。'
          '订阅回执没有货币金额。')
    print('重试 '+str(sum(slot.endswith('-retry') for slot in result['slots']))+'，'
          '中断后重算的评分和写回调用计入物理账。')
    print('记录的最终中断类别 '+str(len(result['errors']))+'。')


if __name__=='__main__':
    root = private_path(Path(sys.argv[1]))
    render(private_read(root/'result.json'), private_read(root/'adjudication.json'))
