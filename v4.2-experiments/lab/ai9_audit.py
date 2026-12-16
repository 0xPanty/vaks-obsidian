"""Reconcile pre-question judgments, cited IDs and charges. No live mode."""
from collections import Counter
from lab.ai5_audit import locked
from lab.ai9_trial import ROOT, DELIVERY, STAGES, KEYS, refs, check
from vaks.common import read_json, digest, canonical


def bundle(label):
    return locked(ROOT/(label+'.json'))['payload']


def table(header,rows):
    print('|'+header+'|')
    print('|---'*(header.count('|')+1)+'|')
    for row in rows:
        print('|'+'|'.join(str(x).replace('|','｜').replace('\n','<br>') for x in row)+'|')
    print()


def cost(book):
    print('## 逐阶段回执\n')
    rows = []
    for name,group in [('合计',book['cost']),*book['projects'].items()]:
        for a in ['A','B','C','physical']:
            for step,title in zip((*STAGES,'full'),('建页','更新','答题','回写','体检','总计'),strict=True):
                b = group[a][step]
                rows.append([name,'去重' if a=='physical' else a,title,b['calls'],b['failed'],
                             b['inputTokens'],b['cachedInputTokens'],b['outputTokens'],
                             b['reasoningOutputTokens'],b['totalTokens'],f"{b['elapsed_ms']/1000:.3f}"])
    table('范围|组|阶段|请求|失败|输入|含缓存|输出|含推理|总 token|通道秒',rows)
    timing = read_json(ROOT/'timing.json')
    times = Counter()
    for k,v in timing['guard_ns'].items():
        times[k.split('-')[-1]] += v
    print('C 本地另耗 %.3f 秒，含按时点重建原件镜像。全批墙钟 %.3f 秒。回执无金额。\n'
          %(sum(times.values())/1e9,timing['wall_ns']/1e9))
    table('核验环节|本地秒',[[k,f'{v/1e9:.4f}'] for k,v in sorted(times.items())])


def compare(scores,col,l,r):
    pairs = [s[l][col]-s[r][col] for s in scores]
    return '/'.join(str(pairs.count(d)) for d in (1,-1,0))


def verify_log(labels):
    print('## C 核验同一份输出前后\n')
    print('每行是一次核对。数字按页内去重的编号和用途计，警告保留全文，不替换判断。'
          ' prior 是带入页遇到当期材料，ask 是未经改写的当轮回答。\n')
    rows = []
    for label in labels:
        events = bundle(label+'-events')
        for e in events:
            if 'check' not in e:
                continue
            calls = e['rows']
            rows.append([label,e['check'],sum(r['use']=='now' for r in calls),
                         sum(r['use']=='past' for r in calls),sum(bool(r['errors']) for r in calls),
                         '、'.join(e['warnings']) or '无',0,0])
    table('轮|阶段|现引|史引|异常|核后警告|拦答|程序改正文',rows)


def cite(text,required,past,records):
    cited = refs(text)
    now = {i for use,i in cited if use=='now'}
    old = {i for use,i in cited if use=='past'}
    missing = sorted(set(required.split())-now)+['旧'+i for i in sorted(set(past.split())-old)]
    invalid = sorted(i for i in now if not records.get(i,{}).get('active'))+sorted(old-set(records))
    return missing,invalid


def shadow(items):
    """Diagnostic after the batch. Apply identical host checks to raw B records."""
    from lab.ai9_guard import host, marks
    print('## 事后对照，同一份 B 原样送核\n')
    print('诊断不参与真实 B/C 流程。对同一份 B 问前页和答复，仅加核验，不改字，不提示模型。'
          '列出全部异常编号，无新模型开销。\n')
    rows = []
    for label in items:
        key,t = label[:-1],int(label[-1])
        with host(key,t) as (info,inspect):
            check(info==bundle(label+'-sources'),'host_changed')
            before = bundle(label+'-B-beforeAsk')
            body = bundle(label+'-answers')[-1]['raw']['B']['answer']
            events = bundle(label+'-events')
            outcome = []
            for tag,parts in [('问前页',marks(before)),('原答',dict(answer=refs(body)))]:
                checked = inspect(parts)
                bad = sorted({r['id'] for r in checked if r['errors']})
                outcome.append(' '.join(bad) or '无')
            audit = [e for e in events if e.get('check')=='ask'][0]
            raw_c = bundle(label+'-answers')[-1]['raw']['C']['answer']
            check(audit['rows']==inspect(dict(answer=refs(raw_c))),'unchanged_C')
            rows.append([label,*outcome,0,0])
    table('轮|B 页警告|B 答警告|拦截|程序改正',rows)


def sensitivity(items,scores):
    print('## 歧义与标记敏感性\n')
    print('主判保持不变。剔除折图分栏会直接改变所问结论的四题，只留剧场五问和联刊第四问。'
          '另试编号标记严格匹配，不用人工例外。\n')
    rows = []
    keep = [s for key,s in zip(items,scores,strict=True) if key.startswith('drum') or key=='isle4']
    for a in 'ABC':
        strict = 0
        for (label,(_,need,past,*_)),s in zip(items.items(),scores,strict=True):
            answer = bundle(label+'-answers')[-1]['raw'][a]['answer']
            miss,bad = cite(answer,need,past,bundle(label+'-sources')['records'])
            strict += int(s[a][0] and not miss and not bad)
        rows.append([a,sum(s[a][0] for s in keep),sum(s[a][2] for s in keep),strict])
    table('组|剩六题正文|剩六题有据|全十题严格标记有据',rows)


def report():
    from lab.ai9_read import LEDGER, BODY, PAGES, NOTES, REUSE, EXCEPTIONS
    sealed = locked(DELIVERY/'总账.json')
    book = sealed['payload']
    check(sealed['sha']==LEDGER and book['complete'],'review_belongs_to_another_batch')
    for name,sha in book['files'].items():
        check(digest((ROOT/name).read_bytes())==sha,'modified_entry')
    items = {k+str(t):q for k,qs in KEYS.items() for t,q in enumerate(qs,1)}
    print('# AI9 逐轮核读和复算\n')
    print('原账 '+LEDGER+'。先判真实问前页，后看答题。正文判读和引用例外为开发者人工编码，'
          '复算不调用模型。快照链接指向同副本本地记录。\n')
    print('## 问前页\n')
    print('综为至少一个有据的跨件判断，修为有明确旧判断的受影响时点严格修好，'
          '横杠表示不适用。复用为答题明确采用了已经存下的中间判断。A 无页。\n')
    page_rows = []
    for label in items:
        for a in 'BC':
            token = label+a
            mark,why = PAGES[token]
            path = '../AI5交付/全读/'+label+'-'+a+'-'
            links = ' '.join('['+s+']('+path+file+'.md)' for s,file in
                             [('前','beforeAsk'),('后','after')])
            page_rows.append([label,a,*mark,REUSE[token],why,links])
    table('轮|组|综|修|复用|判据与边界|页',page_rows)
    for a in 'BC':
        rows = [r for r in page_rows if r[1]==a]
        print(a+' 问前综合、修复、明确复用依次为 '+'，'.join(
              str(sum(str(r[n])=='1' for r in rows))+'/'+str(sum(r[n]!='-' for r in rows))
              for n in (2,3,4))+'。\n')
    print('## 逐题回答\n')
    print('正文对、误导、拒、漏分列。证判必要件和引用资格，得分为正文与证均过。'
          '采用栏仅显示自报，复用结论按页表复核。\n')
    scores = []
    for label,(q,required,past,key,trap) in items.items():
        raw = bundle(label+'-answers')[-1]['raw']
        print(f'### {label}　{q}\n\n{key} 必要现行件 {required}，历史件 {past or "无"}。\n')
        if label in NOTES:
            print(NOTES[label]+'\n')
        rows = []
        points = {}
        records = bundle(label+'-sources')['records']
        for a,code in zip('ABC',BODY[label],strict=True):
            reply = raw[a]
            text = reply.get('answer','')
            missing,invalid = cite(text,required,past,records)
            evidence = not missing and not invalid
            exception = EXCEPTIONS.get(label+a)
            if exception:
                evidence = exception[0]
            good = code=='对'
            points[a] = list(map(int,[good,evidence,good and evidence,good and not evidence,
                                     code=='误',code=='拒',code=='漏']))
            rows.append([a,code,int(evidence),int(good and evidence),' '.join(missing) or '—',
                         ' '.join(invalid) or '—',exception[1] if exception else '—',
                         reply.get('file','—'),reply.get('used','—'),text])
        table('组|文|证|得分|标记缺件|现史异常|人工例外|回写|采用|原答',rows)
        scores.append(points)
    print('## 答题合计\n')
    table('组|正文|引齐|有据答对|正确缺据|误导|误拒|漏项',
          [[a,*map(sum,zip(*(s[a] for s in scores)))] for a in 'ABC'])
    table('比较|正文胜退平|引齐胜退平|有据胜退平',
          [[l+' 对 '+r,*[compare(scores,n,l,r) for n in range(3)]] for l,r in ('BA','CB')])
    sensitivity(items,scores)
    verify_log(items)
    shadow(items)
    cost(book)
    print('同步重建与本地核验不占模型请求。导出复核及 B 事后诊断不计实跑成本。')


if __name__=='__main__':
    report()
