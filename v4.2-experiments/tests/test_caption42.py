"""A named YAML title locates a complete obligation. It cannot sign it."""
from unittest import TestCase

from lab import caption42, operations42 as ops
from lab.scenario42 import REVIEWER, sandbox
from vaks.common import IntegrityError


CASE = next(p for p, _, _ in caption42.cases() if p['kind']=='yaml')
TITLE = CASE['keep']['meta']['title']
TASK = CASE['keep']['body']


def prepare(s, *, extra='', aliases=(), prior=''):
    s.put('base', CASE['source']+extra)
    if prior:
        s.put('other', prior)
    s.sync()
    key = s.approve('base', **dict(CASE['claim'], aliases=list(aliases)))
    if not ops.inspect_answer(s, key, CASE)['valid']:
        raise AssertionError('旧判断尚未生效')
    return key


def action(s, key, line=5):
    return s.action(key, 'irrelevant', ops.REASON, citation=dict(doc_id='memo', line=line))


class CaptionChecks(TestCase):
    def check_blocked(self, s, key):
        self.assertNotIn('irrelevant', s.item(key)['next_actions'])
        with self.assertRaises(IntegrityError):
            s.sign(action(s, key))
        answer = ops.inspect_answer(s, key, CASE)
        self.assertFalse(answer['valid'] or answer['exposed'])

    def test_six_service_pairs_require_explicit_review(self):
        for p, arm, independent in caption42.cases():
            if p['kind']!='yaml':
                continue
            with self.subTest(code=p['code'], arm=arm):
                row = ops.trial(sandbox, p, arm, 'resolve')
                self.assertTrue(row['baseline_ok'])
                self.assertFalse(row['auto']['valid'] or row['auto']['exposed'])
                self.assertEqual(row['signed'], independent)
                self.assertEqual(row['after']['valid'], independent)
                self.assertEqual(row['after']['accurate'], independent)
                self.assertEqual(row['after']['exposed'], independent)

    def test_title_is_not_a_citation_or_a_shortcut(self):
        with sandbox(domain=CASE['domain']) as s:
            key = prepare(s)
            s.put('memo', TASK, title=TITLE)
            s.sync()
            receipt = s.item(key)['exclusion']
            self.assertFalse(receipt['authorizes_use'])
            self.assertEqual(receipt['editions'][0]['file_sha256'], s.ref('memo')['anchor']['source_sha256'])
            with self.assertRaises(IntegrityError):
                s.sign(action(s, key, 3))
            quick = s.call('recheck', target=key)
            with self.assertRaises(IntegrityError):
                s.call('recheck', target=key, reviewer=REVIEWER, reason=ops.REASON, token=quick['token'])
            plan = s.call('resolve', actions=[action(s, key)])
            self.assertEqual(plan['quotes'][key]['text'], TASK)
            self.assertFalse(s.card(key)['valid'])
            s.sign(action(s, key))
            self.assertTrue(ops.inspect_answer(s, key, CASE)['accurate'])
            s.put('memo', TASK, title=TITLE+'，全部业务暂停')
            s.sync()
            self.check_blocked(s, key)

    def test_changed_title_invalidates_unsigned_preview(self):
        with sandbox(domain=CASE['domain']) as s:
            key = prepare(s)
            s.put('memo', TASK, title=TITLE)
            s.sync()
            plan = s.call('resolve', actions=[action(s, key)])
            s.put('memo', TASK, title=TITLE+'，试航暂停')
            s.sync()
            with self.assertRaises(IntegrityError):
                s.call('resolve', actions=plan['actions'], token=plan['token'], reviewer=REVIEWER)
            self.check_blocked(s, key)

    def test_no_title_fallback_for_partial_or_competing_evidence(self):
        for title, body, setup in (
                (TITLE+'，全部业务暂停', TASK, {}),
                (TITLE, TASK+'\n其他业务同时暂停。', {}),
                (TITLE, TASK+'本次登记也适用于预约试航。', {}),
                (TITLE, '教练领用工装。', {}),
                ('云舷社办事规程', TASK, dict(aliases=['云舷社'])),
                (TITLE, TASK, dict(aliases=['云舷社'])),
                (TITLE, TASK, dict(extra='教练登记期间暂停试航预约。')),
                (TITLE, TASK, dict(prior='本社[[memo]]实施后普通学员试航预约立即暂停。')),
                # A third note is out of scope even without a recognized link.
                (TITLE, TASK, dict(prior='办公室换了窗帘。'))):
            with self.subTest(title=title, body=body, setup=setup), sandbox(domain=CASE['domain']) as s:
                key = prepare(s, **setup)
                s.put('memo', body, title=title)
                s.sync()
                self.check_blocked(s, key)

    def test_removal_cannot_turn_a_batch_into_one_new_notice(self):
        with sandbox(domain=CASE['domain']) as s:
            key = prepare(s)
            s.put('memo', TASK, title=TITLE)
            s.put('other', '登记期间停止试航预约。')
            s.sync()
            self.check_blocked(s, key)
            s.remove('other')
            s.sync()
            self.check_blocked(s, key)
