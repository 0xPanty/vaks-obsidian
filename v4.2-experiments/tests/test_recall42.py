"""The navigation surface must never authorize current use."""
from unittest import TestCase
import sqlite3

from lab.scenario42 import sandbox, as_day, CLAIM, ROOT, SUBJECT, TOPIC, SCOPE
from vaks.common import canonical


class Recall(TestCase):
    def test_explicit_then_now_and_evidence(self):
        with sandbox() as s:
            key = s.start(since='2026-11-01')
            q = '去年松展社几点截收？'
            match = s.call('trace', question=q)
            self.assertEqual(match['items'][0]['id'],key)
            self.assertNotIn('historical',match['items'][0])
            self.assertNotIn('statement',s.ask(q)['knowledge'])
            old = s.call('trace',target=key)
            self.assertFalse(old['fact_authority'] or old['usable_now'] or old['applicability_checked'])
            h = old['items'][0]['historical']
            self.assertEqual(h['evidence'][0]['text'],ROOT)
            self.assertEqual(h['statement'],CLAIM)
            self.assertFalse(s.ask()['diagnosis']['authorizes_use'])

    def test_subject_filter_is_explicit(self):
        with sandbox() as s:
            key=s.start()
            self.assertEqual(s.call('trace',subject='松展社')['items'][0]['id'],key)
            self.assertFalse(s.call('trace',question=SUBJECT, subject='新'+SUBJECT)['items'])
            self.assertFalse(s.call('trace',subject=SUBJECT,topic='其他')['items'])
            self.assertFalse(s.call('trace',question='行李箱托运')['items'])
            self.assertEqual(s.call('trace',question='北馆收件啥时候截止')['items'][0]['match'],'用词相近')

    def test_collision_has_no_default_open(self):
        with sandbox() as s:
            s.start()
            s.put('b','蓝星美术社的松展社分部负责展板。')
            s.sync()
            s.approve('b',subject='蓝星美术社',aliases=['松展社'],statement='松展社分部负责展板。')
            result = s.call('trace',question='松展社以前是怎样的？')
            self.assertEqual(result['total'],2)
            self.assertTrue(all('statement' not in r and 'historical' not in r for r in result['items']))
            self.assertEqual(s.call('trace',question='松展社',limit=1)['omitted'],1)

    def test_time_of_receipt_distinct_from_effective_time(self):
        with sandbox() as s:
            a=s.start(since='2026-12-10')
            revision=s.call('status')['revision']
            with as_day('2026-12-30'):
                s.put('clarify','松湾展览社北馆更正普通展板收件时间为十六点，自本周一开始。')
                s.sync()
                b=s.approve('clarify',statement='普通展板十六点结束收件。',replaces=a,
                            since='2026-12-28',reason='管理方书面更正了当周时限。')
                then=s.call('trace',subject=SUBJECT,known_on='2026-12-29',effective_on='2026-12-29')
                self.assertEqual([item['id'] for item in then['items']],[a])
                row=then['items'][0]
                self.assertEqual(row['known_status'],'recorded')
                self.assertEqual(row['now']['reason'],'replaced')
                self.assertNotIn('十六点',canonical(then))
                self.assertEqual(s.call('trace',target=b,known_revision=revision)['status'],'unavailable')
                late=s.call('trace',target=b,effective_on='2026-12-29')['items'][0]
                self.assertTrue(late['learned_later'])
                self.assertEqual(late['date_check'],'within_recorded_dates')
                self.assertEqual(s.call('trace',target=b,effective_on='2026-12-27')['items'][0]['date_check'],'outside')
                self.assertNotEqual(s.ask()['knowledge'].get('statement'),CLAIM)

    def test_history_no_dates_means_unknown_period(self):
        with sandbox() as s:
            key=s.start()
            self.assertEqual(s.call('trace',target=key,effective_on='2025-04-05')['items'][0]['date_check'],'unspecified')
            self.assertEqual(s.call('trace',subject=SUBJECT,known_on='2025-04-05')['total'],0)
            with self.assertRaises(ValueError):
                s.approve(replaces=key,since='2027-01-01')

    def test_changed_evidence_uses_catalog_original_only(self):
        with sandbox() as s:
            key=s.start()
            s.put('base','松湾展览社的北馆普通展板在十五点停止收件。')
            s.sync()
            row=s.call('trace',target=key)['items'][0]
            self.assertEqual(row['now']['status'],'suspended')
            self.assertTrue(row['historical']['evidence'][0]['superseded_source'])
            self.assertEqual(row['historical']['evidence'][0]['text'],ROOT)
            item=s.item(key)
            self.assertEqual(item['evidence'][0]['text'],ROOT)
            self.assertNotIn('irrelevant',item['next_actions'])
            self.assertNotIn('statement',s.ask()['knowledge'])

    def test_tampered_archive_fails_closed(self):
        with sandbox() as s:
            key=s.start()
            old=s.ref('base')['anchor']['source_sha256']
            s.put('base','松湾展览社北馆已改期。')
            s.sync()
            with sqlite3.connect(s.run/'catalog.sqlite') as db:
                db.execute("UPDATE revision SET data=x'0066' WHERE content_hash=?",(old,))
            db.close()
            for op, arg in [('trace',dict(target=key)),('triage',{})]:
                with self.subTest(op), self.assertRaises(ValueError):
                    s.call(op,arg)

    def test_expired_decision_but_live_source_is_historical(self):
        with sandbox() as s:
            key=s.start(until='2027-01-01',since='2026-12-01')
            with as_day('2027-01-01'):
                old=s.call('trace',target=key,effective_on='2027-01-01')['items'][0]
                self.assertEqual(old['date_check'],'outside')
                self.assertEqual(old['now']['reason'],'expired')
                self.assertIn('historical',old)
                self.assertNotIn('statement',s.ask()['knowledge'])
                self.assertNotIn('irrelevant',s.item(key)['next_actions'])

    def test_evidence_budget_is_all_or_none(self):
        with sandbox() as s:
            key=s.start()
            mini=s.call('trace',target=key,budget=len(ROOT)-1)
            self.assertEqual(mini['status'],'insufficient_budget')
            self.assertFalse(mini['items'])
            self.assertNotIn(CLAIM,canonical(mini))
            self.assertEqual(s.call('trace',target=key,budget=len(ROOT))['used'],len(ROOT))

    def test_no_cross_domain_or_removed_source(self):
        for mode in ['domain','delete','archive','withdraw','hidden']:
            with self.subTest(mode), sandbox() as s:
                s.put('keep','清单目录')
                key=s.start()
                if mode=='domain':
                    s.put('base',ROOT,domain='别处')
                elif mode=='archive':
                    s.put('base',ROOT,status='archived')
                elif mode=='withdraw':
                    root=s.card(key)['roots'][0]
                    s.call('withdraw',target=root,revision=s.call('status')['revision'],reason='来源撤回')
                elif mode=='hidden':
                    s.put('base','%%'+ROOT+'%%')
                else:
                    s.remove('base')
                s.sync()
                for op,args in [('trace', dict(target=key)),('trace',dict(question=SUBJECT)),
                                ('triage',{}),('history',{})]:
                    view=s.call(op,args)
                    self.assertNotIn(CLAIM,canonical(view))
                    if op == 'history':
                        self.assertNotIn(SUBJECT,canonical(view))
                        self.assertNotIn(TOPIC,canonical(view))
                    if op=='trace':
                        self.assertFalse(view['items'])

    def test_no_open_when_later_revoked_even_at_old_cutoff(self):
        with sandbox() as s:
            k=s.start()
            revision=s.call('status')['revision']
            s.call('withdraw',target=k,revision=revision,reason='材料错误')
            self.assertEqual(s.call('trace',target=k,known_revision=revision)['status'],'unavailable')
            self.assertNotIn(CLAIM,canonical(s.call('history')))

    def test_conflicting_and_invalid_arguments(self):
        with sandbox() as s:
            key=s.start()
            for extra in (dict(known_on='2026-02-29'),dict(known_on='2026-12-31'),dict(known_revision=False),
                          dict(known_revision=999),dict(known_revision=1,known_on='2026-12-29'),
                          dict(effective_on=1),dict(limit=True),dict(limit=0),dict(budget=-1),
                          dict(subject=SUBJECT),dict(as_of=0)):
                with self.subTest(extra), self.assertRaises(ValueError):
                    s.call('trace',target=key,**extra)
            with self.assertRaises(ValueError):
                s.call('trace')

    def test_direct_query_keeps_scope_rules_and_reasons(self):
        with sandbox() as s:
            s.start()
            self.assertEqual(s.ask()['diagnosis']['stage'],'review')
            self.assertEqual(s.ask(scope='南馆')['diagnosis']['stage'],'selection')
            self.assertEqual(s.ask(strategy='off')['diagnosis']['stage'],'off')
            self.assertNotIn('statement',s.ask('松湾展览社的南馆普通展板呢？')['knowledge'])
            self.assertNotIn('statement',s.ask(scope='其他批次')['knowledge'])
            self.assertFalse(s.ask()['knowledge']['applicability_checked'])
            self.assertNotIn('statement',s.ask(mode='history')['knowledge'])

    def test_no_trace_of_unsynced_files(self):
        with sandbox() as s:
            key=s.start()
            s.put('rule','北馆来函')
            with self.assertRaises(ValueError):
                s.call('trace',target=key)
            self.assertNotIn('statement',s.ask()['knowledge'])
