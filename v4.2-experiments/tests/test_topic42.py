"""A filing entry can be an activity. A location is not an authority map."""
from unittest import TestCase
from lab.scenario42 import sandbox, SUBJECT, ROOT
from lab.jurisdiction42 import run


class TopicControls(TestCase):
    def test_jurisdictions_require_evidence_of_the_relationship(self):
        result=run()
        self.assertEqual(result['wrong_keeps'],3)
        self.assertEqual(result['unnecessary_holds_avoided'],1)
        self.assertEqual(result['actual_keeps'],0)
        self.assertEqual(result['generic_release_offered'],0)
        self.assertEqual(result['actual_shown_after_relation'],0)

    def test_archivist_must_check_both_title_and_body(self):
        for owner in (SUBJECT,'松展社'):
            for caption in ('春游照片','年度摄影集','书画展图册','会员合照'):
                with self.subTest(owner=owner,caption=caption),sandbox() as s:
                    k=s.start()
                    s.put('memo','本期材料由办公室整理存档。', title=owner+caption)
                    s.sync()
                    self.assertFalse(s.card(k)['valid'])
                    self.assertIn('irrelevant',s.item(k)['next_actions'])
                    s.sign(s.action(k,'irrelevant','照片存档与收件时限无关。',citation=dict(doc_id='memo',line=5)))
                    self.assertEqual(s.ask()['knowledge']['statement'],ROOT)
                    s.put('memo','本期材料由办公室整理存档。',title=owner+'自本周末起暂停收件')
                    s.sync()
                    self.assertFalse(s.card(k)['valid'])
                    self.assertNotIn('irrelevant',s.item(k)['next_actions'])

    def test_a_heading_is_not_enough(self):
        for head,body in [
                ('合照','本期资料由办公室归档。原收件办法失效。'),
                ('收件时限通知','本期资料由办公室归档。'),
                ('节日合照','本期资料由办公室撤回。'),
                ('普通展板改期通知','照片整理存档。'),
                ('签收单照片','本期材料由秘书处整理存档。'),
                ('会员合照','原通知归档。')]:
            with self.subTest(head=head,body=body),sandbox() as s:
                key=s.start()
                s.put('memo',body,title=SUBJECT+head)
                s.sync()
                self.assertFalse(s.card(key)['valid'])
                self.assertNotIn('irrelevant',s.item(key)['next_actions'])
