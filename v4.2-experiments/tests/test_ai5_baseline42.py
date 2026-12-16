"""Public AI4 controls stay fixed even when AI5 is enabled elsewhere."""
import unittest

from lab.ai5_baseline import probe


class Controls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.run4 = probe()

    def test_same_source_amended_but_not_opened(self):
        c = self.run4['collision']
        self.assertEqual(c['before'], [['proposed'], ['revised']])
        self.assertEqual(c['changed'], c['eligible'])
        self.assertEqual(c['raw_links'], 1)
        self.assertIn('报名', c['raw'][0]['idea'])
        self.assertEqual((c['opening'], c['actions']), ('finished', ['revised']))
        self.assertNotIn('discover', c['calls'])
        self.assertNotIn('报名', str(c['visible']))

    def test_scopes_do_not_have_the_same_filter(self):
        for key in ('unpartitioned', 'question'):
            self.assertEqual(self.run4[key], dict(progress=[], raw='complete', kinds=['question']))

    def test_ceiling_verifies_actual_delivery(self):
        checks = self.run4['limits']
        self.assertEqual([checks[k]['delivered'] for k in ('1x640','8x4')], [1, 8])
        for k in ('1x641', '9x4'):
            self.assertIn('未能完整送读', checks[k]['blocked'])
