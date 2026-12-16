"""Supplemental public regression. Every bank is disposable."""
from __future__ import annotations

from unittest import TestCase
from unittest.mock import patch

from lab.ai4_pro_material import E1,E2,F,Z,MAIN,GROUPS,add,start,first
from lab.ai4_pro_faults import opening_gaps
from lab.ai4_pro_adapter import local
from lab.ai4_pro_demo import replay
from lab.ai4_safety import opened
from lab.scenario42 import sandbox,as_day
from vaks import ai4,continuity42 as trial,progress42
from vaks.ideas42 import Experiment


def run(s,reader=local):
    with opened(s,write=True) as b:
        return trial.organize(b,reader,experimental=True)


def see(s):
    with opened(s) as b:
        return ai4.present(b,ai4.run(b,dict(operation='suggestions',experimental=True),local))


def history(s,original):
    with opened(s) as b:
        return Experiment(b,enabled=True).history(original['chain'])


def seed(s):
    start(s)
    return run(s)['events'][0]


def expect(s,stage,fn):
    def send(packet):
        answer=local(packet)
        if packet.get('stage')==stage:
            return fn(packet,answer)
        return answer
    return run(s,send)


class Continuity(TestCase):
    def test_no_lost_first_discovery_on_read_lookup_or_transaction_failure(self):
        rows=opening_gaps()
        self.assertEqual(len(rows),6)
        for r in rows:
            with self.subTest(mode=r['mode'],later=r['later']):
                self.assertEqual(r['missed']['status'],'pending')
                self.assertFalse(r['missed']['events'])
                self.assertEqual((r['visible_at_failure'],r['awaiting']),(0,1))
                self.assertFalse(r['again']['events'])
                self.assertEqual(r['again']['cost']['calls'],0)
                if r['later']:
                    for v in (r['retry'],r['again']):
                        self.assertEqual(v['status'],'pending')
                        self.assertEqual(v['pending'],[dict(phase='initial_gap',batch=r['batch'])])
                    self.assertEqual((r['visible'],r['paused']),(0,1))
                else:
                    self.assertEqual(r['retry']['status'],'checked')
                    self.assertEqual(len(r['retry']['events']),1)
                    self.assertEqual((r['visible'],r['paused']),(1,0))

    def test_first_gap_survives_another_project_and_does_not_block_it(self):
        with sandbox() as s:
            initial=start(s)
            with patch.object(trial,'_heads',side_effect=OSError('failed')):
                self.assertEqual(run(s,self.fail)['status'],'pending')
            start(s,GROUPS[1])
            result=run(s)
            self.assertEqual(result['pending'],[dict(phase='initial_gap',batch=initial)])
            self.assertEqual(result['status'],'pending')
            self.assertEqual(len(result['events']),1)
            self.assertEqual(see(s)['paused'],1)
            self.assertIn(GROUPS[1],see(s)['items'][0]['proposal']['scope'])
            self.assertEqual(run(s,self.fail)['cost']['calls'],0)
            with opened(s) as b,b._access():
                marks=progress42.openings(b)
                self.assertEqual(marks[initial]['outcome'],'started')
                self.assertNotIn(MAIN,str(marks))
                self.assertNotIn('vol0',str(marks))

    def test_first_completion_cas_and_no_repeat_of_zero_proposals(self):
        with sandbox() as s:
            start(s)
            other=[]
            def race(p,r):
                other.append(run(s))
                return r
            loser=expect(s,'inspect',race)
            self.assertEqual(other[0]['status'],'checked')
            self.assertEqual(loser['status'],'pending')
            self.assertEqual(loser['events'],[])
            self.assertEqual(len(see(s)['items']),1)
            self.assertFalse(run(s,self.fail)['events'])
        with sandbox() as s:
            start(s)
            def inspiration(p):
                r=local(p)
                if r.get('uses'):
                    r['uses']['C']['role']='启发'
                return r
            first_try=run(s,inspiration)
            self.assertEqual(first_try['status'],'checked')
            self.assertEqual(first_try['events'],[])
            self.assertEqual(see(s)['paused'],0)
            self.assertEqual(run(s,self.fail)['cost']['calls'],0)

    def test_two_joint_updates_before_any_user_question(self):
        v=replay()
        rounds=v['rounds']
        self.assertEqual([len(r['events']) for r in rounds],[0,1,1,1])
        a,b,c=v['history']['items']
        self.assertEqual((b['parent'],c['parent']),(a['version'],b['version']))
        self.assertEqual([t['checked_batch'] for t in (a,b,c)],[2,3,4])
        self.assertEqual(rounds[2]['events'][0]['route'],'draft-impact')
        self.assertIn('原题',b['proposal']['scope'])
        self.assertIn('提示',c['proposal']['scope'])
        self.assertEqual(rounds[3]['requests'][0]['previous']['proposal'],b['proposal'])
        self.assertEqual({r['quote'] for r in b['origins'].values()},set(first()+[E1,E2]))
        self.assertEqual({r['quote'] for r in c['origins'].values()},set(first()+[E1,E2,F]))
        self.assertEqual(v['active']['items'][0]['version'],c['version'])
        self.assertEqual(v['fact']['result'],'pending')
        for r in rounds:
            for p in r['requests']:
                self.assertNotIn(v['active']['items'][0]['chain'],str(p))
                self.assertNotIn('.md',str(p))
                if p.get('stage')=='inspect':
                    self.assertNotIn('previous',p)
                    self.assertNotIn('D',p)
        self.assertFalse(any(x['fact_authority'] or x['usable_now'] for x in (a,b,c)))
        self.assertNotIn(c['proposal']['idea'],str(v['fact']))

    def test_individually_insufficient_both_orders_and_no_duplicate(self):
        for one,two in ((E1,E2),(E2,E1)):
            with self.subTest(first=one),sandbox() as s:
                original=seed(s)
                add(s,one)
                a=run(s)['events'][0]
                self.assertEqual((a['status'],a['written']),('kept',False))
                self.assertEqual(see(s)['items'][0]['version'],original['version'])
                add(s,two)
                nxt=run(s)['events'][0]
                self.assertEqual((nxt['status'],nxt['parent']),('revised',original['version']))
                add(s,Z)
                self.assertFalse(run(s)['events'][0]['written'])
                self.assertEqual(run(s)['cost']['calls'],0)
                self.assertEqual(len(history(s,original)['items']),2)

    def test_legacy_inspiration_cannot_enter_the_factual_track(self):
        with sandbox() as s:
            start(s)
            def creative(p):
                reply=local(p)
                if reply.get('uses'):
                    reply['uses']['C']['role']='启发'
                return reply
            self.assertEqual(run(s,creative)['events'],[])
            self.assertEqual(see(s)['items'],[])
            self.assertEqual(s.call('status')['cards'],[])

    def test_no_d_as_proof_and_exact_item_set(self):
        with sandbox() as s:
            original=seed(s)
            add(s,E1,E2)
            for problem in ('omit','fake','authority','old'):
                def invalid(p,r):
                    if problem=='omit':
                        tag=next(t for t,u in r['uses'].items() if u['quote']==E1)
                        r['uses'].pop(tag)
                        r['basis'].pop(tag)
                    elif problem=='fake':
                        next(iter(r['uses'].values()))['quote']='不在原件中'
                    elif problem=='authority':
                        r['fact_authority']=True
                    else:
                        r['uses']['D']=dict(quote=p['previous']['proposal']['idea'],role='依据')
                        r['basis']['D']='只因上次如此判断。'
                    return r
                result=expect(s,'revise',invalid)
                self.assertEqual(result['status'],'pending')
                self.assertEqual(result['pending'][0]['phase'],'revise')
                self.assertEqual(len(history(s,original)['items']),1)
                self.assertFalse(see(s)['items'])
            self.assertEqual(run(s)['status'],'checked')
            add(s,F)
            for problem in ('omit','duplicate','wrong','unknown','bad_quote'):
                def malformed(p,r):
                    rows=r['checks']
                    if problem=='omit':
                        rows.pop()
                    elif problem=='duplicate':
                        rows[-1]=rows[0]
                    elif problem=='bad_quote':
                        rows[0]['quote']='旧引文'
                    elif problem=='wrong':
                        rows[-1]['id']='ZZ9'
                    else:
                        rows[0].update(verdict='unknown',affected=[])
                    return r
                result=expect(s,'impact',malformed)
                self.assertEqual(result['status'],'pending')
                self.assertEqual(result['pending'][0]['phase'],'impact')
                self.assertEqual(len(history(s,original)['items']),2)
            self.assertEqual(run(s)['events'][0]['checked_batch'],4)
            self.assertEqual(len(history(s,original)['items']),3)

    def test_calendar_only_no_import_and_no_unnecessary_reread(self):
        with sandbox() as s:
            original=seed(s)
            add(s,E1,E2)
            run(s)
            s.put('garden',F,valid_from='2026-12-31')
            s.sync()
            self.assertEqual(run(s)['events'][0]['status'],'not_applicable')
            with as_day('2026-12-30'):
                self.assertEqual(len(see(s)['items']),1)
                self.assertEqual(run(s)['cost']['calls'],0)
            with as_day('2026-12-31'):
                self.assertEqual(see(s)['items'],[])
                step=run(s)
                self.assertEqual(step['events'][0]['status'],'revised')
                self.assertEqual(step['events'][0]['day'],'2026-12-31')
                self.assertEqual(len(history(s,original)['items']),3)
                self.assertEqual(run(s)['cost']['calls'],0)

    def test_unhandled_middle_batch_survives_reopen_later_arrival_and_retry(self):
        with sandbox() as s:
            original=seed(s)
            add(s,E1,E2)
            def failed(_):
                raise TimeoutError('interrupted')
            out=run(s,failed)
            self.assertEqual(out['pending'][0]['batch'],3)
            add(s,F)
            self.assertEqual(run(s,failed)['pending'][0]['batch'],3)
            self.assertFalse(see(s)['items'])
            messages=[]
            def log(p):
                messages.append(p)
                return local(p)
            repairs=run(s,log)['events']
            self.assertEqual([r['checked_batch'] for r in repairs],[3,4])
            self.assertEqual([r['replayed'] for r in repairs],[True,False])
            self.assertNotIn(F,str(messages[:3]))
            self.assertIn(F,str(messages[3:]))
            self.assertEqual(repairs[1]['parent'],repairs[0]['version'])
            self.assertEqual(len(history(s,original)['items']),3)
            self.assertEqual(run(s)['events'],[])

    def test_later_overwrite_is_not_a_replay_of_missing_input(self):
        with sandbox() as s:
            original=seed(s)
            add(s,E1,E2)
            s.put('folio','这是另一份底稿，无法还原上次文字。')
            s.sync()
            paused=run(s,self.fail)
            self.assertEqual(paused['status'],'pending')
            self.assertEqual(paused['cost']['calls'],0)
            self.assertTrue(history(s,original)['needs_review'])
            self.assertFalse(see(s)['items'])

    def test_actual_rollback_after_opinion_insert_and_before_progress(self):
        with sandbox() as s:
            original=seed(s)
            add(s,E1,E2)
            def crash(*args):
                b=args[0]
                self.assertEqual(b.db.execute('SELECT COUNT(*) FROM trial_views').fetchone()[0],2)
                raise OSError('simulated write failure')
            with patch.object(progress42,'append',side_effect=crash):
                out=run(s)
            self.assertEqual(out['status'],'pending')
            self.assertEqual(out['pending'][0]['phase'],'write')
            self.assertEqual(len(history(s,original)['items']),1)
            self.assertEqual(len(run(s)['events']),1)
            self.assertEqual(run(s)['events'],[])
            with opened(s) as b,b._access():
                records=progress42.markers(b,original['chain'])
                self.assertEqual([r['through'] for r in records],[2,3])
                self.assertNotIn(E1,str(records))
                self.assertEqual(b.seq,3)

    def test_lookup_failure_does_not_generate_another_idea(self):
        with sandbox() as s:
            original=seed(s)
            add(s,E1,E2)
            with patch.object(trial,'_heads',side_effect=OSError('read failure')):
                attempt=run(s,self.fail)
                self.assertEqual(see(s)['status'],'unavailable')
            self.assertEqual(attempt['status'],'pending')
            self.assertIsNone(attempt['candidates'])
            self.assertEqual(attempt['cost']['calls'],0)
            self.assertEqual(len(history(s,original)['items']),1)
            self.assertEqual(run(s)['events'][0]['parent'],original['version'])

    def test_manual_parent_cas_and_late_writer(self):
        with sandbox() as s:
            original=seed(s)
            add(s,E1,E2)
            manual=[]
            def edit_while_reading(p,r):
                with opened(s,write=True) as b:
                    ui=ai4.run(b,dict(operation='history',chain=original['chain'],experimental=True),local)
                    manual.append(trial.edit(b,original['chain'],original['version'],
                                             '人工保留文字，等查题干。','正在复查。',experimental=True))
                    self.assertEqual(ai4.present(b,ui)['status'],'unavailable')
                return r
            late=expect(s,'revise',edit_while_reading)
            self.assertEqual(late['status'],'pending')
            self.assertFalse(late['events'])
            self.assertEqual([x['decision'] for x in history(s,original)['items']],['proposed','manual'])
            self.assertEqual(see(s)['items'],[])
            self.assertEqual(run(s)['events'][0]['parent'],manual[0]['version'])

    def test_acl_change_during_read_and_export_never_restore_the_old_text(self):
        with sandbox() as s:
            original=seed(s)
            add(s,E1,E2)
            def revoke(p,r):
                s.remove('vol0b')
                s.sync()
                return r
            out=expect(s,'revise',revoke)
            self.assertEqual(out['status'],'pending')
            self.assertFalse(history(s,original)['items'])
            s.put('vol0b',first()[1],project=MAIN)
            s.sync()
            self.assertEqual(see(s)['items'],[])
            with opened(s) as b:
                exported=Experiment(b,enabled=True).export(original['chain'])
                self.assertNotIn('白藤',exported)
                self.assertNotIn('原题',exported)

    def test_racing_duplicate_only_one_effective_append(self):
        with sandbox() as s:
            original=seed(s)
            add(s,E1,E2)
            winners=[]
            def race(p,r):
                winners.append(run(s))
                return r
            lost=expect(s,'revise',race)
            self.assertEqual(winners[0]['status'],'checked')
            self.assertEqual(lost['status'],'pending')
            self.assertFalse(lost['events'])
            self.assertEqual(len(history(s,original)['items']),2)
            self.assertFalse(run(s)['events'])

    def test_no_current_suggestion_is_allowed(self):
        with sandbox() as s:
            original=seed(s)
            add(s,E1,E2)
            def none(p,r):
                return dict(action='abandon',reason='不再保留对这一方法的推测。')
            res=expect(s,'revise',none)
            self.assertEqual(res['events'][0]['status'],'abandoned')
            self.assertEqual(see(s)['items'],[])
            last=history(s,original)['items'][-1]
            self.assertIsNone(last['proposal'])
            self.assertFalse(last['origins'])
            self.assertEqual(last['result'],'pending')
            self.assertFalse(run(s)['events'])

    def test_read_cap_stays_closed_for_ninth_material_and_too_long_source(self):
        for many in (True,False):
            with self.subTest(many=many),sandbox() as s:
                original=seed(s)
                for i in range(6 if many else 1):
                    s.put('new'+str(i),Z+'第'+str(i)+'页。'+('' if many else '雪'*641))
                s.sync()
                out=run(s)
                self.assertEqual(out['pending'][0]['phase'],'retrieve')
                self.assertEqual(out['cost']['calls'],0)
                self.assertFalse(see(s)['items'])
                self.assertTrue(history(s,original)['needs_review'])
