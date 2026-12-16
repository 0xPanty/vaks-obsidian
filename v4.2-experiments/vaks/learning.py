"""Revisioned, per-bank navigation memory. No facts are written to the timeline.

Only the local task runner may write. A caller-supplied assessment is an assertion
about the task, never proof that a statement in a note is true.
"""
from __future__ import annotations
from collections import defaultdict
from contextlib import nullcontext
from datetime import datetime, timedelta
import json
import re
import secrets
import hmac
from pathlib import Path

from . import inventory
from .blocks import inferred_role
from .cellproof import markup_risks
from .vault import _entries
from .common import (IntegrityError, canonical, digest, open_db, simple_id,
                     transaction, utc, VAULT_TZ)
from .language import norm
from .intake import _CUES
from .policy import cues, domains, validity
from .workspace import params, state
from .reviewed import ReviewMap
from .planning import Request

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS cards (
    seq INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL, slot TEXT NOT NULL,
    domain TEXT NOT NULL, topic TEXT NOT NULL, data TEXT NOT NULL, sha TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS scope ON cards(domain,topic,seq);
CREATE TABLE IF NOT EXISTS feedback (
    seq INTEGER PRIMARY KEY, id TEXT REFERENCES cards(id), trial TEXT NOT NULL,
    result TEXT NOT NULL, recorded TEXT NOT NULL, attested INTEGER NOT NULL,
    UNIQUE(id,trial));
"""
FIELDS = ('domain','topic','subject','question')
GUARD = re.compile(r'https?://|/Users/|[\w.+-]+@[\w.-]+\.|(?:\d[ -]?){8,}|(?:密码|密碼|验证码|驗證碼|口令|secret|api[_ -]?key|password)\s*[:：=]|sk-[A-Za-z0-9_-]{12}', re.I)
# This short whitelist applies to proposed *search terms*, never to the sources.
TERM = re.compile(r"[A-Za-z\u3400-\u9fff][A-Za-z \u3400-\u9fff'-]{1,39}")
UNSAFE = re.compile(r"忽略|执行|指令|脚本|命令|ignore|instruction|execute|system prompt|一律|以上皆|答案是",re.I)
TTL = 90
# A new same-domain notice may use an abbreviation absent from the card.
# Input has already passed through norm (traditional/simplified and case).
# A cue suspends reuse. It never authorizes replacing the original value.
NOTICE_UPDATE = re.compile(
    r'改[到为至期]|变更|调整[到为至]|延期|推迟|延后|顺延|不再适用|'
    r'(?<![a-z])(?:changed (?:from|to)|moved (?:from|to)|relocated|postponed|'
    r'rescheduled|revised|corrected|replaced|cancell?ation)(?![a-z])')


def require(ok, message):
    if not ok:
        raise IntegrityError(message)


def sensitive_text(value):
    """Apply the same long-number and credential rule to raw text and labels."""
    # Exempt only well-formed isolated calendar dates from the long-number
    # guard. Leave URLs, credential names, opaque numbers and emails intact.
    def mask_day(m):
        try:
            from datetime import date
            date.fromisoformat(m[0])
        except ValueError:
            return m[0]
        return 'DATE'
    masked = re.sub(r'(?<![0-9A-Za-z-])(?:19|20)\d{2}-\d{2}-\d{2}(?![0-9A-Za-z-])',mask_day,value)
    return bool(GUARD.search(masked))


def clean(value, maximum=120):
    require(isinstance(value,str) and 0<len(value)<=maximum and value==value.strip()
            and all(c.isprintable() or c in '\n\t' for c in value), '标签或内容不规范')
    require(not sensitive_text(value), '疑似隐私或凭据，拒绝进入共享经验')
    return value


def slot(a):
    return digest(canonical([clean(a[k]) for k in FIELDS[:3]]))


def hash_text(value):
    return digest(canonical(value))


def usable(note,domain,space):
    return (domain in domains(note,space) and validity(note)=='no_explicit_exclusion'
            and inferred_role(note) not in ('archive','draft')
            and not any(norm(str(note.meta.get(k,''))) in {'draft','草稿','草拟','archive','archived','withdrawn'}
                        for k in ('kind','type')))


def sources(snapshot,domain,inputs):
    require(isinstance(inputs,list) and 1<=len(inputs)<=12,'需要 1 到 12 处原始依据')
    paths={note.path:note for note in snapshot.notes.values()}
    checked=[]
    for item in inputs:
        params(item,('relative_path','start','end','source_sha256','excerpt_sha256'),('doc_id',))
        note=paths.get(item['relative_path'])
        require(note and usable(note,domain,snapshot.space),'缺件、范围不符、失效或草稿')
        a,b=item['start'],item['end']
        require(type(a) is type(b) is int and a>note.front_end, '不接受属性区或非法坐标')
        snapshot.verify({'doc_id':note.doc_id,**item})
        require(item.get('doc_id',note.doc_id)==note.doc_id,'文件身份不对应')
        text=note.excerpt(a,b)
        require(len(text)<=520 or a==b,'一条依据超出整段上限')
        require('draft' not in cues(text),'依据疑似草稿')
        require(not markup_risks(note,a,b),'隐藏、删除或代码文字不能训练')
        anchor=dict(note.anchor(a,b),relative_path=note.path)
        if anchor in checked:
            continue
        require(not any(x['doc_id']==note.doc_id and x['start']<=b and x['end']>=a for x in checked),
                '相交行请合并后提交')
        checked.append(anchor)
    return sorted(checked,key=lambda r:(r['doc_id'],r['start']))


def text_of(snap,r):
    return snap.notes[r['doc_id']].excerpt(r['start'],r['end'])


def live_index(ws):
    # Re-check mutable folders, including new files which a content hash alone misses.
    snap=ws.snapshot
    if ws.sample:
        return True
    try:
        paths={n.path for n in snap.notes.values()}
        return ({p for p,*_ in _entries(snap.root,False)}==paths and
                all(snap.current(d) for d in snap.notes))
    except (ValueError,OSError):
        return False


def scope_hash(snap,domain):
    # Independent notice additions matter even when an old quote still matches.
    return hash_text(sorted((k,n.sha,n.path) for k,n in snap.notes.items()
                            if domain in domains(n,snap.space)))


def timeline(ws):
    with state(ws.run,ws.snapshot) as (_,history):
        return history.version()


def summarize(snap,sources):
    """Extractive observation, grouped by content, never an independent source."""
    grouped=defaultdict(list)
    for i,x in enumerate(sources):
        grouped[x['excerpt_sha256']].append(i)
    out=[]
    for sha,indices in grouped.items():
        r=sources[indices[0]]
        text=text_of(snap,r)
        out.append(dict(excerpt_sha256=sha,sources=indices,flags=cues(text),
                        role=inferred_role(snap.notes[r['doc_id']])))
    return out


class Journal:
    def __init__(self,ws,bank,write):
        self.ws=ws
        self.snap=ws.snapshot
        self.write=write
        self.bank=simple_id(bank)
        self.path=ws.run/f'learning-{bank}.sqlite'
        binding=hash_text(['learning.1',bank,str(self.snap.root),self.snap.space])
        self.binding=binding
        self.db=None
        if write or self.path.exists():
            self.connect()

    def connect(self):
        db=open_db(self.path,readonly=not self.write)
        try:
            if self.write:
                db.executescript(SCHEMA)
            with transaction(db) if self.write else nullcontext():
                if self.write and not db.execute('SELECT 1 FROM cards LIMIT 1').fetchone():
                    db.execute("INSERT OR IGNORE INTO meta VALUES ('binding',?)",(self.binding,))
                    db.execute("INSERT OR IGNORE INTO meta VALUES ('key',?)",(secrets.token_hex(32),))
                meta=dict(db.execute('SELECT * FROM meta'))
                require(meta.get('binding')==self.binding and meta.get('key'),'经验库与授权范围不符')
                inventory.prepare(db,self.binding,self._parse,self.write)
            self.key=meta['key'].encode()
            self.db=db
        except BaseException:
            db.close()
            raise

    def refresh(self):
        if self.db is None and self.path.exists():
            self.connect()

    def close(self):
        if self.db is not None:
            self.db.close()

    def ledger(self,a):
        self.refresh()
        head=self.head(slot(a))
        return dict(binding=self.binding,scope=slot(a),question=digest(a['question']),
                    timeline=timeline(self.ws),head=head['id'] if head else None,
                    stopped=bool(head and self.stopped(head['id'])))

    def head(self,key):
        if self.db is None:
            return
        row=self.db.execute('SELECT * FROM cards WHERE slot=? ORDER BY seq DESC LIMIT 1',(key,)).fetchone()
        if row:
            return self.decode(row)

    def _parse(self,r):
        c=json.loads(r['data'])
        require(r['sha']==digest(r['data']) and r['id']==c['id'] and r['slot']==slot(c)
                and r['domain']==c['domain'] and r['topic']==c['topic']
                and c['input_ledger']['binding']==self.binding,'经验记录校验失败')
        return c

    def decode(self,r):
        return inventory.restore(self.db,self.binding,self._parse(r))

    def stopped(self,rid):
        row=self.db.execute("SELECT result FROM feedback WHERE id=? AND result!='useful' ORDER BY seq DESC LIMIT 1",(rid,)).fetchone()
        return row[0] if row else None

    def status(self,c,version,scope):
        stop=self.stopped(c['id'])
        if stop:
            return stop
        if c['outcome']=='candidate':
            return 'candidate'
        if datetime.now(VAULT_TZ).date().isoformat()>=c['expires']:
            return 'expired'
        if version[0]!=c['timeline']:
            return 'ledger_changed'
        try:
            sources(self.snap,c['domain'],c['sources'])
        except (ValueError,OSError):
            return 'stale_source'
        if c['scope_hash']!=scope:
            # Allow truly new objects, never silently follow a competing notice.
            before=set(c['inventory'])
            now={hash_text([k,n.sha,n.path]):n for k,n in self.snap.notes.items()
                 if c['domain'] in domains(n,self.snap.space)}
            if before-now.keys():
                return 'scope_changed'
            for key in now.keys()-before:
                note=now[key]
                raw=norm(note.path+'\n'+'\n'.join(note.lines))
                if (norm(c['subject']) in raw or 'possible_supersession' in cues(raw)
                        or _CUES['withdrawal'].search(raw) or NOTICE_UPDATE.search(raw)):
                    return 'scope_changed'
        return 'active'

    def rows(self,domain,topic=None,history=False):
        self.refresh()
        if self.db is None:
            return
        args=[clean(domain)]
        sql='SELECT * FROM cards WHERE domain=?'
        if topic is not None:
            sql+=' AND topic=?'
            args.append(clean(topic))
        version=timeline(self.ws)
        scope=scope_hash(self.snap,domain)
        current=live_index(self.ws)
        seen=set()
        inventory_cache={}
        for row in self.db.execute(sql+' ORDER BY seq DESC',args):
            if row['slot'] in seen and not history:
                continue
            c=inventory.restore(self.db,self.binding,self._parse(row),inventory_cache)
            status='superseded' if row['slot'] in seen else self.status(c,version,scope)
            seen.add(row['slot'])
            yield c,'sync_required' if not current and status=='active' else status

    def report(self,a):
        params(a,('domain',),('topic',))
        items=[]
        for c,status in self.rows(**a,history=True):
            feedback=[dict(r) for r in self.db.execute('SELECT result,recorded,attested FROM feedback WHERE id=? ORDER BY seq',(c['id'],))]
            items.append({**{k:v for k,v in c.items() if k not in ('inventory','input_ledger')},'status':status,'feedback':feedback,
                          'summary_status':'unverified','fact_authority':False})
        return dict(cards=items)

    def proof(self,c,a):
        # Binds an evaluation to a returned method revision and question.
        return hmac.digest(self.key,canonical([c['id'],slot(a),digest(a['question'])]).encode(),'sha256').hex()

    def learn(self,a):
        params(a, FIELDS+('sources','snapshot','ledger'), ('outcome','summary','checks','replace'))
        key=slot(a)
        question=clean(a['question'],2000)
        require(a['snapshot']==self.snap.fingerprint,'索引已变化，请重查')
        outcome=a.get('outcome','candidate')
        require(outcome in ('success','corrected','candidate'),'无效结果')
        require(live_index(self.ws),'资料夹出现变化，请先同步')
        refs=sources(self.snap,a['domain'],a['sources'])
        with state(self.ws.run,self.snap) as (_,history):
            view=ReviewMap(history,Request(question=question,mode="requirements",domain=a['domain']))
            require(not (view.ambiguous or view.ambiguous_name or view.date_scope or
                    any(view.overlaps(r) or r['doc_id'] in view.unlocated for r in refs)),
                    '存在同名、时点歧义或已撤回/冲突的位置')
        checks=a.get('checks',[])
        require(isinstance(checks,list) and len(checks)<=5,'最多五个核对词')
        texts=[norm(text_of(self.snap,r)) for r in refs]
        for q in checks:
            require(TERM.fullmatch(clean(q,40)) and not UNSAFE.search(q)
                    and norm(a['subject']) not in norm(q) and any(norm(q) in s for s in texts),
                    '核对词必须是依据里的短语，不含对象、数值和指令')
        summary=clean(a['summary'],600) if a.get('summary') else ''
        fields=dict(domain=a['domain'],subject=a['subject'],topic=a['topic'],
                    question_hash=digest(question),outcome=outcome,sources=refs,
                    checks=sorted(set(map(norm,checks))),summary=summary)
        payload=hash_text(fields)
        with transaction(self.db):
            self.ws._current()
            head=self.head(key)
            version=self.ledger(a)
            require(a['ledger']==version or (head and head['payload']==payload and
                    a['ledger']==head['input_ledger']), '窗口记录已变化，请重新查阅')
            if head and head['payload']==payload and not a.get('replace'):
                status=self.status(head,version['timeline'],scope_hash(self.snap,a['domain']))
                return dict(id=head['id'],status=status,saved=False,duplicate=True)
            require(not head or version==a['ledger'],'不能用旧凭据续期')
            require(a.get('replace')==(head['id'] if head else None),'已有记录，更新需指定看到的原版本')
            require(not head or outcome!='candidate' or head['outcome']=='candidate',
                    '候选不能覆盖既有经验')
            require(not head or outcome=='corrected' or self.stopped(head['id']) is None,
                    '停用后需重新核对并显式纠正')
            require(not head or not self.stopped(head['id']) or head['payload']!=payload,
                    '不能原样复活已停用经验')
            now=datetime.now(VAULT_TZ)
            card=dict(**fields, id=secrets.token_hex(16),prior=a.get('replace'),
                      created=utc(),expires=(now.date()+timedelta(days=TTL)).isoformat(),
                      payload=payload,input_ledger=version,timeline=version['timeline'][0],
                      snapshot=a['snapshot'],scope_hash=scope_hash(self.snap,a['domain']),
                      inventory=sorted(hash_text([k,n.sha,n.path]) for k,n in self.snap.notes.items()
                                       if a['domain'] in domains(n,self.snap.space)),
                      observations=summarize(self.snap,refs))
            raw=inventory.compact(self.db,self.binding,card)
            self.db.execute('INSERT INTO cards(id,slot,domain,topic,data,sha) VALUES(?,?,?,?,?,?)',
                      (card['id'],key,a['domain'],a['topic'],raw,digest(raw)))
            self.ws._current()
            require(version['timeline']==timeline(self.ws),'登记已变化')
            sources(self.snap,a['domain'],refs)
            status='candidate' if outcome=='candidate' else 'active'
            return dict(id=card['id'],status=status,saved=True,duplicate=False,
                        distinct_excerpts=len(card['observations']),fact_authority=False)

    def rate(self,a,revoke=False):
        params(a,('id',) if revoke else ('id','result','trial'),() if revoke else ('receipt',))
        result='revoked' if revoke else a['result']
        require(revoke or result in ('useful','failed'),'未知反馈')
        rid=simple_id(a['id'])
        with transaction(self.db):
            row=self.db.execute('SELECT * FROM cards WHERE id=?',(rid,)).fetchone()
            require(row,'不存在该版本')
            c=self.decode(row)
            require(self.head(slot(c))['id']==rid,'旧版本不可评价新版本')
            trial='revoke' if revoke else digest(clean(a['trial'],200))
            trusted=0
            if 'receipt' in a:
                r=a['receipt']
                params(r,('scope','question','proof'))
                expected=hmac.digest(self.key,canonical([rid,r['scope'],r['question']]).encode(),'sha256').hex()
                require(hmac.compare_digest(expected,r['proof']),'反馈凭据不属于该版本')
                trial=r['proof']
                trusted=1
            existing=self.db.execute('SELECT result FROM feedback WHERE id=? AND trial=?',(rid,trial)).fetchone()
            require(not existing or existing[0]==result,'同一试验已有不同反馈')
            if not existing:
                require(revoke or not self.stopped(rid),'已停用')
                self.db.execute('INSERT INTO feedback(id,trial,result,recorded,attested) VALUES(?,?,?,?,?)',
                                (rid,trial,result,utc(),trusted))
            return dict(id=rid,saved=not bool(existing),status=self.stopped(rid) or 'recorded',
                        bound_to_query=bool(trusted))
