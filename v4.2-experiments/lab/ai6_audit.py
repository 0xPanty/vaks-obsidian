"""Read the frozen AI6 receipts. This command never invokes a model."""
from argparse import ArgumentParser
from collections import Counter

from lab.ai5_audit import locked
from lab.ai5_wire import check, total
from lab.ai5_meter import decode
from lab.ai6_cases import BOOKS, TASKS
from lab.ai6_select import FINAL
from lab.ai6_trial import DELIVERY, ROOT, plan, schedule
from vaks.common import canonical, digest, parse_message


def trace(task,route):
    """A capacity diagnostic only. Never give the paired path a new model score."""
    notes = BOOKS[task.book][1]
    tags = {n.tag:'r'+str(i) for i,n in enumerate(notes,1)}
    docs = {tags[n.tag]:n.text for n in notes}
    proofs = [{tags[t] for t in proof} for proof in task.proofs]

    def enough(ids):
        return any(p<=set(ids) for p in proofs)

    steps = route['actions']
    dynamic = 'raw' in steps[0]
    final = route['packet']['order']
    opened = route['opened']
    ever,removed,restored,append = set(),[],[],[]
    drop_count = found_lost = found_returned = searches = 0
    first = None
    first_turn = None
    previous = False
    denied,hit = [],set()
    for turn,a in enumerate(steps,1):
        if a.get('rejected'):
            continue
        r = a.get('receipt',a)
        drop = r.get('dropped',[])
        drop_count += bool(drop)
        removed.extend(drop)
        hit.update(r.get('hits',[]))
        searches += bool(r.get('query')) and dynamic
        denied.extend(r.get('denied',[]))
        for i in r['added']:
            if i in ever:
                restored.append(i)
            ever.add(i)
            if i not in append and len(append)<FINAL.slots and (
                    sum(len(docs[k]) for k in append+[i])<=FINAL.chars):
                append.append(i)
        now = a['raw']['keep'] if dynamic else final
        if now and first is None:
            first,first_turn = now,turn
        if first and turn>first_turn:
            found_lost += previous and not enough(now)
            found_returned += not previous and enough(now)
        previous = enough(now)
    first = first or []
    preview = route['previewed']
    counter = tags.get(task.counter)
    state = '无'
    if counter:
        shown = task.clause in docs[counter][:route['ends'].get(counter,0)]
        if counter in final:
            state = '入包'
        elif not shown:
            state = '预览未及' if counter in preview else '漏找'
        elif counter in removed:
            state = '选后移出'
        else:
            state = '展示未选'
    return dict(whole=len(opened),preview=len(preview),touch=len(route['ends']),
                expanded=len(set(opened)&set(preview)),chars=route['exposed'],
                delivered=sum(route['packet']['chars']),packet=final,complete=enough(final),
                available=enough(opened),watch=route['watch'],review=route['review'],
                denied=denied,first=first,prior=bool(first_turn and first_turn<len(steps)),
                recovered=bool(first and not enough(first) and enough(final)),
                lost=bool(enough(first) and not enough(final)),gains=found_returned,losses=found_lost,
                replacements=drop_count,removed=removed,readded=restored,append=append,
                append_complete=enough(append),counter=counter,kind=task.kind,state=state,
                counter_dropped=counter in removed,lookups=searches,
                early_empty=dynamic and len(steps)==1 and not opened and not route['rejected'],
                term_hits_without_content=sorted(hit-set(route['ends'])) if dynamic else [],
                steps=len(steps) if dynamic else 0)


def delivered(name,data,book):
    """Independently count actual source ranges from checked, billed requests."""
    q,lane = name[:-2],name[-2:]
    rows = [decode(f) for f in sorted((ROOT/'wire').glob(q+'--'+lane+'.*.json'))]
    check(total(rows)==data['bill'] and all(
        digest(canonical(r))==book['wire'][q+'--'+r['slot']] for r in rows),'wire_bill_drift')
    pages = BOOKS[TASKS[int(q[1:])-1].book][1]
    route = data['route']
    whole,peek,ends = set(),set(),{}
    for row in rows:
        request = parse_message(row['input'])
        if row['stage']=='judge':
            check(request==data['reader']['request'],'judge_request')
            if lane[1]!='A':
                continue
        for field,bag in [('originals',whole),('previews',peek)]:
            for fragment in request.get(field,[]):
                i = fragment['id']
                text = pages[int(i[1:])-1].text
                shown = fragment['text']
                check(shown==(text if field=='originals' else text[:min(16,len(text)//2)]),'unexpected_body')
                bag.add(i)
                ends[i] = max(ends.get(i,0),len(shown))
    check(ends==route['ends'] and whole==set(route['opened']) and peek==set(route['previewed'])
          and sum(ends.values())==route['exposed'] and set(route['packet']['order'])<=whole,
          'charged_but_not_delivered')


def review(ledger_sha,marks):
    book = locked(DELIVERY/'总账.json')
    check(ledger_sha==book['sha'] and book['payload']['complete'],'different_series')
    lock = ROOT/'约定.json'
    check(digest(lock.read_bytes())==book['payload']['snapshots'][lock.name]
          and digest(canonical(plan()))==locked(lock)['sha'],'changed_plan')
    rows = {}
    for q,task,limit,arm in schedule():
        name = q+str(limit.slots)+arm
        path = ROOT/(name+'.json')
        check(digest(path.read_bytes())==book['payload']['snapshots'][path.name],'changed_row')
        data = locked(path)['payload']
        delivered(name,data,book['payload'])
        route = data['route']
        result = data['reader']['result']
        x = trace(task,route)
        # Manual semantic marks are tied to the exact ledger. They never feed the reader.
        flags,reason = marks[name]
        check(set(flags)<=set('正引误妥') and reason,'unknown_review')
        correct = '正' in flags
        cites = '引' in flags
        handled = '妥' in flags
        check(not cites or x['complete'],'check_alternative_proof')
        check(not handled or x['state']=='入包','not_presented_to_judge')
        if x['state']=='入包':
            x['state'] = '妥当' if handled else '见而未妥'
        interface = not route['rejected'] and result['located'] and result['decision']==task.verdict
        rows[name] = dict(**x,answer=result.get('answer'),decision=result.get('decision'),
                          correct=correct,citations=cites,main=correct and cites,interface=interface,
                          located=result['located'],misleading='误' in flags,reason=reason,
                          rejected=route['rejected'],cost=data['bill'])
    check(rows.keys()==marks.keys(),'incomplete_review')
    return rows


def summarize(rows):
    fields = ('complete','correct','citations','main','interface','misleading','rejected','available',
              'whole','preview','expanded','touch','chars','delivered','early_empty','lookups','prior',
              'replacements','recovered','lost','gains','losses','append_complete')
    for lane in ('6A','6B','6C','8A','8B','8C'):
        batch = [r for key,r in rows.items() if key.endswith(lane)]
        counts = {k:sum(r[k] for r in batch) for k in fields}
        counts.update(review=sum(bool(r['review']) for r in batch),
                      removed=sum(len(r['removed']) for r in batch),
                      readded=sum(len(r['readded']) for r in batch),
                      denied=sum(len(r['denied']) for r in batch))
        print(lane,counts,Counter(r['state'] for r in batch if r['kind'] and r['kind']!='过期例外'),
              '过期',[r['state'] for r in batch if r['kind']=='过期例外'])
    for n in '68':
        for a,b in ('AB','AC','BC'):
            pairs = [(rows[f'q{i}{n}{a}'],rows[f'q{i}{n}{b}']) for i in range(1,len(TASKS)+1)]
            print(n,a+'→'+b,dict(gain=sum(y['main'] and not x['main'] for x,y in pairs),
                  loss=sum(x['main'] and not y['main'] for x,y in pairs),
                  corrected=sum(y['main'] and not x['correct'] for x,y in pairs),
                  new_misleading=sum(y['misleading'] and not x['misleading'] for x,y in pairs)))
    print('review sha',digest(canonical(rows)))


def table(rows,ledger):
    print('# AI6 逐题核读')
    print()
    print('题号后两位依次为档位和组别。最终编号按目录顺序，省略 r。'
          '五项依次为齐件、正文、引证、接口、误导，1 表示是。主分为正文和引证都通过。'
          '第二题单列过期安排，题一、三、四为有效反证或限制。见而未妥含漏用条件、误用和未说明过期。')
    print()
    print('|路径|最终件|五项|主分|关键内容|核读理由|')
    print('|---|---|---|---:|---|---|')
    def ids(items):
        return ' '.join(k[1:] for k in items) or '—'
    for name,row in sorted(rows.items()):
        marks = ''.join(str(int(row[k])) for k in ('complete','correct','citations','interface','misleading'))
        print(f"|{name}|{ids(row['packet'])}|`{marks}`|{int(row['main'])}|{row['state']}|{row['reason']}|")
    print()
    print('## 查找与实耗')
    print()
    print('打开、预览、展开分别按文件去重。字符为探索去重与最终交付。'
          '移出按实际已选件计。待复核栏列出标记但未交付的编号，动作无效另记拒绝。'
          '缓存是输入的子集。毫秒为逐次通道实耗之和。')
    print()
    print('|路径|打开／预览／展开|探索／最终字|首次选入|移出|待复核|调用|输入／输出|缓存|总 token|毫秒|')
    print('|---|---|---|---|---|---|---:|---|---:|---:|---:|')
    for name,x in sorted(rows.items()):
        c = x['cost']
        review_note = ids(x['review'])+(' 拒绝' if x['rejected'] else '')
        print(f"|{name}|{x['whole']}/{x['preview']}/{x['expanded']}|{x['chars']}/{x['delivered']}|"
              f"{ids(x['first'])}|{ids(x['removed'])}|{review_note}|{c['calls']}|"
              f"{c['inputTokens']}/{c['outputTokens']}|{c['cachedInputTokens']}|"
              f"{c['totalTokens']}|{c['elapsed_ms']}|")
    print()
    print('每行对应本机 `AI5交付/选材/q16A.json` 同名规则。请求和原答在 '
          '`AI5交付/选材/wire/q1--6A.judge.json` 等文件，选材槽为 pick 加轮次。'
          '拒绝指选材协议不符，传输和推理失败另见总账。')
    print()
    print('总账摘要 `'+ledger+'`，逐题核读摘要 `'+digest(canonical(rows))+'`。')


if __name__=='__main__':
    from lab.ai6_marks import LEDGER, MARKS
    cli = ArgumentParser(description=__doc__)
    cli.add_argument('--table',action='store_true')
    args = cli.parse_args()
    items = review(LEDGER,MARKS)
    if args.table:
        table(items,LEDGER)
    else:
        summarize(items)
