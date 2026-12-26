"""Synthetic journal and current Markdown. No production vault or external services."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import os
import worklog as w
from test_worklog import event

class TraceTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name).resolve()
        env=patch.dict(os.environ,HOME=str(self.path))
        env.start()
        self.addCleanup(env.stop)
        self.md=self.path/'资料导航/工作维护记录.md'
        self.md.parent.mkdir()
        self.md.write_text('## 旧版\n先做甲\n')
    def get(self, op, **fields):
        return w.history(self.path,'workspace',dict(op=op,**fields),save=op=='append')
    def test_complete_and_frozen_chain(self):
        changes=[event(0,kind='decision')]
        changes.extend(event(i,session='meeting'+str(i),kind='correction',replaces='x'+str(i-1)) for i in range(1,30))
        changes.append(event(30,kind='withdraw',replaces='x29'))
        self.get('append',events=changes)
        first=self.get('trace',id='x16',limit=1000)
        self.assertEqual((first['total'], first['latest_id'],first['next_offset'],first['withdrawn']),(31,'x30',25,True))
        self.assertTrue(first['capped'])
        last=self.get('trace',id='x30',offset=first['next_offset'],if_view=first['view_id'])
        self.assertEqual([r['id'] for r in first['rows']+last['rows']],['x'+str(i) for i in range(31)])
        self.assertTrue(all(r['withdrawn'] for r in first['rows']+last['rows']))
        self.assertIsNone(last['updated_by'])
        now=self.get('trace',id='x2',through=4)
        self.assertEqual((now['total'],now['latest_id'],now['first_id'],now['withdrawn']),(4,'x3','x0',False))
        self.assertNotIn('x4', [r['id'] for r in now['rows']])
        self.assertRaises(ValueError,self.get,'trace',id='x4',through=4)
    def test_changes_do_not_silently_mix_results(self):
        v=self.get('describe')['view_id']
        note=self.get('search',terms=['先做甲'],if_view=v)['hits'][0]['id']
        self.assertFalse(self.get('trace',id=note,if_view=v)['explicit_links'])
        frozen=self.get('describe',through=0)['view_id']
        md=self.get('describe',only='notes')['view_id']
        self.get('append',events=[event(1)],expected_head=0)
        self.assertRaises(ValueError,self.get,'list',if_view=v)
        self.assertEqual(self.get('describe',only='notes',if_view=md)['notes'],1)
        self.md.write_text('## 今天\n去做乙\n')
        self.assertRaises(ValueError,self.get,'range',session='a',only='notes',if_view=md)
        self.assertEqual(self.get('list',through=0,if_view=frozen)['sessions'],[])
        self.assertRaises(ValueError,self.get,'append',events=[event(2)],expected_head=0)
        self.assertEqual(self.get('describe')['through'],1)
        self.assertRaises(ValueError,self.get,'append',events=[event(2)],expected_head=True)
        self.assertEqual(self.get('append',events=[event(2)],expected_head=1)['head'],2)
    def test_find_unlinked_change_after_record(self):
        self.get('append',events=[event(1,'白色旗帜'),event(2,'改用蓝色旗帜',session='b',day=None),event(3,'后补旗帜',session='c')])
        self.assertIsNone(self.get('trace',id='x1')['updated_by'])
        q=dict(from_pos=2,through=2)
        self.assertEqual([r['id'] for r in self.get('search',terms=['旗帜'],**q)['hits']],['x2'])
        self.assertEqual([r['session'] for r in self.get('list',**q)['sessions']],['b'])
        self.assertEqual(self.get('query',sql='SELECT id FROM events',**q)['rows'],[['x2']])
        self.assertRaises(ValueError,self.get,'search',terms=['旗帜'],from_pos=2)
        self.assertRaises(ValueError,self.get,'list',only='notes',from_pos=2)

    def test_legacy_undated_codex_replay_is_not_a_rewrite(self):
        x=event(0,source='codex',id='codex.'+'0'*64,session='codex.'+'1'*64,day=None)
        def save(*events):
            return w.history(self.path,'personal',dict(op='append',events=list(events)),save=True)
        save(x)
        dated=dict(x,day='2026-12-05')
        receipt=save(dated,dict(dated,id='codex.'+'2'*64))
        self.assertEqual((receipt['added'],receipt['repeated'],receipt['preserved_undated']),(1,1,1))
        self.assertRaises(ValueError,save,dict(dated,text='改写了旧文'))
        self.assertRaises(ValueError,save,dict(dated,id='codex.'+'2'*64,day='2026-12-06'))
        data=w.history(self.path,'personal',dict(op='read',id=x['id'],radius=0,through=1))
        self.assertIsNone(data['rows'][0]['day'])

    def test_trace_for_ordinary_message(self):
        self.get('append',events=[event(1),event(2)])
        self.assertEqual(self.get('trace',id='x1')['total'],1)
        for extra in (dict(offset=-1),dict(limit=True),dict(start=0),dict(if_view='stale')):
            self.assertRaises(ValueError,self.get,'trace',id='x1',**extra)
