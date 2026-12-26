"""Scoped read projections, using only synthetic data in memory or temporary HOME."""
import sqlite3
import unittest
from unittest.mock import patch

import history_sql as sql
import test_worklog as fixtures
import worklog as w


event = fixtures.event


class ScopedSQL(unittest.TestCase):
    def setUp(self):
        fixture = fixtures.Journal()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        self.v = fixture.v
        self.get,self.save,self.sql = fixture.get,fixture.save,fixture.sql

    def test_sessions_track_list_and_filters(self):
        self.save(event(1,day=None),event(2,role='tool',session='b'),
                  event(3,kind='result'),event(4,day='2026-12-18'))
        for scope in ({},{'only':'notes'},{'through':0},{'through':2},
                      {'role':'tool'},{'source':'manual','kind':'message'},
                      {'since':'2026-12-12','until':'2026-12-12'}):
            with self.subTest(scope=scope):
                page = self.sql('SELECT * FROM sessions ORDER BY session',**scope)
                self.assertEqual(page['columns'],sql.SESSION_FIELDS)
                expected = self.get('list',**scope)['sessions']
                self.assertEqual([dict(zip(page['columns'],r)) for r in page['rows']],
                                 sorted(expected,key=lambda r:r['session']))
        self.assertEqual(self.sql('SELECT count(*),sum(total) FROM SESSIONS WHERE total>1',
                                  only='journal')['rows'],[[1,3]])
        self.assertTrue(self.sql('SELECT session FROM sessions ORDER BY session',limit=1)['more'])

    def test_hidden_corrections_follow_snapshot_without_hidden_text(self):
        self.save(event(1,'start',role='assistant'),
                  event(2,'outside',session='b',kind='correction',replaces='x1'),
                  event(3,'middle',kind='correction',replaces='x2'),
                  event(4,'outside',session='c',kind='withdraw',replaces='x3'))
        statement = 'SELECT id,text,updated_by,withdrawn FROM events ORDER BY pos'
        for n,last,removed in [(1,None,0),(2,'x2',0),(3,'x3',0),(4,'x4',1)]:
            rows = self.sql(statement,session='a',role='assistant',through=n)['rows']
            self.assertEqual(rows,[['x1','start',last,removed]])
        self.assertEqual(self.sql(statement,session='a')['rows'],
                         [['x1','start','x4',1],['x3','middle','x4',1]])
        with patch.object(sql,'MAX_EVENTS',1),self.assertRaises(ValueError):
            self.sql(statement,role='assistant')

    def test_request_filters_precede_row_cap_sql_where_does_not(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        w.init(db)
        # Fill the journal directly to exercise the real row boundary without building an FTS index.
        db.executemany("INSERT INTO journal(id,session,role,day,text) VALUES(?,'old','tool','2026-12-11','x')",
                       ((str(i),) for i in range(20000)))
        db.execute("INSERT INTO journal(id,session,role,day,text) VALUES('target','new','user','2026-12-12','y')")
        top = w.view(db,self.v,'workspace',{'only':'journal'})['through']
        def run(statement,**kw):
            return sql.query(db,dict(sql=statement,**kw),top)['rows']
        for table in ('events','sessions'):
            with self.assertRaises(ValueError):
                run("SELECT count(*) FROM "+table+" WHERE session='new' LIMIT 1")
            for scope in ({'session':'new'},{'role':'user'},{'since':'2026-12-12'}):
                self.assertEqual(run('SELECT session FROM '+table,**scope),[['new']])
        self.assertEqual(run('SELECT count(*) FROM events',until='2026-12-11'),[[20000]])
        self.assertEqual(run('SELECT total FROM sessions',until='2026-12-11'),[[20000]])
        trace = []
        db.set_trace_callback(trace.append)
        self.assertEqual(run('SELECT id AS marker FROM events',session='new'),[['target']])
        self.assertFalse(any('marker' in s for s in trace))

    def test_budget_counts_utf8_only_in_scope(self):
        self.assertEqual(sql.MAX_TEXT,16*1024*1024)
        self.save(event(1,'甲乙'),event(2,'x',session='b'))
        with patch.object(sql,'MAX_TEXT',6):
            for table in ('events','sessions'):
                statement = 'SELECT count(*) FROM '+table
                with self.assertRaises(ValueError):
                    self.sql(statement,only='journal')
                self.assertEqual(self.sql(statement,session='a')['rows'],[[1]])

    def test_sessions_still_require_single_read_and_valid_scope(self):
        for scope in ({'session':"a' OR 1"},{'source':None},{'role':1},{'kind':[]},
                      {'since':'2026-02-29'},{'since':'2026-12-12','until':'2026-12-01'}):
            with self.subTest(scope=scope),self.assertRaises(ValueError):
                self.sql('SELECT * FROM sessions',**scope)
        for statement in ('SELECT text FROM sessions','SELECT folded FROM events',
                          'SELECT * FROM sessions, events','SELECT * FROM parts',
                          'SELECT * FROM sessions WHERE total IN (SELECT pos FROM events)',
                          'SELECT (session,total,first_day,last_day,first_pos,last_pos) IN sessions FROM sessions',
                          'SELECT randomblob(8) FROM sessions','SELECT * FROM sessions; DELETE FROM sessions',
                          'SELECT * FROM sessions JOIN events','SELECT * FROM sqlite_master'):
            with self.subTest(sql=statement),self.assertRaises(ValueError):
                self.sql(statement)
