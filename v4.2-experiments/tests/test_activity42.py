"""Synthetic probes pair a complete description with a change in entitlement."""
from unittest import TestCase

from lab.scenario42 import sandbox, SUBJECT, ROOT


class Descriptions(TestCase):
    def test_log_entries_and_concrete_activities_do_not_swallow_a_new_rule(self):
        for text in ('摄影组分享了几张照片。','职工合影已归档。','办公室换了海报。大厅挂了蓝色灯笼。',
                     'The team printed new posters.', 'We photographed the garden.',
                     '校刊封面用了淡蓝色。','合唱团在礼堂排练了新曲。',
                     '春游合照已存档。','读书会的成员拍了合照。',
                     '工作人员整理了旧相片。','会场的挂画已经装框。'):
            with self.subTest(text=text),sandbox() as s:
                k=s.start()
                s.put('activity',text)
                s.sync()
                self.assertTrue(s.card(k)['valid'])
                s.put('activity',text+'其他展件需要盖章才能受理。')
                s.sync()
                self.assertFalse(s.card(k)['valid'])
                self.assertNotIn('irrelevant',s.item(k)['next_actions'])

    def test_operating_rule_must_not_be_read_as_a_past_event(self):
        for text in ('职工合影后才可以入馆。','现凭纪念合照领取门票。',
                     '合唱团取消排练。','新海报取代上一版通知。',
                     'We printed new posters. All tickets are void.',
                     '合照作出入凭证。','办公室换了海报，原时限不再适用。',
                     '讲座报名必须提交照片。','北馆收件一律先到工作室拍照。',
                     '只有工作人员可以印制海报。','相片归档前不予放行。'):
            with self.subTest(text=text),sandbox() as s:
                k=s.start()
                s.put('activity',text)
                s.sync()
                self.assertFalse(s.card(k)['valid'])
                self.assertNotIn('irrelevant',s.item(k)['next_actions'])

    def test_activity_relevant_to_the_old_rule_requires_review(self):
        for requirement in ('每张入场券必须附纪念合照。','每次排练结束后停止入场。',
                            '当天海报批复后才能入场。','资料归档是登记前提。'):
            with self.subTest(requirement=requirement),sandbox() as s:
                s.put('base',ROOT+'\n'+requirement)
                s.sync()
                k=s.approve()
                s.put('activity','职工合照已存档。')
                s.sync()
                self.assertFalse(s.card(k)['valid'])
                self.assertNotIn('irrelevant',s.item(k)['next_actions'])

    def test_human_must_check_the_body_and_scope_not_only_the_actor(self):
        for text in ('周末摄影小组在公园采风。','办公室清理了文件柜。',
                     '后勤组盘点食堂餐具。','园艺组给花坛浇水。','员工读书会在会议室举行。'):
            with self.subTest(text=text),sandbox() as s:
                k=s.start()
                s.put('memo',SUBJECT+text)
                s.sync()
                self.assertFalse(s.card(k)['valid'])
                self.assertIn('irrelevant',s.item(k)['next_actions'])
                action=s.action(k,'irrelevant','逐项确认活动安排不涉及展板办理。',
                                citation=dict(doc_id='memo',line=4))
                s.sign(action)
                self.assertTrue(s.card(k)['valid'])
                s.put('memo',SUBJECT+text+'收件需要留下联系方式。')
                s.sync()
                self.assertFalse(s.card(k)['valid'])
                self.assertNotIn('irrelevant',s.item(k)['next_actions'])
