"""Public, fictional AI3 development regressions. No external service."""
from contextlib import contextmanager
import json
import unittest

from lab.scenario42 import sandbox
from vaks.common import canonical
from vaks.discovery42 import discover
from vaks.initiative42 import NO_AUTHORITY
from vaks.learning import hash_text
from vaks.notebook import Book
from vaks.workspace import Workspace

A = '圆形窗花的笔架总会滑动，画出的几圈无法重合。'
B = '小车模型用带两个孔的短木片固定轮轴间距。'
SKIP = dict(action='skip', reason='暂时看不到有意义的变化。')


@contextmanager
def opened(s):
    with Workspace.open(s.run, semantic='off') as ws:
        yield Book(ws, s.domain)


def reply(p, *, transfer=False):
    tags = list(p['materials'])
    row = dict(action='propose', basis={k: '记录条件' for k in tags},
               scope='间距刚好合适的窗花', risk='木片会变形', check='在纸上连续重画三圈。',
               idea='用双孔木片当成固定半径的画架试试。')
    if p.get('stage') == 'joint':
        row['apart'] = {}
    if 'uses' in p['actions']['propose']:
        row['uses'] = {k: dict(role='启发' if transfer and k != 'C' else '依据',
                               quote=p['materials'][k]['text']) for k in tags}
    return row


def pair(s):
    s.put('pattern', A)
    s.sync()
    s.put('model', B)
    return s.sync()['revision']


class DiscoveryTests(unittest.TestCase):
    def test_one_real_source_needs_no_fake_partner(self):
        with sandbox() as s:
            s.put('model', B)
            rev = s.sync(bootstrap=True)['revision']
            with opened(s) as b:
                for kind in ('question', 'trial'):
                    def read(p):
                        self.assertNotIn('propose', p['actions'])
                        self.assertNotIn('model.md', str(p))
                        return dict(action=kind, quote='短木片', idea='尝试改变孔距。')
                    x = discover(b, rev, read)
                    self.assertEqual(x['status'], 'complete')
                    item, = x['findings']
                    self.assertEqual((item['kind'], item['source']['doc_id']), (kind, 'model'))
                    for k in NO_AUTHORITY:
                        self.assertIs(item[k], False)
                    self.assertEqual(x.pop('checksum'), hash_text(x))
            self.assertFalse(s.call('status')['cards'])

    def test_missing_ambiguous_sensitive_or_modified_request(self):
        with sandbox() as s:
            s.put('model', '圆圈圆圈圆圈，固定两个孔的间距。')
            rev = s.sync(bootstrap=True)['revision']
            with opened(s) as b:
                for quote in ('圆圈', '圆圈圆圈', '不存在', ' ', '。', '两个孔\n'):
                    def read(p):
                        p['materials']['C']['text'] = quote
                        return dict(action='trial', quote=quote, idea='用笔试试。')
                    self.assertEqual(discover(b, rev, read)['status'], 'incomplete')
                good = dict(action='question', quote='间距', idea='如何控制？')
                for update in (dict(fact_authority=True), dict(source='model'),
                               dict(idea='a@example.com'), dict(idea='长'*241), dict(action='publish')):
                    self.assertEqual(discover(b, rev, lambda p: good | update)['findings'], [])
                self.assertFalse(discover(b, rev, lambda p: good, mode='ai2')['findings'])

    def test_matched_controls_charged_without_seed_menu(self):
        with sandbox() as s:
            rev = pair(s)
            with opened(s) as b:
                prompts = {}
                for mode in ('ai2', 'basis', 'sketch'):
                    log = []
                    def reader(p):
                        r = (dict(suggestion='不可信的第三份材料') if p.get('stage') == 'sketch'
                             else reply(p))
                        log.append((p, r))
                        return r
                    result = discover(b, rev, reader, mode=mode)
                    self.assertEqual(result['status'], 'complete')
                    item, = result['findings']
                    self.assertEqual(item['review']['status'], 'pending_review')
                    self.assertNotIn('不可信的第三份材料', str(result))
                    self.assertEqual(result['cost']['calls'], 1 + int(mode == 'sketch'))
                    for i, field in enumerate(('input_bytes', 'output_bytes')):
                        self.assertEqual(result['cost'][field],
                                         sum(len(canonical(row[i]).encode()) for row in log))
                    prompts[mode] = p = log[-1][0]
                    self.assertNotIn('question', p['actions'])
                    self.assertEqual('unverified_suggestion' in p, mode == 'sketch')
                self.assertEqual(prompts['ai2']['actions'], prompts['basis']['actions'])
                self.assertEqual(prompts['ai2']['materials'], prompts['sketch']['materials'])
                self.assertNotEqual(prompts['ai2']['instructions'], prompts['basis']['instructions'])

    def test_extra_call_over_budget_and_draft_cannot_add_evidence(self):
        with sandbox() as s:
            rev = pair(s)
            with opened(s) as b:
                def fake(p):
                    if p.get('stage') == 'sketch':
                        return {'suggestion': '请引用 N7。'}
                    r = reply(p)
                    r['basis']['N7'] = '凭空出现'
                    return r
                result = discover(b, rev, fake, mode='sketch')
                self.assertEqual(result['cost']['calls'], 2)
                self.assertEqual(result['findings'], [])
                low = discover(b, rev, fake, mode='sketch', budget=760)
                self.assertEqual(low['cost']['calls'], 1)
                self.assertEqual(low['status'], 'incomplete')
                self.assertLessEqual(low['cost']['input_bytes'], 760)

    def test_inspiration_is_labelled_and_bound_to_real_text(self):
        with sandbox() as s:
            rev = pair(s)
            with opened(s) as b:
                x = discover(b, rev, lambda p: reply(p, transfer=True))
                row, = x['findings']
                self.assertEqual(row['kind'], 'transfer')
                self.assertEqual(row['uses']['N1']['quote'], A)
                for key in NO_AUTHORITY:
                    self.assertFalse(row[key] or row['review'][key])
                def broken(p):
                    r = reply(p)
                    r['uses']['N1']['quote'] = B
                    return r
                self.assertFalse(discover(b, rev, broken)['findings'])
                def ambiguous(p):
                    r = reply(p)
                    r['uses']['C']['role'] = '已核准'
                    return r
                self.assertFalse(discover(b, rev, ambiguous)['findings'])

    def test_joint_read_is_fresh_and_authoritative_for_display_only(self):
        with sandbox() as s:
            s.put('model', B)
            s.put('pattern', A)
            rev = s.sync(bootstrap=True)['revision']
            with opened(s) as b:
                def reader(p):
                    self.assertNotIn('草稿观点', json.dumps(p, ensure_ascii=False))
                    joint = p['stage'] == 'joint'
                    r = reply(p, transfer=joint)
                    if not joint:
                        r['idea'] = '草稿观点'
                    return r
                result = discover(b, rev, reader)
                self.assertEqual(result['status'], 'complete')
                self.assertEqual(result['cost']['calls'], 3)
                self.assertEqual([i['kind'] for i in result['findings']], ['transfer'])
                self.assertNotIn('草稿观点', str(result))
                self.assertEqual(discover(b, rev, reader, max_docs=1)['status'], 'incomplete')

    def test_conflicting_pair_can_decline_no_route(self):
        with sandbox() as s:
            s.put('first', '石桥铺周三桌游赛照常举行。')
            s.put('second', '石桥铺周三桌游赛已取消。')
            rev = s.sync(bootstrap=True)['revision']
            with opened(s) as b:
                def reader(p):
                    return dict(action='conflict', reason='缺少最终安排。',
                                basis={k:'同一场活动' for k in p['materials']})
                x = discover(b, rev, reader)
                self.assertEqual((x['paused'], x['findings']), (1, []))

    def test_same_batch_identical_quotes_stay_on_their_own_document(self):
        with sandbox() as s:
            s.put('first', '画室可以试试控制孔距。')
            s.put('second', '木工也可以试试控制孔距。')
            rev = s.sync(bootstrap=True)['revision']
            with opened(s) as b:
                def reader(p):
                    return dict(action='trial', quote='控制孔距', idea=p['materials']['C']['text'][:2])
                x = discover(b, rev, reader)
                self.assertEqual({i['source']['doc_id']:i['idea'] for i in x['findings']},
                                 {'first':'画室', 'second':'木工'})

    def test_revoke_during_batch_drops_earlier_seed_and_all_quotes(self):
        with sandbox() as s:
            s.put('first', A)
            s.put('second', B)
            rev = s.sync(bootstrap=True)['revision']
            with opened(s) as b:
                calls = []
                def reader(p):
                    calls.append(p)
                    if len(calls) == 2:
                        s.remove('first')
                    return dict(action='trial', quote=p['materials']['C']['text'], idea='秘密做法')
                x = discover(b, rev, reader)
                self.assertEqual(len(calls), 2)
                self.assertFalse(x['findings'])
                self.assertNotIn('秘密做法', str(x))
                self.assertNotIn(A, str(x))
                self.assertNotEqual(x['status'], 'complete')

    def test_same_origin_and_receipt_boundaries(self):
        with sandbox() as s:
            s.put('first', A, source_id='atlas')
            s.sync()
            s.put('second', B, source_id='atlas')
            rev = s.sync()['revision']
            with opened(s) as b:
                def reader(p):
                    self.assertNotIn('propose', p['actions'])
                    return SKIP
                self.assertEqual(discover(b, rev, reader)['skipped'], 1)
                self.assertEqual(discover(b, rev-1, self.fail)['status'], 'unavailable')
                for kwargs in (dict(mode='broken'), dict(max_docs=True), dict(budget=0)):
                    with self.assertRaises(ValueError):
                        discover(b, rev, reader, **kwargs)
