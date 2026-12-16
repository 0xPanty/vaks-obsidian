"""An open question can be resurfaced, not silently answered or promoted."""
from copy import deepcopy
import unittest

from lab.discovery_cases42 import SOLO, load
from lab.revisit_story42 import follow, STEPS
from lab.scenario42 import sandbox
from tests.test_discovery42 import opened
from vaks.discovery42 import discover
from vaks.initiative42 import NO_AUTHORITY
from vaks.revisit42 import revisit


def question(p):
    return dict(action='question', idea='纸的尺寸和张数是多少？', quote='纸张尺寸和用量')


def seeded(s):
    rev = load(s, SOLO['18'])
    with opened(s) as b:
        return discover(b, rev, question)


def read(p):
    roles = dict(zip([t for k,t in STEPS], ['apart','supplies','limits']))
    return dict(checks={k:dict(role=roles.get(v['text'],'unknown'), quote=v['text'],
                                reason='由原文核对适用对象。') for k,v in p['extra'].items()})


class RevisitTests(unittest.TestCase):
    def test_card_is_not_created_no_alert_on_unrelated_deletion_stops(self):
        rows = []
        def reader(p):
            self.assertEqual(set(p['materials']), {'C'})
            self.assertNotIn('source_sha256',str(p))
            self.assertNotIn('e.md',str(p))
            self.assertNotIn('由原文核对', str(p))
            rows.append(len(p['extra']))
            return read(p)
        results = follow(question, reader)
        self.assertEqual(rows, [1,2,3])
        self.assertEqual([r['status'] for r in results],
                         ['quiet','possible_lead','needs_context','paused'])
        self.assertEqual([r['show'] for r in results], [False,True,True,False])
        self.assertEqual([r['cost']['calls'] for r in results], [1,1,1,0])
        self.assertEqual({v['role'] for v in results[2]['evidence'].values()}, {'limits','supplies'})
        for row in results:
            self.assertFalse(any(row[k] for k in NO_AUTHORITY))
        self.assertNotIn('清单',str(results[-1]))

    def test_no_change_unchanged_reports_and_cross_sandbox(self):
        with sandbox() as s:
            seed = seeded(s)
            with opened(s) as b:
                self.assertEqual(revisit(b,seed,0,self.fail)['status'],'no_change')
            s.put(*STEPS[1])
            s.sync()
            copy = deepcopy(seed)
            with opened(s) as b:
                one = revisit(b,seed,0,read)
                two = revisit(b,seed,0,read)
                self.assertEqual(one['receipt'],two['receipt'])
                self.assertEqual(copy, seed)
                self.assertFalse(revisit(b,seed,1,self.fail)['show'])
                self.assertFalse(revisit(b,seed,0,self.fail,chars=32)['show'])
                altered = deepcopy(seed)
                altered['findings'][0]['idea'] = '编造的要求'
                self.assertFalse(revisit(b,altered,0,self.fail)['show'])
                with self.assertRaises(ValueError):
                    revisit(b,seed,-1,read)
            self.assertFalse(s.call('status')['cards'])
        with sandbox() as other:
            seeded(other)
            other.put(*STEPS[1])
            other.sync()
            with opened(other) as b:
                self.assertEqual(revisit(b,seed,0,self.fail)['status'],'paused')

    def test_conflict_unknown_and_reply_omissions(self):
        with sandbox() as s:
            seed = seeded(s)
            s.put(*STEPS[1])
            s.put(*STEPS[2])
            s.sync()
            with opened(s) as b:
                for mode,expected in [('conflict','conflict'),('unknown','unresolved'),
                                      ('omit','paused'),('quote','paused'),('promote','paused')]:
                    def reader(p):
                        out = read(p)
                        if mode == 'omit':
                            del out['checks']['X2']
                        elif mode == 'promote':
                            out['fact_authority'] = True
                        elif mode == 'quote':
                            out['checks']['X1']['quote'] = '查无此句'
                        else:
                            for row in out['checks'].values():
                                row['role'] = mode
                        return out
                    result = revisit(b,seed,0,reader)
                    self.assertEqual(result['status'],expected)
                    self.assertFalse(result['usable_now'])

    def test_corrected_or_missing_original_drops_reader_reply(self):
        with sandbox() as s:
            seed = seeded(s)
            s.put(*STEPS[1])
            s.sync()
            def changing(p):
                s.remove('e')
                return read(p)
            with opened(s) as b:
                r = revisit(b,seed,0,changing)
                self.assertFalse(r['show'])
                self.assertNotIn('纸',str(r))
            s.sync()
            s.put('e',SOLO['18'].new)
            s.sync()
            with opened(s) as b:
                self.assertFalse(revisit(b,seed,0,self.fail)['show'])

    def test_exclude_explicit_generated_inputs_from_discovery_and_followup(self):
        with sandbox() as s:
            s.put('bad','虚构的模型回答，带五张大纸。',kind='generated')
            s.sync()
            s.put('e',SOLO['18'].new)
            rev = s.sync()['revision']
            def check(p):
                self.assertNotIn('五张大纸',str(p))
                return question(p)
            with opened(s) as b:
                report = discover(b,rev,check)
                self.assertEqual(report['status'],'complete')
            s.put('new','虚构的模型回答，带十五张大纸。',origin='assistant')
            rev = s.sync()['revision']
            with opened(s) as b:
                self.assertEqual(discover(b,rev,self.fail)['status'],'incomplete')
                self.assertFalse(revisit(b,report,0,self.fail)['show'])

    def test_no_cross_use_of_a_trial(self):
        with sandbox() as s:
            rev = load(s,SOLO['18'])
            with opened(s) as b:
                not_a_question = discover(b,rev,lambda p:question(p)|dict(action='trial'))
            s.put(*STEPS[1])
            s.sync()
            with opened(s) as b:
                self.assertFalse(revisit(b,not_a_question,0,self.fail)['show'])

    def test_whitespace_in_derived_labels_cannot_bypass_veto(self):
        from vaks.answer42 import lookup
        for kind in ['AI Generated', 'ai-generated', 'AI_Generated', 'ＡＩ　ＧＥＮＥＲＡＴＥＤ',
                     'AI  generated', 'Ai–generated', 'AI 生成', 'ai assistant']:
            with self.subTest(kind=kind), sandbox() as s:
                old = seeded(s)
                s.put('made', '纸艺课需带五张红色纸。', type=kind)
                r = s.sync()['revision']
                with opened(s) as b:
                    self.assertNotIn('五张红色纸', str(lookup(b, '纸艺课五张红色纸')))
                    self.assertFalse(discover(b,r,self.fail)['findings'])
                    self.assertFalse(revisit(b,old,0,self.fail)['show'])

    def test_copy_prior_and_distinguish_questions_on_the_same_source(self):
        with sandbox() as s:
            rev = load(s, SOLO['18'])
            with opened(s) as b:
                first = discover(b,rev,question)
                another = discover(b,rev,lambda p:question(p)|{'idea':'可以几人合用一张？'})
            s.put(*STEPS[1])
            s.sync()
            with opened(s) as b:
                def edit(p):
                    first['findings'][0]['source']['doc_id'] = 'changed'
                    return read(p)
                x = revisit(b,first,0,edit)
                y = revisit(b,another,0,read)
                another['findings'][0]['source']['doc_id'] = 'changed'
                self.assertEqual(x['original']['doc_id'], 'e')
                self.assertEqual(y['original']['doc_id'], 'e')
                self.assertNotEqual(x['receipt'], y['receipt'])

    def test_common_attribution_variants_and_false_positive_controls(self):
        from vaks.answer42 import lookup
        for meta, blocked in [
            ({'type':'AI Summary'}, True), ({'kind':'AI 摘要'}, True),
            ({'type':'机器生成'}, True), ({'source':'assistant'}, True),
            ({'vaks_origin':'AI generated'}, True), ({'source':'summary'}, False),
            ({'source':'AI学会'}, False), ({'kind':'手写笔记'}, False)
        ]:
            with self.subTest(meta=meta), sandbox() as s:
                s.put('typed','小河镇纸艺课有十张白纸。',**meta)
                rev = s.sync(bootstrap=True)['revision']
                with opened(s) as b:
                    r = lookup(b,'小河镇纸艺课有几张白纸？')
                    self.assertEqual('typed' not in r.get('direct',[]), blocked)
                    x = discover(b,rev,lambda p:dict(action='skip',reason='暂不提示。'))
                    self.assertEqual(x['cost']['calls'], 0 if blocked else 1)
