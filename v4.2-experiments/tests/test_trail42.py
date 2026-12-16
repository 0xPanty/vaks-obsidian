"""AI3 source-only reuse, retraction and negative controls in disposable books."""
from copy import deepcopy
import json
import unittest

from lab.discovery_cases42 import PILOT, load
from lab.pressure42 import compare_slots
from lab.scenario42 import sandbox, as_day
from tests.test_discovery42 import opened, reply
from vaks.answer42 import lookup
from vaks.discovery42 import discover
from vaks.initiative42 import NO_AUTHORITY
from vaks.learning import hash_text
from vaks.trail42 import remember

CASE = PILOT['08']
Q = CASE.question
NEW = '沧海工坊新花盆选了两种颜色的底釉。'
EXTRA = '后台统一拍号的试行安排暂停。'


def allow(p):
    return dict(checks={k:dict(role='apart', reason='不同活动。', quote=v['text'])
                        for k,v in p['extra'].items()})


def keep(s, *, transfer=False, label='08', path='a'):
    story = PILOT[label]
    rev = load(s, story)
    def read(p):
        rows = {k:r for k,r in p['materials'].items() if r['text'] in
                (story.new, story.old[ord(path)-97])}
        x = reply(p | dict(materials=rows), transfer=transfer)
        x['idea'] = '不应被未来答题者看到的旧推断'
        return x
    with opened(s) as b:
        result = discover(b, rev, read)
        return remember(b, result), result


def ask(s, links, **kw):
    with opened(s) as b:
        return compare_slots(b, Q, **(dict(method='linked', links=links, allow_swap=True) | kw))


class TrailTests(unittest.TestCase):
    def test_can_reopen_in_a_new_session_without_sending_old_assertion(self):
        with sandbox() as s:
            links, result = keep(s)
            self.assertEqual(len(links), 1)
            saved = json.dumps(links, ensure_ascii=False)
            for private in ('a.md', 'e.md', '旧推断', 'stage', CASE.old[0], CASE.new):
                self.assertNotIn(private, saved)
            calls = []
            def answer(packet):
                calls.append(packet)
                k = next(k for k,r in packet['materials'].items() if CASE.old[0] == r['text'])
                return dict(action='answer', answer='排练曾用短拍。',
                            quotes={k:'大家改听统一的短拍'})
            x = ask(s, json.loads(saved), decide=answer)
            self.assertEqual(x['added'], ['a'])
            self.assertEqual(x['displaced'], ['c'])
            self.assertEqual(x['status'], 'unverified')
            self.assertEqual(len(calls), 1)
            p, = calls
            self.assertEqual(set(p), {'instructions','question','materials'})
            for private in ('e.md', 'a.md', '旧推断', 'linked', s.domain, '替换'):
                self.assertNotIn(private, str(p))
            self.assertEqual({v['text'] for v in p['materials'].values()}, {CASE.new, CASE.old[0]})
            self.assertEqual(x['cost']['calls'], 1)
            self.assertFalse(any(x[k] for k in NO_AUTHORITY))
            self.assertFalse(s.call('status')['cards'])

    def test_default_does_not_sacrifice_a_direct_result(self):
        with sandbox() as s:
            links,_ = keep(s)
            with opened(s) as b:
                self.assertEqual(lookup(b,Q,links=links)['selection'], 'direct')
                with self.assertRaises(TypeError):
                    lookup(b,Q,links=links,allow_swap=True)
            for limit in (1,2):
                x = ask(s, links, allow_swap=False, limit=limit)
                self.assertEqual(x['selection'], 'protected')
                self.assertFalse(x['added'] or x['displaced'])
            self.assertFalse(ask(s,links,limit=1)['added'])
            self.assertFalse(ask(s,links,chars=47)['added'])

    def test_transfer_never_enters_fact_shortcut(self):
        with sandbox() as s:
            links,_ = keep(s,transfer=True)
            self.assertEqual(links[0]['purpose'], 'creative')
            self.assertFalse(ask(s,links)['added'])
            self.assertEqual(ask(s,links,purpose='creative')['added'], ['a'])

    def test_disallow_torn_or_cross_library_pointer(self):
        with sandbox() as s:
            links,result = keep(s)
            broken = deepcopy(links)
            broken[0]['pins'][0][1] += 1
            self.assertFalse(ask(s,broken)['added'])
            broken[0]['checksum'] = hash_text({k:v for k,v in broken[0].items() if k != 'checksum'})
            self.assertFalse(ask(s,broken)['added'])
            result['findings'][0]['review']['idea'] = '新文字'
            with opened(s) as b:
                self.assertEqual(remember(b,result), [])
            for bad in (None, {'format':'bogus'}, 3, [], True):
                self.assertEqual(ask(s,[bad])['selection'], 'paused')
        with sandbox() as other:
            load(other,CASE)
            self.assertEqual(ask(other,links)['selection'], 'paused')

    def test_seed_and_unapproved_claim_cannot_create_source(self):
        with sandbox() as s:
            rev = load(s,CASE)
            with opened(s) as b:
                x = discover(b,rev,lambda p:dict(action='question',quote='拉幕人',idea='用什么提示？'))
                self.assertEqual(x['findings'][0]['kind'], 'question')
                self.assertEqual(remember(b,x), [])
                x = discover(b,rev,reply)
                x['fact_authority'] = True
                x['checksum'] = hash_text({k:v for k,v in x.items() if k != 'checksum'})
                self.assertFalse(remember(b,x))

    def test_explicit_model_output_not_search_evidence(self):
        with sandbox() as s:
            s.put('a',CASE.old[0],kind='generated')
            s.put('e',CASE.new)
            s.sync()
            with opened(s) as b:
                x = lookup(b,'晴空乐队排练时怎么开始齐奏？')
                self.assertNotIn('a',x.get('direct',[]))
                self.assertNotIn(CASE.old[0], str(x))

    def test_modified_original_delete_then_identical_restore_do_not_resurrect(self):
        for remove in (False,True):
            with self.subTest(remove=remove), sandbox() as s:
                links,result = keep(s)
                if remove:
                    s.remove('a')
                else:
                    s.put('a','晴空乐队改用灯光，排练记录需要重新整理。')
                s.sync()
                x = ask(s, links, check=self.fail)
                self.assertFalse(x['added'])
                self.assertNotIn(CASE.old[0], str(x))
                with opened(s) as b:
                    self.assertFalse(remember(b,result))
                s.put('a', CASE.old[0])
                s.sync()
                self.assertEqual(ask(s,links,check=self.fail)['selection'], 'paused')

    def test_all_new_material_checked_across_three_syncs(self):
        with sandbox() as s:
            links,_ = keep(s)
            for i,text in enumerate((NEW, '桥畔花园明天要换新的花牌。', EXTRA)):
                s.put('other'+str(i),text)
                s.sync()
            x = ask(s,links)
            self.assertEqual(x['selection'], 'new_material')
            calls = []
            def hold(p):
                calls.append(p)
                ans = allow(p)
                key = next(k for k,r in p['extra'].items() if r['text'] == EXTRA)
                ans['checks'][key]['role'] = 'related'
                return ans
            y = ask(s,links,check=hold)
            self.assertEqual(y['selection'], 'new_material')
            self.assertEqual(x['materials'], y['materials'])
            self.assertEqual(len(calls[0]['extra']), 3)
            self.assertNotIn('旧推断', str(calls))
            self.assertNotIn('answer', y)
            self.assertEqual(y['cost']['calls'], 1)

    def test_unrelated_recheck_is_temporary_and_has_a_cost(self):
        with sandbox() as s:
            links,_ = keep(s)
            s.put('x', NEW)
            s.sync()
            x = ask(s,links,check=allow)
            self.assertEqual(x['added'], ['a'])
            self.assertEqual(x['cost']['calls'], 1)
            self.assertFalse(x['fact_authority'])
            for changed in ({'quote':'假引文'}, {'role':'unknown'}, {'role':'证实'}, {'fact_authority':True}):
                def bad(p):
                    r = allow(p)
                    r['checks']['X1'].update(changed)
                    return r
                self.assertFalse(ask(s,links,check=bad)['added'])
            self.assertFalse(ask(s,links,check=lambda p:{'checks':{}})['added'])
            self.assertFalse(ask(s,links)['added'])

    def test_ranking_shift_is_not_counted_as_detection(self):
        with sandbox() as s:
            links,_ = keep(s)
            for i,text in enumerate((NEW, '桥畔花园明天要换新的花牌。',
                                     '舞美练习取消了短拍提示，改用蓝色灯光。')):
                s.put('other'+str(i),text)
                s.sync()
            x = ask(s,links,check=self.fail)
            self.assertEqual(x['direct'], ['c','e'])
            self.assertEqual(x['selection'], 'no_match')
            self.assertFalse(x['added'] or x['cost']['calls'])

    def test_overflow_or_same_origin_followup_is_not_silently_dropped(self):
        for additions in (['新增花卉册。'*120], [NEW+str(i) for i in range(9)],
                          [CASE.old[0]], ['这段明确作废。']):
            with self.subTest(n=len(additions)), sandbox() as s:
                links,_ = keep(s)
                for i,t in enumerate(additions):
                    s.put('x'+str(i), t)
                s.sync()
                self.assertFalse(ask(s,links,check=self.fail)['added'])

    def test_eighth_exception_exact_char_boundary_and_one_character_over(self):
        # Two originals plus eight additions in a separate recheck. No last
        # paragraph truncation, even when the exception is the last sentence.
        for budget in (640,641):
            with self.subTest(size=budget), sandbox() as s:
                links,_ = keep(s)
                additions = ['花园观察记录第'+str(i)+'则，种玫瑰，周末和同学继续观察。' for i in range(7)]
                used = sum(map(len, additions+[CASE.old[0],CASE.new,EXTRA]))
                additions.append('花'*(budget-used)+EXTRA)
                for i,text in enumerate(additions):
                    s.put('t'+str(i),text)
                s.sync()
                seen = []
                def check(packet):
                    seen.append(packet)
                    self.assertEqual(len(packet['materials']),2)
                    self.assertEqual(len(packet['extra']),8)
                    self.assertEqual(packet['extra']['X8']['text'],additions[-1])
                    r = allow(packet)
                    r['checks']['X8'].update(role='related',quote=EXTRA)
                    return r
                with opened(s) as b:
                    x = compare_slots(b,CASE.new,method='linked',links=links,
                                      allow_swap=True,check=check)
                self.assertFalse(x['added'])
                self.assertEqual(len(seen), int(budget == 640))
                self.assertEqual(x['selection'], 'new_material' if budget == 640 else 'unchecked')

    def test_time_window_and_stale_reader(self):
        with sandbox() as s:
            s.put('a', CASE.old[0], valid_to='2026-12-30')
            s.put('b', CASE.old[1])
            s.sync()
            s.put('e', CASE.new)
            rev = s.sync()['revision']
            with opened(s) as b:
                def select(p):
                    return reply(p | {'materials':{k:v for k,v in p['materials'].items()
                                                   if v['text'] != CASE.old[1]}})
                links = remember(b, discover(b,rev,select))
                self.assertTrue(links)
            with as_day('2026-12-30'):
                x = ask(s,links)
                self.assertFalse(x['added'])
                self.assertNotIn(CASE.old[0], str(x))
        with sandbox() as s:
            links,_ = keep(s)
            def remove_during_answer(p):
                s.remove('a')
                return dict(action='unknown',answer='不应泄露。',quotes={})
            x = ask(s,links,decide=remove_during_answer)
            self.assertEqual(x['status'], 'unavailable')
            self.assertNotIn('不应泄露', str(x))
            self.assertNotIn(CASE.old[0], str(x))

    def test_bogus_quote_and_unsupported_permissions(self):
        with sandbox() as s:
            links,_ = keep(s)
            for action in (dict(action='answer', answer='自信', quotes={}),
                           dict(action='answer', answer='自信', quotes={'R1':'捏造的引文'}),
                           dict(action='answer', answer='自信', quotes={'D':'大家改听统一的短拍'}),
                           dict(action='unknown',answer='自信',quotes={},usable_now=True),
                           dict(action='trial', answer='有用', quotes={})):
                x = ask(s,links,decide=lambda p:action)
                self.assertEqual(x['status'],'unavailable')
                self.assertNotIn('draft', x)
                self.assertEqual(x['cost']['calls'],1)

    def test_alternative_cannot_start_a_second_hop_or_outvote_direct(self):
        with sandbox() as s:
            links,_ = keep(s)
            with opened(s) as b:
                def other(p):
                    return reply(p | dict(materials={k:v for k,v in p['materials'].items()
                                                      if v['text'] in (CASE.new, CASE.old[1])}))
                extra = remember(b,discover(b,2,other))
                self.assertTrue(extra)
            self.assertEqual(ask(s, links+extra)['selection'],'ambiguous')
            self.assertEqual(ask(s, links*2)['added'],['a'])
            self.assertEqual(ask(s,links,method='near')['cost']['searches'],2)

    def test_raw_budget_and_guardrails(self):
        with sandbox() as s:
            links,_ = keep(s)
            for opts in (dict(purpose='all'),dict(limit=0),dict(chars=9999),dict(allow_swap=1),
                         dict(method='graph'),dict(check=7),dict(decide='reader')):
                with self.assertRaises(ValueError):
                    ask(s,links,**opts)
            with opened(s) as b:
                with self.assertRaises(ValueError):
                    lookup(b,'联系 a@example.com 查看安排')
                self.assertNotIn('draft', lookup(b,Q))

    def test_blocked_correction_warns_locally_without_disclosing_it(self):
        story = PILOT['04']
        with sandbox() as s:
            load(s,story)
            with opened(s) as b:
                def overconfident(p):
                    self.assertNotIn(story.new,str(p))
                    self.assertNotIn('未能核读',str(p))
                    k = next(k for k,r in p['materials'].items() if r['text'] == story.old[0])
                    return dict(action='answer',answer='肯定是九点。',quotes={k:'原定接单到九点'})
                x = lookup(b, story.question, decide=overconfident)
                self.assertEqual(x['status'], 'needs_source_check')
                self.assertIn('更正', x['warning'])
                self.assertNotIn('draft', x)
                self.assertNotIn(story.new, str(x))
