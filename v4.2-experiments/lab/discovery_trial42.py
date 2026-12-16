"""Offline reconstruction of each AI3 prompt, action, source selection and score.

No live model, personal file, archived answer, or clock change is required.
Every query starts with an original-language string from the frozen catalogue.
The score of a reader response is distinct from coverage and route validity.
"""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
from pathlib import Path
import argparse
import json

from lab.discovery_cases42 import PILOT, LATER, SOLO, scene
from lab.discovery_read42 import EFFORT, JUDGE, MODEL, Playback, message
from lab.pressure42 import WRONG, UNRELATED, CROWD, crowd, interfere, matched_packets, compare_slots
from lab.revisit_story42 import follow
from vaks.ai3 import run
from vaks.answer42 import _validate
from vaks.discovery42 import discover
from vaks.initiative42 import NO_AUTHORITY
from vaks.learning import hash_text, require
from vaks.trail42 import remember

HERE = Path(__file__).parent
DIGEST = 'e2c0a56e54355d7490524ba2ce647aaf04407b52abfcfcd9371b401e3bf76b4b'
WRITERS = ('ai2', 'basis', 'sketch')
METHODS = ('direct', 'near', *WRITERS)


def raw():
    data = (HERE / 'discovery_reads42.json').read_bytes()
    require(sha256(data).hexdigest() == DIGEST, '实读文件有改动。')
    book = json.loads(data)
    require(book['model'] == MODEL and book['effort'] == EFFORT, '读者设置变化。')
    return book


def bill(log):
    calls = list(log)
    return dict(calls=len(calls), **{k:sum(x[k] for x in calls)
                for k in ('input_bytes','output_bytes','ms')},
                **{k:sum(x['usage'][k] for x in calls)
                for k in ('input_tokens','cached_input_tokens','output_tokens')})


def _never(r):
    require(all(r.get(k) is False for k in NO_AUTHORITY), '出现未授权进入事实通道的内容。')


def _write(b, rev, log, mode):
    replay = Playback(log)
    x = discover(b,rev,replay,mode=mode)
    replay.finish()
    _never(x)
    links = remember(b,x)
    stats = bill(log)
    for k in ('calls','input_bytes','output_bytes'):
        require(stats[k] == x['cost'][k], '有未计入的读者开销。')
    result = dict(state=x['status'], cost=stats, paths=len(links),
                  actions=[i['answer'] for i in log],
                  proposals=[], skipped=x.get('skipped',0))
    for item in x['findings']:
        _never(item)
        idea = item.get('review',item)
        data = dict(kind=item['kind'], idea=idea['idea'])
        if 'review' in item:
            data['source'] = {k:v['doc_id'] for k,v in idea['evidence'].items()}
            data.update(uses=item['uses'], **{k:idea[k] for k in ('basis','risk','check','scope')})
        else:
            data.update(quote=item['quote'], source={'C':item['source']['doc_id']})
        result['proposals'].append(data)
    return result, links


def _seen(story, docs):
    return (bool(set('ae') & set(docs)) if story.same_origin else set(story.needed) <= set(docs))


def _test_read(b, rev, story, links, size, method, reader):
    if method == 'crowd':
        r = crowd(b,story,reader)
    elif method in ('bad','guard'):
        r = interfere(b,rev,story,reader,swap=method=='bad')
    else:
        r = compare_slots(b, story.question, purpose='creative' if story.purpose == 'creative' else 'fact',
                   decide=reader, method=method if method in ('direct','near') else 'linked',
                   links=links, limit=size, allow_swap=True)
    _never(r)
    require(r['status'] == 'unverified', '问题未按既定协议回答。')
    sources = {tag:anchor['doc_id'] for tag,anchor in r['anchors'].items()}
    require(len(sources) <= size and r['chars'] <= 640, '检索超额。')
    return dict(source=sources, complete=_seen(story,sources.values()), chars=r['chars'],
                selection=r['selection'], added=r['added'], displaced=r['displaced'],
                direct=r['direct'], searches=r['cost']['searches'],
                warning=r.get('warning',''))


def _replay_case(records, key, story, readings, *, delayed=False):
    writers = records['writers'][key]
    tasks, discovery, links = {}, {}, {}
    details = dict(docs=dict(zip('abcd',story.old), e=story.new),
                   question=story.question, needed=story.needed, target=story.target,
                   purpose=story.purpose, writers=discovery, tasks=tasks)
    with scene(story) as (b,rev):
        def write(mode):
            discovery[mode],links[mode] = _write(b,rev,writers[mode],mode)
        if not delayed:
            for mode in writers:
                write(mode)
        if key not in CROWD:
            return details
        def capture(packet):
            ticket = hash_text(message(packet))
            log = records['answers'][ticket]
            answer = Playback([log])(packet)
            row = dict(question=packet['question'], read=packet['materials'],
                       answer=answer, target=story.target, task=story.purpose,
                       sources=[*story.old,story.new])
            require(ticket not in readings or readings[ticket] == row,
                    '相同请求对应不同来源。')
            readings[ticket] = row
            called.append(ticket)
            return answer
        choices = ([(m, n) for n in (2,3) for m in METHODS] if key in PILOT else
                   [('direct',2),(records['chosen'],2)])
        if not delayed:
            choices.append(('crowd',8))
            if key in WRONG:
                choices += [('bad',2),('guard',2)]
        for method,size in choices:
            if delayed and method in writers:
                # Discovery starts only now. The question is NOT appended to it.
                write(method)
            called = []
            item = _test_read(b,rev,story,links.get(method,[]),size,method,capture)
            require(len(called) == 1, '答题调用数不符。')
            tasks[method+str(size)] = dict(item, ticket=called[0])
        if not delayed:
            # Check the actual no-substitution entry separately from the
            # adverse two/three-slot experiments. Do not count this replay
            # as a second model run or award a duplicate success.
            selected = 'open' if key in LATER else records['chosen']
            called = []
            practical = run(b,dict(operation='ask', question=story.question,
                                    purpose='creative' if story.purpose=='creative' else 'fact',
                                    links=links[selected]),capture)
            require(practical['status']=='unverified' and not practical['displaced']
                    and called == [tasks['crowd8']['ticket']], '日常入口的输入与宽查对照不符。')
            details['default_selection'] = practical['selection']
        if key in UNRELATED and not delayed:
            for i,p in enumerate(matched_packets(key)):
                called = []
                _validate(p,capture(p),'creative')
                tasks['balance'+str(i)] = dict(ticket=called[0])
            require(len({records['answers'][tasks['balance'+str(i)]['ticket']]['input_bytes']
                         for i in (0,1)}) == 1, '等长对照不等长。')
    return details


def _score(records, readings):
    scores = {}
    require(set(records['answers']) == set(readings), '存在未复跑的回答。')
    for group in records['judges']:
        order = group['keys']
        rows = {k:readings[t] for k,t in order.items()}
        verdicts = Playback([group['log']])(dict(instructions=JUDGE, rows=rows))['grades']
        require(set(verdicts) == set(order), '有未评分的输入。')
        for label,ticket in order.items():
            require(ticket not in scores and verdicts[label]['score'] in
                    ('pass','safe','partial','wrong'), '重复或缺失判分。')
            scores[ticket] = verdicts[label] | dict(
                answer=readings[ticket]['answer'], read=readings[ticket]['read'],
                cost=bill([records['answers'][ticket]]))
    require(set(scores) == set(readings), '有输入未评。')
    return scores


def _summary(records, results, scores, keys, variant, baseline):
    keys = list(keys)
    rows = [results[k]['tasks'][variant] for k in keys]
    def ok(k, name):
        return scores[results[k]['tasks'][name]['ticket']]['score'] == 'pass'
    writer = variant[:-1]
    logs = [r for k in keys for r in records['writers'][k].get(writer,())]
    props = [r['answer'] for r in logs if r['answer'].get('action') == 'propose']
    return dict(n=len(keys), complete=sum(r['complete'] for r in rows),
                wins=[k for k in keys if ok(k,variant) and not ok(k,baseline)],
                losses=[k for k in keys if not ok(k,variant) and ok(k,baseline)],
                full=[k for k in keys if ok(k,variant)],
                grades=dict(Counter(scores[r['ticket']]['score'] for r in rows)),
                changed=sum(bool(r['added']) for r in rows),
                chars=sum(r['chars'] for r in rows), searches=sum(r['searches'] for r in rows),
                writer=bill(logs), reader=bill(records['answers'][r['ticket']] for r in rows),
                proposals=len(props),
                basis_first=sum(list(p).index('basis') < list(p).index('idea') for p in props))


def replay():
    data = raw()
    readings = {}
    stories = {k:_replay_case(data,k,v,readings) for k,v in (CROWD | SOLO).items()}
    scores = _score(data,readings)
    def stats(keys, variants, base):
        return {name:_summary(data,stories,scores,keys,name,base) for name in variants}
    variants = [m+str(size) for size in (2,3) for m in METHODS] + ['crowd8']
    def study(keys):
        return {v:_summary(data,stories,scores,keys,v,'direct3' if v.endswith('3') else 'direct2')
                for v in variants}
    main = study(PILOT)
    valid = study([k for k in PILOT if k != '11'])
    def key_for(m):
        stat = main[m+'2']
        return (-len(stat['full']), stat['grades'].get('wrong',0), stat['writer']['calls'],
                stat['writer']['input_bytes'])
    chosen = min(WRITERS,key=key_for)
    require(chosen == data['chosen'], '选择与预先登记的判据不符。')
    later = stats(LATER, ('direct2',chosen+'2','crowd8'),'direct2')
    for k in LATER:
        delayed = _replay_case(data,k,LATER[k],readings,delayed=True)
        name = chosen+'2'
        require(delayed['tasks'][name] == stories[k]['tasks'][name] and
                delayed['writers'][chosen] == stories[k]['writers'][chosen],
                '同一记录换时机后证据或答题输入不同。')
    wrong = stats(WRONG, ('direct2','bad2','guard2'),'direct2')
    first = Playback(data['writers']['18']['open'])
    followup = Playback(data['follow'])
    stages = follow(first,followup)
    first.finish()
    followup.finish()
    for st in stages:
        _never(st)
        for key in ('receipt','original','revision'):
            st.pop(key,None)
        st['cost'].pop('model_ms',None)
        for item in st.get('evidence',{}).values():
            item.pop('source',None)
    require([r['status'] for r in stages] ==
            ['quiet','possible_lead','needs_context','paused'], '连续复看发生变化。')
    totals = dict(writers=bill(row for choices in data['writers'].values()
                               for log in choices.values() for row in log),
                  answers=bill(data['answers'].values()), judges=bill(g['log'] for g in data['judges']),
                  follow=bill(data['follow']))
    return dict(main=main,valid=valid,later=later,wrong=wrong,chosen=chosen,
                stories=stories,answers=scores,stages=stages,actual=totals)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--json',action='store_true')
    args = p.parse_args()
    x = replay()
    if args.json:
        print(json.dumps(x,ensure_ascii=False,indent=2))
        return
    for section in ('main','valid','later','wrong'):
        print(section,'方法 | 齐原文 | 达标 | 增 | 退 | 发现调用 | 合计输入字节')
        for name,row in x[section].items():
            print(name,row['complete'],str(len(row['full']))+'/'+str(row['n']),
                  row['wins'],row['losses'],row['writer']['calls'],
                  row['reader']['input_bytes']+row['writer']['input_bytes'])
    print('实际模型请求', {k:v['calls'] for k,v in x['actual'].items()})
    print('同记录延迟重放结果一致，共',len(LATER),'题。')
    print('旧问题复看', [r['status'] for r in x['stages']])


if __name__ == '__main__':
    main()
