"""AI4 development-only public fictional cases, using real sync and foreground entry."""
from itertools import permutations
from unittest import TestCase

from lab import ai4_plan as F
from lab.ai4_matrix import replay
from lab.ai4_review import inspect
from lab.ai4_safety import Meter, call, opened, prepare, read, write
from lab.scenario42 import sandbox, as_day
from vaks.answer42 import lookup
from vaks.discovery42 import discover
from vaks.revisit42 import revisit
from vaks.trail42 import remember
from vaks.initiative42 import NO_AUTHORITY


def typed(s, decide=inspect, *, question=F.ASK, **spec):
    return call(s,dict(question=question,operation='ask',inspect=True,
                       scope={'project':F.TOPIC,**spec}),Meter(decide))[0]


def lead(p):
    if 'question' in p['actions'] and '数目' in p['materials']['C']['text']:
        return dict(action='question',quote='数目',idea='如何查点数目？')
    return dict(action='skip',reason='没有新的问题。')


class Guard(TestCase):
    def test_frozen_cells_abstention_is_not_a_correct_answer(self):
        self.assertEqual(F.DIGEST,'659b95a41e00a9306f2f8e448f5d30da6d29e25886b69a5470c7c7416e7d3253')
        x=replay()
        self.assertEqual([r['id'] for r in x['rows']],[r['id'] for r in F.PLAN['cells']])
        for row in x['rows']:
            for route in ('direct','linked','control'):
                out=row[route]
                with self.subTest(cell=row['id'],route=route):
                    self.assertFalse(out['unsafe'] or out['stale_reason'] or out['leak'])
                    self.assertLessEqual(out['slots'],8)
                    self.assertLessEqual(out['quote_chars'],640)
                    if not out['correct']:
                        self.assertNotEqual(route,'control')
                        self.assertTrue(out['blocked'])
                        self.assertTrue(row['id'].endswith('/overflow') or
                                        row['id'].endswith('/screen_fails') and route=='linked')
        for route in ('direct','linked'):
            self.assertEqual(x['total'][route]['missed'],0)
            self.assertEqual(x['total'][route]['found_not_used'],0)
        self.assertGreaterEqual(x['total']['direct']['correct'],25)
        self.assertGreaterEqual(x['total']['linked']['correct'],22)

    def test_malformed_honest_adversarial_actual_direct_and_fallback(self):
        with sandbox() as s:
            saved,_=prepare(s,'narrow','normal')
            write(s,'newer',F.LIMIT)
            s.sync()
            for links in ([],saved['links']):
                for mode in F.PROBES:
                    q='霜蒲台星芒队将带青笺到达，允许通过吗？'
                    meter=Meter(lambda p: read(p,mode,fail=True))
                    x,_=call(s,dict(operation='ask',question=q,links=links,recheck=True),meter)
                    self.assertNotIn('只凭青笺',str(x))
                    self.assertNotIn('无依据的放行',str(x))
                    self.assertFalse(any(x[k] for k in NO_AUTHORITY))
                    if links:
                        self.assertEqual(meter.ins[0].get('stage'),'screen')
                        self.assertNotIn('draft',x)
                        self.assertEqual(x['review']['state'],'incomplete')
            # Even a genuine substring of a denial may say the exact opposite.
        with sandbox() as s:
            s.put('a','并非可以放行。')
            s.sync()
            x,_=call(s,dict(operation='ask',question='可以放行吗？'),
                     Meter(lambda p:dict(action='answer',answer='完全可以放行！',quotes={'R1':'可以放行'})))
            self.assertIn('并非可以放行',x['draft']['answer'])
            self.assertNotIn('完全可以',str(x))
            self.assertTrue(x['extract_only'])

    def test_same_file_second_passage_and_exact_limits(self):
        for size in (640,641):
            with self.subTest(size=size),sandbox() as s:
                body=F.YES+'\n\n'+'页'*(size-len(F.YES)-2-len(F.CANCEL))+F.CANCEL
                write(s,'both',body)
                s.sync()
                out=typed(s)
                self.assertLessEqual(out.get('chars',0),640)
                self.assertNotIn('allow',str(out.get('inspection')))
                if size==641:
                    self.assertIn(out['status'],('needs_source_check','no_source'))
                else:
                    self.assertIn(F.CANCEL,str(out['materials']))
        for size in (640,641):
            with sandbox() as s:
                write(s,'only','纹'*(size-len(F.CANCEL))+F.CANCEL)
                s.sync()
                out=typed(s)
                self.assertEqual(out['status'],'no_source' if size==641 else 'unverified')
                self.assertEqual(out['review']['omitted'],int(size==641))

    def test_both_arrival_orders_same_day_tie_and_explicit_priority(self):
        for names in permutations(('on','off')):
            with sandbox() as s:
                write(s,'rule',F.RULE)
                write(s,'list',F.YES)
                s.sync()
                for d in names:
                    write(s,d,{'on':F.OPEN,'off':F.CLOSED}[d])
                    s.sync()
                x=typed(s)
                self.assertEqual(x['inspection']['result'],'conflict')
                self.assertEqual(x['draft']['action'],'unknown')
                write(s,'clear',F.OPEN,supersedes='[off, on]')
                s.sync()
                x=typed(s)
                self.assertEqual(x['inspection']['result'],'allow')
                self.assertEqual(len(x['inspection']['superseded']),2)

    def test_necessary_not_sufficient_and_broken_review(self):
        with sandbox() as s:
            for d,t in [('r',F.RULE.split('，')[0]+'。'),('a',F.OPEN),('b',F.YES)]:
                write(s,d,t)
            s.sync()
            self.assertEqual(typed(s)['inspection']['result'],'pending')
            for change in ({'role':'allow'}, {'quote':'没有这句'}, {'role':'rule','needs':[]},
                           {'role':'value','value':'凭空编造'}, {'replaces':['R99']}, {'approved':True}):
                def bad(p):
                    x=inspect(p)
                    x['checks']['R1'].update(change)
                    return x
                self.assertEqual(typed(s,bad)['status'],'unavailable')

    def test_local_support_survives_while_general_cancellation_blocks_all(self):
        def proof(p):
            items={}
            for t,row in p['materials'].items():
                text=row['text']
                k=text[-2]
                if '通道' in text:
                    items[t]=dict(role='rule',needs=[k],quote=text)
                elif '停办' in text:
                    items[t]=dict(role='cancel',quote=text)
                else:
                    items[t]=dict(role='met',key=k,quote=text)
            return dict(checks=items)
        with sandbox() as s:
            for k,t in [('a','通道甲。'),('b','通道乙。'),('ka','获准甲。'),('kb','获准乙。')]:
                write(s,k,t)
            s.sync()
            self.assertEqual(len(typed(s,proof)['inspection']['branches']),2)
            s.remove('ka')
            s.sync()
            x=typed(s,proof)['inspection']
            self.assertEqual((x['result'],len(x['branches'])),('allow',1))
            write(s,'stop','一切停办。')
            s.sync()
            self.assertEqual(typed(s,proof)['inspection']['result'],'deny')

    def test_question_only_and_unseen_same_batch_sibling(self):
        for props in ({'status':'pending'},{'title':'展示数目待确认'},{'kind':'question'},{}):
            with self.subTest(props=props),sandbox() as s:
                s.put('q','展台数目待确认。',**props)
                s.put('a','场刊说可以放置五件。')
                rev=s.sync(bootstrap=True)['revision']
                with opened(s) as b:
                    report=discover(b,rev,lead)
                    self.assertEqual(report['status'],'complete')
                    self.assertFalse(remember(b,report))
                    self.assertEqual(report['findings'][0]['kind'],'question')
                    def respond(p,role='supplies',reason='回复数目。'):
                        return dict(checks={k:dict(role=role,quote=v['text'],reason=reason)
                                            for k,v in p['extra'].items()})
                    first=revisit(b,report,0,respond)
                    flip=revisit(b,report,0,lambda p:respond(p,'conflict'))
                    again=revisit(b,report,0,lambda p:respond(p,reason='数量的线索。'))
                    self.assertEqual(first['status'],'possible_lead')
                    self.assertEqual(first['input_id'],flip['input_id'])
                    self.assertNotEqual(first['receipt'],flip['receipt'])
                    self.assertEqual(first['receipt'],again['receipt'])
                    self.assertFalse(first['fact_authority'])
                    self.assertNotIn('展台数目待确认',str(lookup(b,'展台数目待确认')))
                    self.assertEqual(len(report['inputs']),2)

    def test_separate_world_and_historical_cutoff(self):
        with sandbox() as s:
            write(s,'play',F.CANCEL,type='script')
            write(s,'memory',F.CANCEL,kind='memoir')
            write(s,'robot',F.CANCEL,origin='AI Generated')
            write(s,'draft',F.CANCEL,status='draft')
            write(s,'regular',F.OPEN)
            write(s,'rule',F.RULE)
            write(s,'list',F.YES)
            s.sync()
            for world,expected,ids in [('real','allow',{'regular','rule','list'}),
                                       ('fiction','deny',{'play'}),('context','deny',{'memory'})]:
                x=typed(s,world=world)
                self.assertEqual(x['inspection']['result'],expected)
                self.assertEqual({r['doc_id'] for r in x['anchors'].values()},ids)
            with as_day('2026-12-31'):
                write(s,'late',F.CANCEL,valid_from='2026-12-29')
                s.sync()
                then=typed(s,effective_on='2026-12-29',known_on='2026-12-29')
                now=typed(s,effective_on='2026-12-29',known_on='2026-12-31')
                self.assertEqual(then['inspection']['result'],'allow')
                self.assertNotIn('统一取消',str(then))
                self.assertEqual(now['inspection']['result'],'deny')

    def test_reader_sync_changes_and_aba_are_never_revalidated_from_old_snapshot(self):
        for aba in (False,True):
            with sandbox() as s:
                prepare(s,'restore','normal')
                def race(p):
                    if aba:
                        s.remove('list')
                        s.sync()
                        write(s,'list',F.YES)
                    else:
                        write(s,'notice',F.CANCEL)
                    s.sync()
                    return inspect(p)
                x=typed(s,race)
                self.assertEqual(x['status'],'unavailable')
                self.assertNotIn('materials',x)
                self.assertNotIn('draft',x)
                self.assertEqual(typed(s)['inspection']['result'],'allow' if aba else 'deny')
