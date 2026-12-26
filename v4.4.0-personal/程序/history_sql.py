"""受限统计。请求中的 SQL 仅在单次内存投影上执行，不接触来源数据库。"""
from contextlib import closing
import json
import re
import sqlite3
import time


FUNCTIONS = frozenset('count sum min max avg total length substr instr like glob coalesce ifnull lower upper round abs trim'.split())
SESSION_FIELDS = 'session total first_day last_day first_pos last_pos'.split()
MAX_EVENTS = 20000
MAX_TEXT = 16 * 1024 * 1024


def _table(sql):
    from worklog import check
    check(isinstance(sql,str) and 1<=len(sql)<=2048 and re.match(r'^\s*SELECT\b',sql,re.I)
          and not any(c in sql for c in (';','\x00','||','--','/*'))
          and not re.search(r'\b(with|join|union|except|intersect)\b',sql,re.I)
          and len(re.findall(r'\bselect\b',sql,re.I))==1, '只接受单表只读 SELECT')
    stmt = re.sub(r"'(?:[^']|'')*'","''",sql).strip()
    table = re.search(r'\bfrom\s+(events|sessions)(?:$|\s+(?:where|group|order|limit)\b)',stmt,re.I)
    check(table and len(re.findall(r'\bfrom\b',stmt,re.I))==1,
          '请直接查 events 或 sessions，不接受表别名或连接')
    return table[1].lower()


def _authorizer(target):
    # SQLite 也允许写 IN 表名来表示子查询。只放行一个顶层 SELECT。
    seen = False
    def authorize(action,table,arg,schema,origin):
        nonlocal seen
        if action==sqlite3.SQLITE_SELECT and not seen:
            seen = True
            return sqlite3.SQLITE_OK
        if action==sqlite3.SQLITE_READ and table==target and schema in ('main',None):
            return sqlite3.SQLITE_OK
        if action==sqlite3.SQLITE_FUNCTION and arg and arg.lower() in FUNCTIONS:
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY
    return authorize


def _events(db,rows,through,filtered):
    from worklog import check
    successors = {}
    links = 0
    # 先看较晚的记录。筛选可能跨过部分更正，此时只补查编号和状态，
    # 不把范围外的正文复制到投影中，且不能越过冻结位置。
    rows.sort(key=lambda r:(r['pos'],r['id']),reverse=True)
    for row in rows:
        eid = row['id']
        last,removed = successors.get(eid,(None,row['kind']=='withdraw'))
        if filtered and not last and row['source']!='markdown':
            while not removed:
                item = db.execute('SELECT id,kind FROM journal WHERE replaces=? AND pos<=?',
                                  (last or eid,through)).fetchone()
                if not item:
                    break
                links += 1
                check(links<=MAX_EVENTS,'关联更正超过查询预算，未返回部分统计')
                last,removed = item[0],item[1]=='withdraw'
                if last in successors:
                    last,removed = successors[last]
                    break
        if row['replaces']:
            successors[row['replaces']] = (last or eid,removed)
        yield tuple(row)+(last,removed)


def _copy(db,c,q,through,target):
    from worklog import FIELDS, check, scope_filters
    where,args = scope_filters(q)
    # 只将固定字段和绑定参数交给来源库。先筛选再计预算，避免对全库排序。
    fields = ','.join(FIELDS) if target=='events' else 'session,day,pos,length(CAST(text AS BLOB))'
    sql = 'SELECT '+fields+' FROM pool WHERE '+' AND '.join(where or ['1'])+' LIMIT ?'
    rows,size = [],0
    for row in db.execute(sql,[*args,MAX_EVENTS+1]):
        size += len(row['text'].encode()) if target=='events' else row[3]
        check(len(rows)<MAX_EVENTS and size<=MAX_TEXT,
              '超出只读查询预算，请用请求字段缩小范围，未返回部分统计')
        rows.append(row)
    if target=='events':
        c.execute('CREATE TABLE events('+fields+',updated_by,withdrawn)')
        marks = ','.join(['?']*(len(FIELDS)+2))
        c.executemany('INSERT INTO events VALUES('+marks+')',_events(db,rows,through,bool(where)))
    else:
        # 会话统计只复制三列，预先汇总后仅保留汇总表。
        c.execute('CREATE TABLE parts(session,day,pos)')
        c.executemany('INSERT INTO parts VALUES(?,?,?)',(r[:3] for r in rows))
        c.execute('CREATE TABLE sessions AS SELECT session,count(*) AS total,min(day) AS first_day,'
                  'max(day) AS last_day,min(pos) AS first_pos,max(pos) AS last_pos FROM parts GROUP BY session')
        c.execute('DROP TABLE parts')


def query(db,q,through):
    from worklog import Invalid, check, number
    sql = q.get('sql')
    target = _table(sql)
    requested = number(q.get('limit',25),1,2**63-1)
    take = min(100,requested)
    with closing(sqlite3.connect(':memory:',cached_statements=0)) as c:
        c.execute('PRAGMA temp_store=MEMORY')
        c.execute('PRAGMA trusted_schema=OFF')
        if hasattr(c,'setlimit'):
            c.setlimit(sqlite3.SQLITE_LIMIT_LENGTH,262144)
            c.setlimit(sqlite3.SQLITE_LIMIT_COLUMN,48)
        _copy(db,c,q,through,target)
        c.commit()
        c.execute('PRAGMA query_only=ON')
        c.set_authorizer(_authorizer(target))
        deadline = time.monotonic()+0.5
        steps = 0
        def stop():
            nonlocal steps
            steps+=1
            return int(steps>2500 or time.monotonic()>deadline)
        c.set_progress_handler(stop,1000)
        try:
            cur = c.execute(sql)
            names = [d[0] for d in cur.description]
            check(len(names)<=32)
            rows,more,length = [],False,0
            for row in cur:
                if len(rows)>=take:
                    more = True
                    break
                length+=len(json.dumps(row,ensure_ascii=False,allow_nan=False).encode())
                check(length<=65536,'结果过长，请用 substr 或减少返回列，未返回部分统计')
                rows.append(list(row))
            return dict(rows=rows,columns=names,more=more,limit=take,capped=take<requested)
        except (sqlite3.Error,sqlite3.Warning,TypeError) as exc:
            raise Invalid('只读查询被拒绝或超出预算，未返回部分统计') from exc
