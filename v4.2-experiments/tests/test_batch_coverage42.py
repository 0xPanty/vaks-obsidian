"""Counterexamples for missed siblings, collisions, edits and incomplete reconciliation."""
from copy import deepcopy
import json
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase

from lab.scenario42 import Sandbox, sandbox
from tests.test_batch_sources42 import A, B, RULE, setup, start
from tests.test_batch_session42 import SKIP, UPDATE
from tests.test_initiative42 import combine
from tests.test_reader42 import turn
from vaks.initiative42 import follow_sync, Inquiry, PROFILE
from vaks.learning import hash_text
from vaks.notebook import Book
from vaks.workspace import Workspace


def fill(s):
    setup(s)
    s.put('a',A)
    for i,n in enumerate(('风筝','饭堂','话剧','蜜蜂','红纸','相册','课桌')):
        s.put(f'b{i}',f'{n}的记录留给下一组。')
    s.put('z',B)


def decide(p):
    rows=p['materials']
    if p['stage']=='screen':
        return dict(checks={tag:dict(role='include' if x['text']==B else 'apart',quote=x['text'],
                                     reason='逐件核对是否为陶艺馆的通知。') for tag,x in p['extra'].items()})
    if p['stage']=='source':
        if rows['C']['text']!=A:
            return SKIP
        return combine(next(k for k,x in rows.items() if x['text']==RULE))
    return dict(combine(*[k for k in rows if k!='C']),apart={})


def execute(s,fn=decide,**opts):
    return follow_sync(s.notes,s.run,s.domain,s.domain,fn,method='fixed',**opts)


def checksum(d):
    d['checksum']=hash_text({k:v for k,v in d.items() if k!='checksum'})
    return d


class BatchCoverage(TestCase):
    def test_foreground_cli_uses_receipt_without_syncing_or_auto_approving(self):
        with TemporaryDirectory() as directory:
            s=Sandbox(directory)
            setup(s)
            s.put('a',A)
            s.put('b',B)
            e=s.sync()
            cmd=[sys.executable,'-B','-m','vaks.batch42','--run',str(s.run),
                 '--domain',s.domain,'--revision',str(e['revision'])]
            def run():
                return subprocess.run(cmd,input=(json.dumps(SKIP)+'\n')*2,capture_output=True,text=True)
            out=run()
            self.assertEqual(out.returncode,0,out.stderr)
            steps=[json.loads(line) for line in out.stdout.splitlines()]
            self.assertEqual([r['request']['stage'] for r in steps[:-1]],['source','source'])
            self.assertEqual(steps[-1]['result']['status'],'complete')
            self.assertEqual(s.call('status')['revision'],e['revision'])
            s.put('z',UPDATE)
            s.sync()
            invalid=run()
            self.assertNotEqual(invalid.returncode,0)
            self.assertNotIn(A,invalid.stdout)
            self.assertNotIn('request',invalid.stdout)

    def test_ninth_paper_is_not_dropped_and_skips_are_rechecked(self):
        with sandbox() as s:
            fill(s)
            out=execute(s)
            self.assertEqual((out['status'],len(out['reviews']),out['deferred']),('complete',9,[]))
            self.assertEqual(out['screening']['pages'],2)
            d=out['groups'][0]
            self.assertEqual(d['coverage']['joint'],['a','z'])
            self.assertEqual(len(d['coverage']['screened']),7)
            self.assertEqual(d['coverage']['unaccounted'],0)
            self.assertIn(B,[r['text'] for r in d['evidence'].values()])
            self.assertEqual(len(d['screen_quotes']),7)
            self.assertNotIn('初稿',str(d))
            s.put('update',UPDATE)
            s.sync()
            packet=s.call('draft-impact',draft=d)['packet']
            self.assertEqual(len(packet['considered']),7)
            self.assertIn('P 或 N',packet['instructions'])
            for mode in ('strip','quote','coverage'):
                bad=deepcopy(d)
                tag=next(iter(bad['screen_quotes']))
                if mode=='strip':
                    for name in ('apart','screen_quotes','considered'):
                        bad[name].pop(tag)
                elif mode=='quote':
                    bad['screen_quotes'][tag]='不存在的原文'
                else:
                    bad['coverage']['screened']=[]
                self.assertIsNone(s.call('draft-impact',draft=checksum(bad))['packet'])

    def test_missing_or_unreadable_screen_page_cannot_produce_a_pending_idea(self):
        for mode in ('budget','missing','unknown','quote','extra','include','offline'):
            with self.subTest(mode=mode),sandbox() as s:
                fill(s)
                def bad(p):
                    if p['stage']=='joint':
                        self.fail('不应合看')
                    answer=decide(p)
                    if p['stage']=='screen':
                        items=answer['checks']
                        first=next(iter(items))
                        if mode=='missing':
                            del items[first]
                        if mode=='unknown':
                            items[first]['role']='unknown'
                        if mode=='quote':
                            items[first]['quote']='无据排除'
                        if mode=='extra':
                            items['fake']=dict(items[first])
                        if mode=='include':
                            for item in items.values():
                                item['role']='include'
                        if mode=='offline':
                            raise TimeoutError('不可透露的本机错误。')
                    return answer
                out=execute(s,bad,screen_pages=1 if mode=='budget' else 8)
                self.assertEqual(out['status'],'incomplete')
                self.assertEqual(out['groups'][0]['status'],'paused')
                self.assertNotIn('不可透露',str(out))
                self.assertNotIn('idea',out['groups'][0])

    def test_change_during_screen_clears_earlier_reads(self):
        with sandbox() as s:
            fill(s)
            def change(p):
                if p['stage']=='screen':
                    s.remove('a')
                return decide(p)
            out=execute(s,change)
            self.assertEqual(out['status'],'stale_batch')
            self.assertEqual(out['groups'],[])
            self.assertNotIn(A,str(out))

    def test_an_old_disputed_premise_must_not_be_silently_discarded(self):
        with sandbox() as s:
            setup(s)
            s.put('a',A)
            s.put('z',B)
            seen=[]
            def evade(p):
                rows=p['materials']
                if p['stage']=='source':
                    if rows['C']['text']!=A:
                        return SKIP
                    old=next(k for k,x in rows.items() if x['text']==RULE)
                    return dict(action='conflict',basis={'C':'预约',old:'有效条件'},reason='需要核实例外。')
                seen.extend(p['disputed'])
                peer=next(k for k in rows if k.startswith('P'))
                return dict(combine(peer),apart={k:'忽略原文。' for k in rows if k.startswith('N')})
            out=execute(s,evade)
            self.assertIn('C',seen)
            self.assertTrue(any(k.startswith('N') for k in seen))
            self.assertEqual(out['groups'][0]['status'],'paused')
            self.assertNotIn('idea',out['groups'][0])

    def test_disjoint_first_passes_can_meet_only_in_joint_review(self):
        with sandbox() as s:
            setup(s)
            s.put('a',A)
            s.put('z',B)
            calls=[]
            def combine_late(p):
                rows=p['materials']
                if p['stage']=='source':
                    old=[k for k in rows if k.startswith('N')]
                    return combine(old[0 if rows['C']['text']==A else -1])
                calls.append(p)
                return dict(combine(*[k for k in rows if k!='C']),apart={})
            out=execute(s,combine_late)
            self.assertEqual(len(calls),3)
            self.assertEqual(len(out['groups']),1)
            self.assertEqual(out['groups'][0]['status'],'pending_review')
            self.assertEqual(out['reviews']['a']['group'],out['reviews']['z']['group'])
            self.assertNotIn('可变前提',str(calls))

    def test_equal_bodies_with_distinct_titles_are_not_silent_copies(self):
        with sandbox() as s:
            setup(s)
            s.put('a',A,title='第一分馆')
            s.put('z',A,title='第二分馆')
            out=execute(s)
            self.assertEqual(out['status'],'incomplete')
            self.assertEqual(out['groups'][0]['status'],'paused')

    def test_display_identical_turns_are_bound_to_their_own_origin(self):
        with sandbox() as s:
            setup(s)
            s.put('a',A)
            s.put('b',A)
            e=s.sync()
            _,a=start(s,e)
            args,b=start(s,e,'b')
            self.assertEqual(a['request'],b['request'])
            self.assertNotEqual(a['packet_sha256'],b['packet_sha256'])
            with self.assertRaises(ValueError):
                s.call('inquire',**args,turns=[turn(a,SKIP)])
            with Workspace.open(s.run,semantic='off') as ws:
                ctl=Inquiry(Book(ws,s.domain),'a',batch=False,**PROFILE)
                self.assertEqual(ctl.step(combine('N1'))['status'],'control_only')
            with self.assertRaises(ValueError):
                execute(s,batch=False)

    def test_both_ends_of_short_material_and_explicit_pause_on_long_fragments(self):
        with sandbox() as s:
            setup(s)
            body=A+'\n\n但是本周六仅限工作人员入场。'
            s.put('a',body)
            s.put('z',B)
            _,view=start(s,s.sync())
            self.assertEqual(view['request']['materials']['C']['text'],body)
        with sandbox() as s:
            setup(s)
            s.put('a',A)
            s.put('z','周六其他安排尚未公布。\n\n'+'本馆活动通知。'*120+'\n\n'+B)
            out=execute(s)
            self.assertEqual(out['status'],'incomplete')
            self.assertFalse(any('idea' in g for g in out['groups']))
