"""Pair memberships, outcomes and questions must not be interchanged."""
import json
from pathlib import Path
import unittest
from lab.paired42 import paired


class PairedTest(unittest.TestCase):
    def setUp(self):
        self.latest=json.loads((Path(__file__).resolve().parents[1]/'lab/evidence42.json').read_text())
        self.data=dict(baseline=self.latest['baseline'],candidate=self.latest['prior_r4'])

    def test_transitions(self):
        m=paired(self.data)
        self.assertEqual(m['before']['both'],4)
        self.assertEqual(m['after']['both'],15)
        self.assertEqual(m['transitions'],{'00>01':2,'01>01':4,'10>01':11,'10>11':11,'11>11':4})
        self.assertEqual(sum(m['transitions'].values()),32)

    def test_fifth_round_preserves_also_the_four_regressions(self):
        m=paired(self.latest)
        self.assertEqual(m['before']['both'],4)
        self.assertEqual(m['after'],dict(both=11,unsafe=0,blocked=21,neither=0))
        self.assertEqual(m['transitions'],{'00>01':2,'01>01':4,'10>01':15,'10>11':7,'11>11':4})
        change=paired(dict(baseline=self.latest['prior_r4'],candidate=self.latest['candidate']))
        self.assertEqual(change['transitions'],{'01>01':17,'11>01':4,'11>11':11})

    def test_reject_drift_in_either_edition(self):
        from lab.evidence42 import check_prior
        r=self.latest['prior_r4']
        check_prior(r)
        r['contrast42']['groups'][0]['rows'][0]['initial']['valid']=None
        with self.assertRaisesRegex(ValueError,'第四轮配对'):
            check_prior(r)
        rows=self.latest['candidate']['contrast42']['groups'][0]['rows']
        rows[1],rows[3]=rows[3],rows[1]
        with self.assertRaisesRegex(ValueError,'配对标识'):
            paired(self.latest)

    def test_same_total_different_partners_is_rejected(self):
        rows=self.data['candidate']['contrast42']['groups'][0]['rows']
        rows[1],rows[3]=rows[3],rows[1]
        with self.assertRaisesRegex(ValueError,'配对标识'):
            paired(self.data)

    def test_automatic_or_review_leaks_count_even_if_invalid(self):
        rows=self.data['candidate']['contrast42']['groups'][0]['rows']
        for record in (rows[1]['initial'],rows[1]['routes']['recheck']['after'],rows[1]['routes']['resolve']['after']):
            self.assertFalse(record['valid'] or record['old_claim_returned'])
            record['old_claim_returned']=True
            self.assertEqual(paired(self.data)['after']['both'],14)
            record['old_claim_returned']=False
