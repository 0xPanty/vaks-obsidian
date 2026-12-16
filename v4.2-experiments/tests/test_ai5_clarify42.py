from unittest import TestCase
from vaks.clarify42 import explain


class ExplainTests(TestCase):
    def test_only_missing_explanation_never_rewrites_existing_decisions(self):
        raw = dict(reason='核过。',actions=[dict(action='new',idea='试行。'),dict(action='keep',delta='不改。')])
        def supply(k,d):
            self.assertEqual((k,d['missing']),('explain',[1]))
            return dict(deltas=['新增试行规定。'])
        updated = explain(supply,dict(originals=[]),raw,available=True)
        self.assertNotIn('delta',raw['actions'][0])
        self.assertEqual(updated['actions'][0]['delta'],'新增试行规定。')
        self.assertEqual(updated['actions'][1],raw['actions'][1])
        self.assertEqual(explain(None,{},raw,available=False),raw)
        self.assertEqual(explain(None,{},updated,available=True),updated)

    def test_malformed_or_extra_repair_field_is_not_a_completed_action(self):
        for result in (dict(deltas=[]),dict(deltas=['']),dict(deltas=['有。'],idea='改写。')):
            with self.assertRaises(ValueError):
                explain(lambda *_:result,dict(originals=[]),
                        dict(reason='核过。',actions=[dict(action='new')]),available=True)
