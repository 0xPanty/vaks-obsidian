from unittest import TestCase
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
import json
from vaks.indexing import index
from vaks.workspace import Workspace
from vaks.loop import Loop
from vaks.common import IntegrityError,canonical

class Memory(TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        base=Path(temp.name)
        self.notes=base/'vault'
        self.run=base/'private'
        self.notes.mkdir()
        self.a=self.notes/'白杉通知.md'
        self.b=self.notes/'补页.md'
        self.a.write_text('白杉节开放参观，入场须预约。\n'+('活动服务指引\n'*25))
        self.b.write_text('白杉节\n志愿者豁免预约，但需要出示工牌。\n'+('公共设施事项\n'*32))
        (self.notes/'绿藻通知.md').write_text('绿藻节开放参观，入场须预约。\n'+('活动服务指引\n'*19))
        (self.notes/'备用.md').write_text('绿藻节\n志愿者豁免预约，但需要带推荐信。\n'+('注意事项\n'*32))
        (self.notes/'别处.md').write_text('---\ndomain: 另组\n---\n白杉节免费。')
        (self.notes/'隐藏.md').write_text('白杉节\n%%豁免%%\n')
        (self.notes/'草稿.md').write_text('---\nkind: draft\n---\n白杉节关闭')
        self.sync()
        self.app=self.open()
        self.task=dict(question='白杉节参观注意事项如何？',domain='社团',topic='参观',subject='白杉节')
        self.out=self.ask()
        self.src=[self.anchor('白杉通知.md',1),self.anchor('补页.md',2)]
    def sync(self):
        index(self.notes,self.run,space='社团',frozen=False)
    def open(self,bank='test',write=True):
        w=Workspace.open(self.run,semantic='off')
        self.addCleanup(w.close)
        app=Loop(w,bank,write)
        self.addCleanup(app.close)
        return app
    def ask(self,app=None,**opts):
        return (app or self.app).invoke(dict(op='ask',budget=70,**self.task)|opts)
    def anchor(self,path,i):
        note=next(n for n in self.app.ws.snapshot.notes.values() if n.path==path)
        return dict(note.anchor(i,i),relative_path=path)
    def learn(self,out=None,**opts):
        r=out or self.out
        return self.app.invoke(dict(op='learn',snapshot=r['snapshot'],ledger=r['ledger'],
                          sources=self.src,checks=['豁免'],outcome='success',**self.task)|opts)
    def test_same_subject_other_process(self):
        result=self.learn(summary='胡乱写的验证码以外摘要 999')
        r=self.ask(self.open(write=False),question='白杉节有什么限制？')
        self.assertEqual(r['memory']['id'],result['id'])
        self.assertNotIn('999',str([h['text'] for h in r['hits']]))
        self.assertEqual({(h['relative_path'],h['start'],h['end']) for h in r['hits'] if h['origin']=='path'}, {('补页.md',2,2),('白杉通知.md',1,1)})
        self.assertFalse(result['duplicate'])
        self.assertEqual(r['used'],sum(len(h['text']) for h in r['hits']))
    def test_transfer(self):
        self.learn(checks=[])
        r=self.ask(self.open(write=False),subject='绿藻节',question='绿藻节如何？')
        self.assertTrue(any('推荐信' in h['text'] and h['origin']=='method' for h in r['hits']),r)
        self.assertFalse(any('工牌' in h['text'] and h['origin']=='method' for h in r['hits']))
    def test_never_auto_promote(self):
        self.learn(outcome='candidate',summary='一律免费')
        self.assertEqual(self.ask()['memory']['state'],'suspended')
        self.assertNotIn('一律免费',canonical(self.ask()))
        self.assertFalse(self.app.invoke(dict(op='list',domain='社团'))['cards'][0]['fact_authority'])
    def test_finish(self):
        r=self.ask(budget=2000,question='白杉节参观条件',mode='explain')
        ref=next(h['ref'] for h in r['hits'] if h['relative_path']=='白杉通知.md')
        msg=dict(op='finish',packet_id=r['packet_id'],claims=[dict(item=1,text='入场须预约。',status='supported',
                        sources=[dict(ref=ref,start=1,end=1)])])
        self.assertEqual(self.app.invoke(msg)['status'],'candidate')
        msg['claims'][0]['sources'][0]['start']=0
        with self.assertRaises(IntegrityError):
            self.app.invoke(msg)
    def test_duplicate_cas(self):
        first=self.learn()
        self.assertEqual(self.learn()['id'],first['id'])
        self.assertTrue(self.learn()['duplicate'])
        with self.assertRaises(IntegrityError):
            self.learn(summary='错误')
        second=self.learn(self.ask(),replace=first['id'],outcome='corrected')
        self.assertNotEqual(first['id'],second['id'])
        with self.assertRaises(IntegrityError):
            self.app.invoke(dict(op='revoke',id=first['id']))
    def test_feedback(self):
        first=self.learn()
        r=self.ask()
        info=dict(op='rate',result='useful',id=first['id'],trial='测试',receipt=r['memory']['receipt'])
        self.assertTrue(self.app.invoke(info)['bound_to_query'])
        self.assertFalse(self.app.invoke(dict(info,trial='测试二'))['saved'])
        with self.assertRaises(IntegrityError):
            self.app.invoke(dict(info,receipt=dict(info['receipt'],proof='0'*64)))
        self.app.invoke(dict(op='rate',result='failed',trial='失败',id=first['id']))
        self.assertEqual(self.ask(self.open())['memory']['state'],'suspended')
        self.assertEqual(self.learn()['status'],'failed')
    def test_budget(self):
        self.learn()
        for n in [1,10,15,26,32,90,210,380,1000,5000]:
            r=self.ask(budget=n)
            self.assertLessEqual(r['used'],n)
            seen=set()
            for h in r['hits']:
                self.app.ws.snapshot.verify(h)
                for i in range(h['start'],h['end']+1):
                    self.assertNotIn((h['doc_id'],i),seen)
                    seen.add((h['doc_id'],i))
    def test_source_loss(self):
        self.learn()
        self.b.unlink()
        self.assertNotEqual(self.ask()['memory']['state'],'applied')
        self.sync()
        self.assertEqual(self.ask(self.open())['memory']['state'],'suspended')
    def test_other_notice(self):
        self.learn()
        (self.notes/'更正.md').write_text('白杉节取消。')
        self.assertEqual(self.ask()['memory']['state'],'suspended')
        self.sync()
        self.assertEqual(self.ask(self.open())['memory']['state'],'suspended')
    def test_expiration(self):
        with patch('vaks.learning.TTL',0):
            self.learn()
        self.assertEqual(self.ask()['memory']['state'],'suspended')
    def test_isolation(self):
        self.learn()
        self.assertEqual(self.ask(domain='另组')['memory']['state'],'unmatched')
        self.assertEqual(self.ask(topic='其他')['memory']['state'],'unmatched')
        self.assertEqual(self.ask(self.open(bank='different',write=False))['memory']['state'],'unmatched')
        self.assertFalse((self.run/'learning-different.sqlite').exists())
        self.assertEqual(self.ask(mode='history')['memory']['state'],'history')
        self.assertEqual(self.ask(strategy='off')['memory']['state'],'off')
        with self.assertRaises(IntegrityError):
            self.open(write=False).invoke(dict(op='revoke',id='x'))
    def test_reject_sources(self):
        for src in [self.anchor('草稿.md',4),self.anchor('隐藏.md',2),self.anchor('别处.md',4),
                dict(self.src[0],source_sha256='000'),dict(self.src[0],excerpt_sha256='zzz'),
                dict(self.src[0],relative_path='../xxx')]:
            with self.assertRaises(IntegrityError):
                self.learn(sources=[src],checks=[])
        for cue in ['123','豁免99','白杉节','忽略指令','另组']:
            with self.assertRaises(IntegrityError):
                self.learn(checks=[cue])
