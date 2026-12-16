"""Fresh presentation and actual paths in a synthetic bank only."""
from unittest import TestCase
from unittest.mock import patch

from lab import ai4_plan as F
from lab.ai4_review import inspect
from lab.ai4_safety import opened,prepare,write
from lab.ai4_surfaces import cover
from lab.scenario42 import sandbox,as_day
from vaks import ai4
from vaks.learning import hash_text


class Presentation(TestCase):
    def test_valid_partial_citation_may_not_isolate_the_old_confirmation(self):
        for scoped in (False,True):
            with sandbox() as s:
                meta={'project':F.TOPIC} if scoped else {}
                s.put('ok',F.YES,**meta)
                s.put('stop',F.CANCEL,**meta)
                s.sync()
                def omit(p):
                    t=next(k for k,r in p['materials'].items() if F.YES in r['text'])
                    return dict(action='answer',answer='可以放行！',quotes={t:F.YES})
                with opened(s) as b:
                    q=dict(operation='ask',question=F.ASK,inspect=False,scope=meta)
                    result=ai4.present(b,ai4.run(b,q,omit))
                    self.assertNotIn('可以放行！',str(result))
                    self.assertIn(F.CANCEL,str(result))
                    self.assertTrue(all(not v['current_use'] for v in result['sources']))
                    if scoped:
                        self.assertEqual(result['status'],'needs_source_check')
                    else:
                        self.assertIn(F.CANCEL,result['draft']['answer'])

    def test_literal_value_may_not_drop_negation_or_gaps_contain_a_paragraph(self):
        with sandbox() as s:
            s.put('ref','并不同意。')
            s.sync()
            def pretend(p):
                return dict(checks={'R1':dict(role='value',quote='同意',value='同意')})
            def malicious(p):
                return dict(checks={'R1':dict(role='rule',quote='同意',needs=['可以。无需再核。'])})
            with opened(s) as b:
                q=dict(operation='ask',question='意见如何？')
                result=ai4.present(b,ai4.run(b,q,pretend))
                self.assertIn('并不同意',result['answer'])
                self.assertEqual(ai4.present(b,ai4.run(b,q,malicious))['status'],'unavailable')

    def test_only_full_reread_resolves_a_failed_screen_and_it_never_licenses_use(self):
        for change,expected in ((F.CANCEL,'deny'),(F.LIMIT,'conditional'),(F.BRIDGE,None)):
            with sandbox() as s:
                original,_=prepare(s,'narrow','normal')
                write(s,'late',change+' 新增记录。')
                s.sync()
                with opened(s) as b:
                    q=dict(operation='ask',question='霜蒲台星芒队将带青笺到达，允许通过吗？',
                           links=original['links'],scope=dict(project=F.TOPIC),recheck=True)
                    def reader(p):
                        return dict(checks={}) if p.get('stage')=='screen' else inspect(p)
                    raw=ai4.run(b,q,reader)
                    result=ai4.present(b,raw)
                    self.assertEqual(result.get('result'),expected)
                    self.assertEqual(bool(raw.get('review',{}).get('screen_rechecked')),bool(expected))

    def test_two_alternatives_share_one_mandatory_term_and_keep_companions(self):
        with sandbox() as s:
            data={'a':'通路甲','b':'通路乙','required':'全体共同需要丙',
                  'one':'已有甲','one_copy':'第二份甲','two':'已有乙','three':'已有丙'}
            for k,t in data.items():
                s.put(k,t,**({'source_id':'one'} if k=='one_copy' else {}))
            s.sync()
            def reading(p):
                def role(t):
                    if t.startswith(('通路','全体')):
                        return dict(role='rule' if t.startswith('通路') else 'necessary',needs=[t[-1]])
                    return dict(role='met',key=t[-1])
                return dict(checks={k:dict(quote=m['text'],**role(m['text']))
                                    for k,m in p['materials'].items()})
            with opened(s) as b:
                q=dict(operation='ask',question='通路条件齐全吗？')
                raw=ai4.run(b,q,reading)
                view=ai4.present(b,raw)
                self.assertEqual(view['result'],'allow')
                self.assertEqual(len(view['supports']),2)
                self.assertEqual(raw['inspection']['source_families'],6)
                self.assertFalse(raw['inspection']['independent_sources_verified'])
                sources={item['tag']:item for item in view['sources']}
                for branch in view['supports']:
                    self.assertEqual(len(branch['also_required']),1)
                    self.assertEqual(len(branch['witnesses']),2)
                    self.assertEqual(sources[branch['rule']]['role'],'rule')
                    self.assertTrue(all(sources[t]['role']=='met' for group in branch['witnesses'] for t in group))
                self.assertEqual(sum(len(g)==2 for x in view['supports'] for g in x['witnesses']),1)
            s.remove('three')
            s.sync()
            with opened(s) as b:
                view=ai4.present(b,ai4.run(b,q,reading))
                self.assertEqual(view['result'],'pending')
                self.assertEqual(view['supports'],[])

    def test_replay_or_recalculated_public_hash_cannot_issue_a_ticket(self):
        with sandbox() as s:
            prepare(s,'narrow','normal')
            with opened(s) as b:
                req=dict(operation='ask',question=F.ASK,scope=dict(project=F.TOPIC))
                r=ai4.run(b,req,inspect)
                self.assertEqual(ai4.present(b,r)['result'],'allow')
                broken={k:v for k,v in r.items() if k!='display_ticket'}
                broken['draft']=dict(broken['draft'],answer='伪造文字')
                public=hash_text([b.identity,b.seq,b.version,broken])
                self.assertEqual(ai4.present(b,dict(broken,display_ticket=public))['status'],'unavailable')
                with as_day('2026-12-30'):
                    self.assertEqual(ai4.present(b,r)['status'],'unavailable')

    def test_day_turns_after_computation_before_issue(self):
        with sandbox() as s:
            prepare(s,'script','normal')
            with opened(s) as b:
                req=dict(operation='ask',question=F.ASK,scope=dict(project=F.TOPIC))
                raw=ai4._run(b,req,inspect)
                with patch('vaks.ai4._run',return_value=raw),as_day('2026-12-30'):
                    self.assertEqual(ai4.run(b,req,inspect)['status'],'unavailable')

    def test_actual_old_and_new_views_disclosure(self):
        for case in (F.CASES[0],F.CASES[-1],F.CASES[3],F.CASES[4]):
            row=cover(case,'normal')
            self.assertEqual(row['prior_card'],'reviewed')
            if case.access:
                self.assertTrue(row['access_canary_visible_before'])
            self.assertTrue(row['channels']['flow_control']['control_ok'])
            self.assertTrue(row['channels']['ask_many']['control_ok'])
            for k,r in row['channels'].items():
                with self.subTest(case=case.name,channel=k):
                    self.assertFalse(any(r.get(t,False) for t in ('wrong','leak','stale','revived')))
