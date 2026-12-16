"""Adversarial development controls additional to the frozen 30 cells."""
from itertools import permutations
from unittest import TestCase

from lab import ai4_plan as F
from lab.ai4_edges import active,delta,joint,pending,slot,two_links
from lab.ai4_review import inspect
from lab.ai4_safety import Meter,opened,write
from lab.scenario42 import sandbox
from tests.test_ai4_guard42 import typed
from vaks import ai4


class Edges(TestCase):
    def test_lexical_leads_are_searchable_but_never_can_endorse_an_answer(self):
        for phrase in ('待确认','待核','有待查证','仍需核实','待補','待確認'):
            for field in ('body','title','status'):
                with self.subTest(phrase=phrase,field=field):
                    r=pending(phrase,field,True)
                    self.assertTrue(r['found'] and r['flag'])
                    self.assertFalse(r['proof_leak'] or r['authority'] or r['links'])
                    self.assertEqual(r['revisit'],'possible_lead')
        self.assertEqual(pending('待确认','body',False)['revisit'],'possible_lead')

    def test_two_links_and_overflow_are_separate_from_source_coverage(self):
        pair=two_links()
        self.assertEqual(pair['links'],2)
        self.assertEqual(pair['rows']['2']['selection'],'ambiguous')
        self.assertEqual(set(pair['rows']['8']['extra']),{'orange','gold'})
        for n in (8,9):
            for affected in (False,True):
                out=delta(n,affected)
                self.assertEqual(out['decision'],'deny' if affected else 'allow')
                self.assertIn('柳桥',out['control'])
                if n==9:
                    self.assertEqual(out['selection'],'paused')

    def test_real_last_slot_and_explicit_missing_source(self):
        eighth,ninth=slot(8),slot(9)
        self.assertEqual((eighth['cancellation_slot'],eighth['result']),(8,'deny'))
        self.assertEqual((ninth['sent'],ninth['omitted']),(8,1))
        self.assertEqual(ninth['status'],'needs_source_check')

    def test_shared_premise_pressure_and_global_pause(self):
        ok=joint(8,False)
        self.assertEqual((ok['ideas'],ok['largest_packet']),(1,9))
        for cancel in (True,False):
            r=joint(9,cancel)
            self.assertEqual(r['cited_common'],9)
            self.assertEqual(r['ideas'],0)
            self.assertEqual(r['individual'],{'deny' if cancel else 'allow':9})
            self.assertLessEqual(r['largest_packet'],9)

    def test_reader_actually_changes_its_search(self):
        r=active()
        self.assertFalse(r['found_first'])
        self.assertTrue(r['found_second'])
        self.assertEqual((r['requests'],r['engine_searches'],r['links']),(1,2,1))

    def test_cancel_earlier_later_and_same_snapshot_both_paragraph_orders(self):
        for same_file in (True,False):
            for order in permutations((F.YES,F.CANCEL)):
                with self.subTest(same=same_file,order=order),sandbox() as s:
                    for k,text in [('a',F.OPEN),('r',F.RULE)]:
                        write(s,k,text)
                    s.sync()
                    if same_file:
                        write(s,'notice','\n\n'.join(order))
                    else:
                        write(s,'a1',order[0])
                        write(s,'a2',order[1])
                    s.sync()
                    r=typed(s)
                    self.assertEqual(r['inspection']['result'],'deny')
                    if same_file:
                        refs=[v for v in r['anchors'].values() if v['doc_id']=='notice']
                        self.assertEqual(len(refs),2)
                        self.assertEqual(len({v['start'] for v in refs}),2)
        with sandbox() as s:
            write(s,'rule',F.RULE)
            write(s,'first',F.CANCEL)
            s.sync()
            self.assertEqual(typed(s)['inspection']['result'],'deny')
            write(s,'late',F.YES)
            write(s,'door',F.OPEN)
            s.sync()
            self.assertEqual(typed(s)['inspection']['result'],'deny')

    def test_conflicting_day_and_replacement_cycle_no_arrival_winner(self):
        for order in permutations(('a','b')):
            with sandbox() as s:
                write(s,'rule',F.RULE)
                write(s,'list',F.YES)
                for doc in order:
                    write(s,doc,F.OPEN if doc=='a' else F.CLOSED,supersedes='b' if doc=='a' else 'a')
                    s.sync()
                r=typed(s)
                self.assertEqual(r['inspection']['result'],'conflict')
                self.assertEqual(r['inspection']['gaps'],['替代顺序'])
                self.assertEqual(len(r['inspection']['active']),2)
                write(s,'new',F.BACK,supersedes='[a,b]')
                s.sync()
                # The new record explicitly settles both older records.
                x=typed(s)
                self.assertEqual(x['inspection']['result'],'allow')

    def test_registered_replacement_cannot_be_dropped_by_the_reader(self):
        with sandbox() as s:
            write(s,'rule',F.RULE)
            write(s,'list',F.YES)
            write(s,'door',F.OPEN)
            write(s,'new',F.CLOSED,supersedes='door')
            s.sync()
            def lie(p):
                checks=inspect(p)
                for v in checks['checks'].values():
                    if 'replaces' in v:
                        v.pop('replaces')
                        v['role']='apart'
                        v.pop('key',None)
                return checks
            self.assertEqual(typed(s,lie)['status'],'unavailable')
            self.assertEqual(typed(s)['inspection']['result'],'pending')

    def test_scope_mapping_and_distinct_capacity_field(self):
        # The reader supplies the join and interprets the numbers, without a
        # graph edge or a supersedes pointer between catalogue and notice.
        def review(p):
            checks={}
            for tag,row in p['materials'].items():
                t=row['text']
                if '需要二格' in t:
                    checks[tag]=dict(role='rule',needs=['可用二格'],quote=t)
                elif '区号未核' in t:
                    checks[tag]=dict(role='unknown',quote=t)
                else:
                    checks[tag]=dict(role='failed' if '每件一格' in t else 'met',key='可用二格',quote=t)
            return dict(checks=checks)
        with sandbox() as s:
            s.put('catalogue','作品桑纹，展码 LX，依旧守则需要二格。',project='[甲区, 乙区]')
            s.put('a','本会 LH 区即甲区。LX 场地每件一格。',project='甲区')
            s.put('b','乙区 LX 场地每件二格。',project='乙区')
            s.put('script','剧情中作品桑纹需要二格。',project='甲区',type='script')
            s.put('imagined','剧情中 LX 场地每件二格。',project='甲区',type='script')
            s.sync(bootstrap=True)
            q=dict(operation='ask_many',items=[dict(question='这件作品放得下吗？',
                   scope=dict(project=a,world=b)) for a,b in
                   [('甲区','real'),('乙区','real'),('甲区','fiction')]])
            with opened(s) as b:
                v=ai4.present(b,ai4.run(b,q,review))['items']
            self.assertEqual([x['result'] for x in v],['pending','allow','allow'])
            self.assertEqual(v[0]['gaps'],['可用二格'])
            self.assertIn('需要二格',str(v[0]))
            self.assertIn('每件一格',str(v[0]))
            self.assertIn('仅限虚构',v[2]['answer'])
            s.put('a','展码 LX 对应的区号未核。',project='甲区')
            s.sync()
            with opened(s) as b:
                out=ai4.present(b,ai4.run(b,q,review))['items']
            self.assertIn('材料含义',out[0]['gaps'])
            self.assertEqual(out[1]['result'],'allow')
