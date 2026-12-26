"""Synthetic tests for local journal and authorized live notes. No external lookups."""
import io
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch
from contextlib import redirect_stdout
from concurrent.futures import ThreadPoolExecutor

import worklog as w
import 工作经历 as cli


def event(i, text='合約正本與藍牌', **rest):
    return dict(dict(id='x'+str(i),session='a',text=text,day='2026-12-12',role='user'),**rest)

class Journal(unittest.TestCase):
    def setUp(self):
        td=tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.home=Path(td.name).resolve()
        env=patch.dict(os.environ,HOME=str(self.home),TMPDIR=str(self.home))
        env.start()
        self.addCleanup(env.stop)
        self.v=self.home/'Documents/Obsidian/示例工作库'
        self.m=self.v/'资料导航/工作维护记录.md'
        self.m.parent.mkdir(parents=True)
        self.m.write_text('# 仅说明\n## 2026-12-21 后续\n更正仅作线索\n## 2026-12-10 过去\n初稿。')
        self.folder=self.v/'04-历史记录/反馈'
        self.folder.mkdir(parents=True)
        (self.folder/'提示.md').write_text('仅个人反馈')
        self.directory=w.root_key(self.v,'workspace')
    def get(self,op='describe',**kw):
        return w.history(self.v,'workspace',dict(op=op,**kw))
    def save(self,*es):
        return w.history(self.v,'workspace',dict(op='append',events=list(es)),save=True)
    def sql(self,s,**kw):
        return self.get('query',sql=s,**kw)
    def test_no_database_no_writes_and_no_duplicate_note_index(self):
        self.assertEqual(self.get()['notes'],2)
        self.assertFalse(self.directory.exists())
        self.save(event(1))
        self.assertEqual(self.sql('select count(*) from events',only='journal')['rows'],[[1]])
        before=[(p.name,p.stat().st_mtime_ns) for p in self.directory.iterdir()]
        hit=self.get('search',terms=['初稿'])['hits'][0]
        self.assertIn('更正',self.get('later',id=hit['id'])['hits'][0]['snippet'])
        self.m.write_text('## 2026-12-22 改了\n不同')
        with self.assertRaises(ValueError):self.get('read',id=hit['id'])
        self.assertEqual(before,[(p.name,p.stat().st_mtime_ns) for p in self.directory.iterdir()])
    def test_markdown_identity_on_prepend(self):
        before=self.get('search',terms=['线索'])['hits'][0]
        self.m.write_text('## 2026-12-22 记录\n新事项\n'+self.m.read_text().split('\n',1)[1])
        self.assertIn('更正',self.get('read',id=before['id'],radius=0)['rows'][0]['text'])
    def test_retry_atomic_conflict_and_first_failure(self):
        with self.assertRaises(ValueError):self.save(event(1),event(1,'不相同'))
        self.assertEqual(self.get()['through'],0)
        self.assertEqual(self.save(event(1),event(1))['repeated'],1)
        with self.assertRaises(ValueError):self.save(event(2,'批量失败'),event(1,'冲突'))
        self.assertEqual(self.get()['through'],1)
        self.assertFalse(self.get('search',terms=['批量失败'])['hits'])
    def test_concurrent_idempotent_writes(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            rows=list(pool.map(lambda i:self.save(event(i%6)),range(16)))
        self.assertEqual(sum(r['added'] for r in rows),6)
        self.assertEqual(self.get()['through'],6)
    def test_index_failure_rolls_back(self):
        self.save(event(1))
        with patch.object(w,'fold',side_effect=['OK',ValueError()]),self.assertRaises(ValueError):
            self.save(event(2),event(3))
        self.assertEqual(self.get()['through'],1)
        self.assertEqual(self.save(event(3))['head'],2)
    def test_scope_and_vault_replacement(self):
        self.save(event(1,'本工作库独有'))
        personal=w.history(self.v,'personal',dict(op='search',terms=['工作库']))
        self.assertEqual(personal['hits'],[])
        self.assertFalse(self.get('search',terms=['个人反馈'])['hits'])
        self.v.rename(self.v.parent/'原库')
        self.m.parent.mkdir(parents=True)
        self.m.write_text('新库')
        self.assertEqual(self.get()['through'],0)
    def test_hardlinked_note(self):
        os.link(self.m,self.home/'副本')
        with self.assertRaises(ValueError):self.get()
    def test_linked_notes_dir(self):
        self.m.parent.rename(self.v/'其他')
        self.m.parent.symlink_to(self.v/'其他')
        with self.assertRaises(ValueError):self.get()
    def test_database_perms_and_links(self):
        self.save(event(1))
        p=self.directory/'events.sqlite'
        self.assertEqual(p.stat().st_mode & 0o777,0o600)
        os.link(p,self.home/'link')
        with self.assertRaises(ValueError):self.get()
        (self.home/'link').unlink()
        p.chmod(0o644)
        with self.assertRaises(ValueError):self.save(event(2))
    def test_journal_never_takes_md_id(self):
        for e in [event(1,id='md.1'),event(2,session='md.2'),event(1,source='markdown'),
                  event(3,role='system'),event(4,day='2026-02-29'),event(5,x='bad'),event(6,'\x00')]:
            with self.subTest(e=e),self.assertRaises(ValueError):self.save(e)
    def test_history_link_and_opaque_update(self):
        self.save(event(1,kind='decision'),event(2,'改到北门',session='b',kind='correction',replaces='x1'),
                  event(3,'改为大厅',session='c',kind='correction',replaces='x2'))
        for n,target in [(1,None),(2,'x2'),(3,'x3')]:
            r=self.get('search',terms=['合约正本'],through=n)
            self.assertEqual(r['hits'][0]['updated_by'],target)
            self.assertEqual(r['notes'],0)
            self.assertEqual(self.sql("SELECT updated_by FROM events WHERE id='x1'",through=n)['rows'],[[target]])
        self.assertEqual(self.get('later',id='x1')['updated_by'],'x3')
        self.assertEqual(self.get('read',id='x3')['rows'][0]['text'],'改为大厅')
        self.assertFalse(self.get('search',terms=['改为大厅'],through=1)['hits'])
        self.assertEqual(self.get('search',terms=['蓝牌'],through=0)['hits'],[])
        with self.assertRaises(ValueError):self.get(through=4)
        with self.assertRaises(ValueError):self.get(through=1,only='all')
    def test_no_revival_or_agent_overwrite(self):
        self.save(event(1))
        for role in ('assistant','tool','feedback'):
            with self.assertRaises(ValueError):self.save(event(2,role=role,kind='correction',replaces='x1'))
        self.save(event(2,'已撤',kind='withdraw',replaces='x1'))
        for uid in ('x1','x2','unknown'):
            with self.assertRaises(ValueError):self.save(event(3,kind='correction',replaces=uid))
        self.assertTrue(self.get('search',terms=['蓝牌'])['hits'][0]['withdrawn'])
        self.assertEqual(self.sql("SELECT count(*) FROM events WHERE withdrawn=1")['rows'],[[2]])
    def test_no_link_no_invention(self):
        self.save(event(1),event(2,'暂缓',session='b'))
        self.assertIsNone(self.get('search',terms=['蓝牌'])['hits'][0]['updated_by'])
    def test_read_window_long_content(self):
        body='甲'*6000+'ＡＢＣ收據'+'。'*9000
        self.save(event(1,'旁白'),event(2,body),event(3,'他人',session='b'),event(4,'补充'))
        hit=self.get('search',terms=['abc收据'])['hits'][0]
        self.assertEqual(hit['match_at'],6000)
        self.assertIn('ＡＢＣ收據',hit['snippet'])
        self.assertEqual([r['id'] for r in self.get('read',id='x2')['rows']],['x1','x2','x4'])
        joined=''
        while True:
            r=self.get('read',id='x2',radius=0,start=len(joined))['rows'][0]
            joined+=r['text']
            if not r['next_start']:break
        self.assertEqual(joined,body)
    def test_search_exact_short_and_quoted(self):
        self.save(event(1),event(2,'hello "A" NOT 12%'),event(3,'蓝牌'),event(4,'仅合约'))
        for key,n in [('蓝',2),('蓝牌',2),('合約',2),('藍牌',2),('約正本',1),('HELLO "a"',1),('12%',1),('NOT',1)]:
            self.assertEqual(len(self.get('search',terms=[key])['hits']),n)
        self.assertEqual(len(self.get('search',terms=['蓝牌','合约'])['hits']),1)
        self.assertEqual(len(self.get('search',terms=['合约正本','蓝牌'],match='any')['hits']),2)
    def test_limit_offset_day_role(self):
        self.save(event(1),event(2,role='tool'),event(3,role='tool',day='2026-12-20'))
        first=self.get('search',terms=['蓝牌'],role='tool',limit=1)
        self.assertTrue(first['more'])
        self.assertEqual(first['hits'][0]['id'],'x3')
        self.assertEqual(self.get('search',terms=['蓝牌'],role='tool',limit=1,
                                  offset=first['next_offset'])['hits'][0]['id'],'x2')
        self.assertEqual(self.get('list',until='2026-12-13',only='journal')['sessions'][0]['total'],2)
    def test_sql_bounded_and_readonly(self):
        self.save(event(1))
        for sql in ['ATTACH DATABASE','DROP TABLE events','SELECT * FROM sqlite_master',
                    'SELECT load_extension(1) FROM events','SELECT * FROM journal',
                    'SELECT * FROM events; DELETE FROM events','PRAGMA user_version',
                    'SELECT count(*) FROM events a, events b','SELECT randomblob(123) FROM events',
                    'SELECT * FROM events JOIN events','SELECT * FROM events WHERE id IN (SELECT id FROM events)']:
            with self.subTest(sql=sql),self.assertRaises(ValueError):self.sql(sql)
        self.assertEqual(self.sql('SELECT count(*) FROM events')['rows'],[[3]])
        self.assertTrue(self.sql('SELECT id FROM events',limit=1)['more'])
        self.assertEqual(self.sql("SELECT role,count(*) FROM events GROUP BY role ORDER BY role")['rows'],
                         [['note',2],['user',1]])
    def test_bounded_aggregate_failure(self):
        self.save(event(1,'甲'*32000))
        with self.assertRaises(ValueError):self.sql('SELECT text FROM events')
        self.assertEqual(self.sql('SELECT sum(length(text)) FROM events',only='journal')['rows'],[[32000]])
    def test_only_authorized_append(self):
        q=dict(op='append',events=[event(1)])
        for caller,save in [('reader',True),('manual',False),('grok',True),('agent',True)]:
            with self.assertRaises(ValueError):w.history(self.v,'workspace',q,caller=caller,save=save)
        self.assertFalse(self.directory.exists())
    def test_cli_errors_leak_no_content(self):
        for data in (b'{"op":"list","op":"read"}',b'{"text":"sensitive"}',b'{"op":"append","events":[]}'):
            buf=io.StringIO()
            with redirect_stdout(buf):
                code=cli.execute('manual',False,stream=io.BytesIO(data))
            self.assertNotIn('sensitive',buf.getvalue())
            self.assertEqual(code,2)

    def test_large_page_request_is_clipped_and_continuable(self):
        self.save(*(event(i) for i in range(62)))
        pages=[]
        for offset in [0,25,50]:
            page=self.get('search',terms=['蓝牌'],limit=100,offset=offset)
            self.assertTrue(page['capped'])
            self.assertEqual(page['next_offset'],offset+25 if offset<50 else None)
            pages.extend(h['id'] for h in page['hits'])
        self.assertEqual((len(set(pages)),len(pages)),(62,62))
        self.assertIn('glob',self.get()['limits']['sql_functions'])
        self.assertEqual(self.sql("SELECT count(*) FROM events WHERE id GLOB 'x[0-9]'")['rows'],[[10]])
        self.assertTrue(self.sql("SELECT id FROM events",limit=750)['capped'])
        for lim in [-1,0,True]:
            with self.assertRaises(ValueError):self.get('list',limit=lim)

