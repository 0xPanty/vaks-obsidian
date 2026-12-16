"""Disposable, text-only driver: the caller controls no paths or approvals."""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from unittest import TestCase

from lab.try_ai42 import demo, replay_extra, trial
from tests.test_initiative42 import A, B, C, combine
from tests.test_draft42 import E, reply
from vaks.common import IntegrityError

EXAMPLE = dict(old=[A, B], arrival=C, update=E)


def cli(*rows):
    result = subprocess.run([sys.executable, '-B', '-m', 'lab.try_ai42', '--live'],
                            input=''.join(json.dumps(p, ensure_ascii=False) + '\n' for p in rows),
                            text=True, capture_output=True, cwd=Path(__file__).resolve().parents[1],
                            timeout=30)
    return result.returncode, [json.loads(s) for s in result.stdout.splitlines()]


class LiveReaderTest(TestCase):
    def test_live_session_finds_the_specific_old_duration_then_stops(self):
        result = replay_extra()
        self.assertEqual(result['approved_count'], 0)
        self.assertEqual(result['status'], 'paused')
        self.assertIn('十六秒', result['seen']['N2'])
        self.assertEqual(result['update']['affected'], ['N2'])
        self.assertIn('二十秒', result['update']['quote'])
        self.assertIn('每页最多三行', result['draft']['evidence']['N4']['text'])
        self.assertIn('四秒', result['draft']['idea'])
        self.assertNotIn('model_ms', result['draft']['metrics'])

    def test_demo_replays_the_existing_search_and_change(self):
        stream = StringIO()
        with redirect_stdout(stream):
            demo()
        text = stream.getvalue()
        self.assertIn('AI 补查', text)
        self.assertIn('至少错过', text)
        self.assertIn('提示暂停', text)
        self.assertNotIn('/Users/', text)

    def test_real_pipe_without_precomputed_cases(self):
        code, rows = cli(EXAMPLE, combine('N1', 'N2'), reply())
        self.assertEqual(code, 0)
        self.assertEqual([v['stage'] for v in rows[:-1]], ['inquire', 'draft-impact'])
        self.assertNotIn(E, str(rows[0]))
        self.assertIn(E, str(rows[1]))
        self.assertNotIn('ticket', str(rows))
        out = rows[-1]['result']
        self.assertEqual(out['status'], 'paused')
        self.assertEqual(out['approved_count'], 0)
        self.assertFalse(out['usable_now'] or out['fact_authority'])
        self.assertEqual(out['draft']['evidence']['C']['text'], C)

    def test_no_impact_prompt_after_skip(self):
        code, rows = cli(EXAMPLE, dict(action='skip', reason='没有新联系。'))
        self.assertEqual(code, 0)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]['result']['status'], 'skipped')
        self.assertNotIn(E, str(rows))

    def test_cannot_name_a_vault_import_a_file_or_submit_an_approval(self):
        for data in (dict(EXAMPLE, path='somewhere'), dict(EXAMPLE, old=[]),
                     dict(EXAMPLE, old=['联系 fake@example.org']), dict(EXAMPLE, old='a')):
            with self.subTest(keys=list(data)), self.assertRaises((TypeError, ValueError)):
                trial(data, lambda *_: self.fail('不能发出请求'))
        code, rows = cli(EXAMPLE, dict(action='approve'))
        self.assertNotEqual(code, 0)
        self.assertFalse(rows[-1]['result']['usable_now'])

    def test_eof_releases_no_partial_answer(self):
        code, rows = cli(EXAMPLE, combine('N1', 'N2'))
        self.assertNotEqual(code, 0)
        self.assertEqual(rows[-1]['result']['status'], 'not_completed')
        self.assertNotIn('draft', rows[-1]['result'])

    def test_invalid_update_is_not_returned_as_a_successful_trial(self):
        with self.assertRaises(IntegrityError):
            trial(EXAMPLE, lambda stage, _: combine('N1', 'N2') if stage == 'inquire'
                  else dict(reply(), quote='不在原文的引句。'))
