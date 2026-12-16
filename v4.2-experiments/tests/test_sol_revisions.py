import unittest

from lab.ai9_guard import alerts
from lab.sol_revisions import trace


class SolRevisionTraceTest(unittest.TestCase):
    def setUp(self):
        self.case = {
            'old': [
                dict(id='s1', title='原活动地点', text='活动原安排在北厅。'),
                dict(id='s2', title='活动形式', text='活动提供现场讲解。'),
            ],
            'new': [
                dict(id='s3', title='活动地点调整', text='活动改到南厅。',
                     supersedes='s1'),
            ],
        }

    def test_scope_metadata_preserves_historical_and_independent_cites(self):
        result = trace(self.case, {'page': '现用[s1]。历史[旧 s1]。保留[s2]。'})
        self.assertEqual(alerts(result['checks']), ['s1 s1 不在有效目录'])
        self.assertEqual({key: value['active'] for key, value in result['records'].items()},
                         {'s1': False, 's2': True, 's3': True})
        self.assertTrue(all(row['same_anchor'] for row in result['records'].values()))

    def test_existing_admission_drop_is_visible_without_fabricated_alert(self):
        self.case['new'][0]['text'] += '旧通知仍是项目的组织依据。'
        self.assertEqual(trace(self.case, {'page': '地点[s1]。'}),
                         dict(records={}, checks=[], blocked=True))


if __name__ == '__main__':
    unittest.main()
