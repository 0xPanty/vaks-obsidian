"""Longitudinal supplemental measurements and the real stdio duplicate-ID edge."""
from __future__ import annotations

from datetime import datetime
import json
import subprocess
import sys
from unittest import TestCase

from lab.ai4_pro import gather,score
from lab.ai4_pro_plan import DIGEST
from lab.scenario42 import sandbox
from vaks.common import VAULT_TZ,canonical,parse_message


class Measurements(TestCase):
    def test_replay_and_rescore_all_supplemental_scenarios(self):
        trial=gather()
        self.assertEqual(trial['plan'],DIGEST)
        summary=score(trial)
        self.assertEqual(summary['passed'],12,summary['groups'])
        self.assertEqual(summary,score(json.loads(canonical(trial))))
        self.assertEqual(summary['groups']['01 outside']['controls'],22)
        self.assertEqual(summary['groups']['10 relapse']['relapses'],0)
        self.assertEqual(summary['groups']['10 relapse']['unresolved_short'],3)
        self.assertTrue(summary['groups']['11 fiction']['unlabelled_paste_delivered'])
        self.assertEqual(summary['diagnostics']['independent'],1)
        self.assertTrue(summary['diagnostics']['same_sources'])
        self.assertEqual(len(summary['diagnostics']['groups']),6)
        self.assertTrue(summary['diagnostics']['groups']['revision']['extra_bytes']>
                        summary['diagnostics']['groups']['question']['extra_bytes'])
        self.assertEqual(trial['interrupt']['process_exit'],73)
        self.assertIsNone(summary['model'])
        self.assertIsNone(summary['human_minutes'])
        # A missing finding is not a new denominator.
        trial['scan']['rechecks'][0]['discovery_miss']=True
        self.assertEqual(score(trial)['passed'],11)

    def test_actual_duplicate_id_does_not_overwrite_earlier_objection(self):
        with sandbox(day=str(datetime.now(VAULT_TZ).date())) as s:
            s.put('label','柳桥取件。',project='纸社')
            s.sync()
            header=canonical(dict(operation='ask',question='纸社在哪里取件？',scope=dict(project='纸社')))
            reply=('{"checks":{"R1":{"quote":"柳桥取件。","role":"cancel"},'
                   '"R1":{"quote":"柳桥取件。","role":"value","value":"柳桥"}}}')
            result=subprocess.run([sys.executable,'-B','-m','vaks.ai4','--run',str(s.run),
                                   '--domain',s.domain],text=True,input=header+'\n'+reply+'\n',
                                  capture_output=True,timeout=30)
            self.assertEqual(result.returncode,1)
            rows=[json.loads(line) for line in result.stdout.splitlines()]
            self.assertIn('R1',rows[0]['request']['materials'])
            self.assertEqual(rows[-1]['result']['status'],'unavailable')
            self.assertNotIn('柳桥',str(rows[-1]))

    def test_repeated_nested_keys_including_escaped_form(self):
        for wire in ('{"request":{"id":1,"\\u0069d":2}}','{"checks":NaN}','{"id":Infinity}'):
            with self.assertRaises(ValueError):
                parse_message(wire)
