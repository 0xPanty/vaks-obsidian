"""Development regressions for 4.1. Synthetic cases only."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from contextlib import contextmanager
from unittest.mock import patch
from shutil import copyfile
import json

from vaks.flow import run_local,sync
from vaks.workspace import Workspace
from vaks.notebook import Book
from vaks.common import canonical
from vaks.impact import profile,question_risk
from vaks.relations import _edition_pair
from lab.demo4 import FIXTURE,load


class Review(TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder=Path(temp.name)/'notes'
        self.run=Path(temp.name)/'state'
        self.folder.mkdir()
        self.put('A','B')
        self.update()
        self.put('C')
        p,=self.update()['proposals']
        self.p=p
        d=load('decision')
        d['proposal']=p['id']
        for item in d['sources']:
            item['anchor'].pop('doc_id')
        self.d=d

    def update(self,**kw):
        return sync(self.folder,self.run,'社团','社团',**kw)

    def put(self,*keys):
        for c in keys:
            copyfile(FIXTURE/(c+'.md'),self.folder/(c+'.md'))

    def invoke(self,cmd,**payload):
        with Workspace.open(self.run,semantic='off') as ws:
            return run_local(ws,'社团','pilot',cmd,payload)

    def sign(self):
        v=self.invoke('preview',**self.d)
        return self.invoke('approve',decision=v['decision'],token=v['token'],reviewer='复核甲')['card']

    def test_renew_requires_new_preview(self):
        preview=self.invoke('preview',**self.d)
        (self.folder/'社刊.md').write_text('松林美术社创作风景水彩。')
        out=self.update()
        self.assertEqual(out['renewed'],[self.p['id']])
        self.assertEqual(self.invoke('pending')['needs_refresh'],[])
        with self.assertRaises(ValueError):
            self.invoke('approve',decision=preview['decision'],token=preview['token'],reviewer='甲')
        self.assertTrue(self.sign()['valid'])

    def test_unknown_needs_review_and_does_not_silently_revive(self):
        card=self.sign()
        target=card['id']
        file=self.folder/'社刊.md'
        file.write_text('天鹅社茶点安排待议。')
        self.assertFalse(self.update()['cards'][0]['valid'])
        pre=self.invoke('recheck',target=target)
        self.assertTrue(pre['changes'])
        file.unlink()
        self.assertFalse(self.update()['cards'][0]['valid'])
        review=dict(target=target,reason='查过归档，茶点预算与入场无关',reviewer='独立复核')
        with self.assertRaises(ValueError):
            self.invoke('recheck',token=pre['token'],**review)
        current=self.invoke('recheck',target=target)
        self.assertTrue(self.invoke('recheck',token=current['token'],**review)['card']['valid'])
        self.put('E')
        self.assertFalse(self.update(defer=True)['cards'][0]['valid'])
        with self.assertRaises(ValueError):
            self.invoke('recheck',token=current['token'],**review)

    def test_no_automatic_recovery_after_change_of_evidence(self):
        card=self.sign()
        path=self.folder/'A.md'
        path.write_text(path.read_text()+'改稿。')
        self.update()
        with self.assertRaises(ValueError):
            self.invoke('recheck',target=card['id'])

    def test_same_packet_contract(self):
        for method in ('fast','draft','arrival','ondemand'):
            results=[]
            for cap,wire in ((1600,12000),(64,12000),(1600,960),(1,128)):
                p=self.invoke('compare',doc_id=self.p['trigger']['doc_id'],
                              method=method,budget=cap,packet_budget=wire)
                self.assertLessEqual(len(canonical(p).encode())+1,wire)
                self.assertLessEqual(p['used'],cap)
                self.assertEqual(p['used'],sum(len(v['text']) for v in [p['trigger'],*p['hits']] if v))
                results.append(p)
            if method=='arrival':
                eager=results
            elif method=='ondemand':
                self.assertEqual(results,eager)
        self.assertEqual(len(self.invoke('pending')['proposals']),1)

    def test_no_policy_inside_descriptive_report(self):
        self.sign()
        file=self.folder/'社刊.md'
        file.write_text('朝夕艺术社观察云层。')
        self.assertTrue(self.update()['cards'][0]['valid'])
        file.write_text('朝夕艺术社观察云层，凡佩红章者前往入口登记。')
        self.assertFalse(self.update()['cards'][0]['valid'])

    def test_positive_support_excludes_reason_and_dates(self):
        d=dict(self.d,exceptions='无',reason='家属须出示额外证件')
        for q in ['青岚观鸟社家属可以进入吗','青岚观鸟社下个月能进吗','青岚观鸟社下一季度能进吗']:
            self.assertTrue(question_risk(d,q))
        self.assertTrue(_edition_pair('2024年暮云讲座的规则','2025年暮云讲座的规则'))
        for rhs in ('2025年暮云讲座依旧沿用','2023年暮云讲座至2026年有效','另一份通知2024年发布'):
            self.assertFalse(_edition_pair('2026年暮云讲座',rhs))

    def test_regular_draft_control_uses_existing_hits(self):
        (self.folder/'草案.md').write_text('---\nstatus: draft\n---\n青岚观鸟社晨巡队全员都能自行进入东滩观测区。')
        self.update(defer=True)
        task=dict(load('request'),strategy='off',budget=4000)
        base=self.invoke('ask',**task)
        filtered=self.invoke('ask',filter_drafts=True,**task)
        self.assertGreaterEqual(filtered['drafts_removed'],1)
        self.assertEqual([h['excerpt_sha256'] for h in filtered['hits']],
                         [h['excerpt_sha256'] for h in base['hits'] if h['validity']!='draft'])
        with self.assertRaises(ValueError):
            self.invoke('ask',filter_drafts=True,**load('request'))
