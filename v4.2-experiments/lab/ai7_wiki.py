"""One foreground batch. No product hooks. Replay never submits a model request."""
from argparse import ArgumentParser
from time import perf_counter_ns
import subprocess

from lab.ai4_safety import opened
from lab.ai5_history import freeze
from lab.ai5_meter import decode, tally
from lab.ai5_run import project
from lab.ai5_wire import Channel, CONTRACT, DELIVERY, check, size, total, checked_text
from lab.ai7_cases import BOOKS, ITEMS, UNKNOWN
from lab.ai7_source import sync, inventory, edition, material, shortlist, verify
from vaks.common import canonical, digest, write_json

ROOT = DELIVERY/'轻维基'
BASE = '7c1fa34e45694c1b3d48c872a2fe8e79ce1f057f'
LIMIT = dict(calls=17, input_bytes=180000, output_bytes=45000, totalTokens=90000)
WRITE = (
    '你维护虚构项目的简短 Markdown Wiki。只从原件整理，按主题归并，保留条件和例外，'
    '每项注原件编号，主题间用 [[页名]] 交叉链接，冲突未决要并列，不推断谁生效。'
    '返回一个 JSON 对象，index 为完整 Markdown 索引字符串，pages 是以简短页名为键、'
    'Markdown 正文字符串为值的对象，log 为本次一行更新记录。约三至五页，整次尽量不超700字。')
UPDATE = (
    '本次仅收到增量原件及版本变更。依据旧 Wiki 和增量，修改相关页并保留原页名，'
    '标清更正和撤回，旧说不可继续用于当前判断。pages 仅返回新增页和有变动页的完整正文。')
ANSWER = (
    '按本次材料回答虚构项目问题。以当前 originals 为证据，目录仅供定位，若有 Wiki 只作线索。'
    '注意条件、例外和更正。没有明确生效依据或证据不足时说明不确定和原因。'
    '回 JSON {"answer":"简要结论与依据","cite":["所用原件编号"]}，逐项引全实际读到的原件，'
    '位置由系统绑定。未知也请引用相关原件。')
MORE = '若需补查，可改回 {"open":["目录内未读编号"]}，至多四件，仅一次。'
REPAIR = '上次出处核对未通过。仅据这批已读的当前原件重新作答。'


def plan():
    paths = ('lab/ai7_cases.py','lab/ai7_source.py','lab/ai7_wiki.py','docs/AI7约定.md',
             'lab/ai6_select.py','lab/ai5_wire.py','vaks/folio42.py','vaks/lens42.py','vaks/policy.py')
    return dict(base=BASE,contract=CONTRACT,limit=LIMIT,books=BOOKS,items=ITEMS,unknown=UNKNOWN,
                files={p:digest((DELIVERY.parent/p).read_bytes()) for p in paths})


def members(rows, arm):
    # W maintenance and B initial answers (including reads) charged in full to C.
    slots = dict(A='A',B='WB',C='WBC')[arm]
    return [r for r in rows if r['slot'][0] in slots]


def budget(rows, slot, text=None):
    for arm in 'ABC':
        if not members([dict(slot=slot)],arm):
            continue
        cost = total(members(rows,arm))
        for name,cap in LIMIT.items():
            check(cost[name] is not None and cost[name] <= cap,'limit_'+name)
            if text is not None:
                extra = dict(calls=1,input_bytes=size(text)).get(name,1)
                check(cost[name]+extra <= cap,'stop_'+name)


def ask(ch,key,slot,data):
    budget(ch.rows,slot,canonical(data))
    result = ch.call(key,slot,data)
    budget(ch.rows,slot)
    return result


def compose(key,pool,old=None):
    name,before,delta,replacements,withdrawn = BOOKS[key]
    data = dict(stage='learn',project=name,instructions=WRITE,
                originals=material(pool,delta if old else before))
    if old:
        data.update(instructions=WRITE+UPDATE,prior=old,
                    supersedes=replacements,withdrawn=withdrawn)
    return data


def merge(old,reply):
    check(all(isinstance(reply.get(i),str) and reply[i].strip() for i in ('index','log'))
          and isinstance(reply.get('pages'),dict) and reply['pages']
          and all(k and isinstance(v,str) and v for k,v in reply['pages'].items()),'wiki_format')
    pages = (old['pages'] if old else {}) | reply['pages']
    log = (old['log'] if old else []) + [reply['log']]
    return dict(index=reply['index'],pages=pages,log=log)


def markdown(wiki):
    return '\n\n'.join(['# 索引',wiki['index']]+[
        '# '+k+'\n'+v for k,v in sorted(wiki['pages'].items())]+['# 更新记录',*wiki['log']])+'\n'


def maintain(ch,key,live):
    versions = []
    with project() as s:
        for version in (0,1):
            sync(s,key,version)
            with opened(s) as b:
                pool = inventory(b,key,version)
            old = versions[0] if version else None
            raw = ask(ch,key,'W'+str(version),compose(key,pool,old))
            wiki = merge(old,raw)
            stem = key+str(version)
            freeze(ROOT,stem,dict(pool=pool,wiki=wiki),live=live)
            path = ROOT/(stem+'.md')
            if live:
                with path.open('x',encoding='utf-8') as f:
                    f.write(markdown(wiki))
            check(path.read_text(encoding='utf-8')==markdown(wiki),'markdown_changed')
            versions.append(wiki)
            print(stem,'pages',len(wiki['pages']),'changes',len(raw['pages']),flush=True)
    return versions


def read(ch,key,lane,question,pool,first,wiki):
    data = dict(stage='judge',instructions=ANSWER+MORE,question=question,
                catalogue={i:p['title'] for i,p in pool.items()},originals=material(pool,first))
    if wiki:
        data['wiki'] = markdown(wiki)
    result = ask(ch,key,lane,data)
    seen = first.copy()
    extra = result.get('open')
    if isinstance(extra,list) and extra:
        seen.extend(list(dict.fromkeys(i for i in extra
                    if type(i) is str and i in pool and i not in first))[:4])
        if len(seen)>len(first):
            data = dict(data,instructions=ANSWER,originals=material(pool,seen))
            result = ask(ch,key,lane+'.more',data)
    return dict(answer=result,seen=seen)


def pair(b,ch,key,num,question,pool,shared,times):
    seen, answer = shared['seen'], shared['answer']
    sent = {i:pool[i] for i in seen}
    def inspect(obj):
        start = perf_counter_ns()
        errors = verify(b,key,sent,obj)
        times.append(perf_counter_ns()-start)
        return errors
    errors = inspect(answer)
    final, remaining = answer, []
    if errors:
        data = dict(stage='judge',question=question,instructions=ANSWER+REPAIR,
                    checks=errors,originals=material(pool,seen))
        final = ask(ch,key,'C'+str(num)+'.review',data)
        remaining = inspect(final)
    return dict(seen=seen,answer=None if remaining else final,errors=errors,remaining=remaining)


def questions(ch,key,wikis,live,times):
    for version,wiki in enumerate(wikis):
        with edition(key,version) as (b,pool):
            freeze(ROOT,key+str(version),dict(pool=pool,wiki=wiki),live=False)
            for n,(v,q,*_) in enumerate(ITEMS[key],1):
                if v!=version:
                    continue
                row = dict(version=v,question=q)
                start = perf_counter_ns()
                first = shortlist(pool,q)
                times['rank'].append(perf_counter_ns()-start)
                for arm in ('AB' if (n%2)==(key=='bay') else 'BA'):
                    row[arm] = read(ch,key,arm+str(n),q,pool,first,wiki if arm=='B' else None)
                row['C'] = pair(b,ch,key,n,q,pool,row['B'],times['verify'])
                freeze(ROOT,key+str(n)+'-qa',row,live=live)
                print(key,n,'seen',len(row['A']['seen']),len(row['B']['seen']),
                      'check',row['C']['errors'],flush=True)


def reconcile(channels,complete):
    records = [decode(p) for p in sorted((ROOT/'wire').glob('*--*.json'))]
    if complete:
        check(sorted(map(canonical,records))==sorted(canonical(r) for ch in channels.values()
              for r in ch.rows),'missing_or_extra')
    for k in ('thread_sha','turn_sha'):
        ids = [r[k] for r in records if r.get(k)]
        check(len(ids)==len(set(ids)),'thread_reuse')
    logical = {}
    for key in BOOKS:
        rows = [r for r in records if r['project']==key]
        logical[key] = {arm:total(members(rows,arm)) for arm in 'ABC'}
    return dict(complete=complete,physical=tally(records),logical=logical,
                groups={a:total(members(records,a)) for a in 'ABC'},
                artifacts={p.name:digest(p.read_bytes()) for p in sorted(ROOT.iterdir()) if p.is_file()},
                wire={r['project']+'--'+r['slot']:digest(canonical(r)) for r in records})


def trial(seal=False,live=False):
    if seal:
        check(not ROOT.exists() and not (DELIVERY/'总账.json').exists(),'occupied')
        for key in BOOKS:
            for v in (0,1):
                with edition(key,v) as (_,pool):
                    checked_text(canonical(compose(key,pool,{'prior':True} if v else None)))
    print('plan',freeze(ROOT,'约定',plan(),live=seal),flush=True)
    if seal:
        return
    if live:
        check(not (DELIVERY/'中断账.json').exists() and not (DELIVERY/'总账.json').exists()
              and {p.name for p in ROOT.iterdir()}=={'约定.json'},'closed_or_started')
        auth = subprocess.run(['codex','login','status'],cwd='/',capture_output=True,timeout=8)
        check(auth.returncode==0 and (auth.stdout+auth.stderr).strip()==b'Logged in using ChatGPT',
              'subscription_required')
    channels = {k:Channel(ROOT/'wire',live=live,cap=54,allowed={text for _,text in (a|d).values()})
                for k,(_,a,d,_,_) in BOOKS.items()}
    times = {k:dict(rank=[],verify=[]) for k in BOOKS}
    start = perf_counter_ns()
    try:
        wikis = {k:maintain(ch,k,live) for k,ch in channels.items()}
        for k,ch in channels.items():
            questions(ch,k,wikis[k],live,times[k])
        if live:
            write_json(ROOT/'timing.json',dict(total_ns=perf_counter_ns()-start,projects=times))
        book = reconcile(channels,True)
        print('ledger',freeze(DELIVERY,'总账',book,live=live),book['physical'],flush=True)
    except BaseException:
        if live:
            freeze(DELIVERY,'中断账',reconcile(channels,False),live=True)
        raise


if __name__=='__main__':
    cli = ArgumentParser(description=__doc__)
    phase = cli.add_mutually_exclusive_group()
    phase.add_argument('--seal',action='store_true')
    phase.add_argument('--live',action='store_true')
    trial(**vars(cli.parse_args()))
