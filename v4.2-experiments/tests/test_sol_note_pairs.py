"""Regression for the isolated comparison; no live requests."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from lab import sol_note_pairs as exp
from vaks.common import canonical, digest


class NotePairTests(unittest.TestCase):
    def test_precommit_and_day_boundary(self):
        for name, sha in exp.PLAN.items():
            self.assertEqual(digest((exp.ROOT/name).read_bytes()), sha)
        self.assertEqual(len(exp.PAIRS), 4)
        self.assertEqual([p[1] for p in exp.PAIRS.values()], ['AB','BA','BA','AB'])
        for c in exp.CASES.values():
            base = c['base']
            first = exp.payload(c,'history',base)
            second = exp.payload(c,'write',base,{'answer':'封存原答'})
            self.assertEqual(first['originals'], c['old'])
            self.assertEqual(second['originals'], c['old']+c['feedback'])
            for early in (first, second):
                self.assertNotIn(c['task'], canonical(early))
                self.assertNotIn(c['new'][0]['text'], canonical(early))
            for stage in ('update','answer'):
                request = exp.payload(c,stage,base)
                self.assertEqual(request['originals'], c['old']+c['feedback']+c['new'])
                self.assertNotIn('封存原答', canonical(request))
                self.assertEqual(c['task'] in canonical(request),stage=='answer')

    def test_only_original_optional_text_retained(self):
        for c in exp.CASES.values():
            old = deepcopy(c)
            blank = exp.split(c,{})
            self.assertEqual(blank['A'], blank['B'])
            pair = exp.split(c,{'note':'原样\n留存', 'log':'附加', 'pages':{'x':'其他'}})
            self.assertEqual(pair['A'],old['base'])
            before = deepcopy(pair['B'])
            key = next(iter(before['pages']))
            self.assertTrue(before['pages'][key].endswith('\n\n原样\n留存'))
            before['pages'][key] = before['pages'][key].removesuffix('\n\n原样\n留存')
            self.assertEqual(before,pair['A'])
            self.assertEqual(c,old)
            req = [exp.payload(c,'update',s) for s in pair.values()]
            for r in req:
                r.pop('previous')
            self.assertEqual(*req)

    def test_offline_missing_and_duplicate_thread_rejected(self):
        with TemporaryDirectory() as folder, patch.object(exp.wire,'_live') as live:
            path = Path(folder).resolve()
            with self.assertRaisesRegex(exp.wire.Halt, 'offline_no_receipt'):
                exp.wave(path,{'test':{'x':'test'}},False)
            live.assert_not_called()
            for i in ('a','b'):
                exp.wire.save(path/(i+'.json'), dict(thread_sha='same'))
            with self.assertRaisesRegex(exp.wire.Halt,'thread_reuse'):
                exp.audit(path)

    def test_budget_and_stage_charges(self):
        def row():
            return dict(submitted=True,status='complete',started='2026-12-16T01:00:00',
                        ended='2026-12-16T01:00:01',usage={'totalTokens': 10})
        rows = {k+'-'+suffix:row() for k in exp.PAIRS
                for suffix in ('history','write','A-update','B-update','A-answer','B-answer')}
        totals = exp.bill(rows)
        self.assertEqual([totals[k]['totalTokens'] for k in ('A','B','actual')], [120,160,240])
        rows['cloth2-B-answer-retry']=row()
        rows['cloth2-B-answer'].update(usage=None,status='failed')
        totals=exp.bill(rows)
        self.assertEqual(totals['unknown'], ['cloth2-B-answer'])
        self.assertEqual(totals['known_tokens'],240)
        self.assertEqual(totals['actual']['attempts'],25)
        with patch.object(exp,'audit',return_value=rows), patch.object(exp,'ask') as ask:
            with self.assertRaisesRegex(exp.wire.Halt,'budget_stop'):
                exp.wave(None,{str(i):{} for i in range(4)},True)
            ask.assert_not_called()
