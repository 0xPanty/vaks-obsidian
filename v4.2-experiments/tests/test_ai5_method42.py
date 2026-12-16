from contextlib import redirect_stdout
import io
from unittest import TestCase
from unittest.mock import patch

from lab.ai5_method import train, transfer
from lab.ai5_method_targets import CASES
from lab.ai5_run import project
from tests.test_ai5_layers42 import Fixture


class LearningControls(TestCase):
    def test_real_journal_failure_feedback_transfer_and_controls(self):
        reader = Fixture()
        with project() as s,patch('lab.ai5_method.freeze'),redirect_stdout(io.StringIO()):
            trained = train(s,reader)
            self.assertTrue(trained['feedback_bound'] and trained['useful_screen'])
            self.assertEqual(trained['version_status'][0]['status'],'active')
            self.assertEqual(trained['version_status'][1]['status'],'superseded')
            for key,(name,docs,task) in CASES.items():
                out = transfer(s,key,name,docs,task,trained['method'],reader)
                self.assertTrue(out['equal_packets'])
                self.assertEqual(len(out['groups']),3)
                self.assertTrue(out['new_subject_hits'])
                for r in reader.requests[-3:]:
                    self.assertEqual([p['text'] for p in r['originals']],[n.text for n in docs])
                    self.assertNotIn('绒树社',str(r))
