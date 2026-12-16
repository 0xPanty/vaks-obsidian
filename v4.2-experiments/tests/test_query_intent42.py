"""Invented minimal pairs. A successful lookup is still only a review packet."""
from unittest import TestCase
from unittest.mock import patch

from lab.scenario42 import sandbox, SUBJECT, ROOT, SCOPE
from vaks.notebook import _mismatch
from vaks.trace import _rank


def decision(statement, **fields):
    return dict(subject='青泉书社', topic='活动细则', scope='本场活动',
                statement=statement, reason='已核对公告。', exceptions='无') | fields


class Wording(TestCase):
    def compare(self, d, yes, no):
        for expectation, examples in [(True, yes), (False, no)]:
            for text in examples:
                q = d['subject'] + text + '？'
                with self.subTest(statement=d['statement'], question=q):
                    reason = _mismatch(d, q)
                    self.assertEqual(not reason, expectation, reason or 'unsafely matched')

    def test_timing_paraphrase_needs_matching_action_and_endpoint(self):
        self.compare(decision('北馆新书在十七点停止收件。', topic='新书收件时间'),
                     ['北馆新书在几点停止收件', '北馆新书什么时候停止收件',
                      '北馆新书几点截止收件', '北馆新书收件最晚到几点',
                      '北馆新书收件到什么时候', '北馆新书何时截止'],
                     ['北馆新书几点开始收件', '北馆新书几点领取', '北馆新书可以进场吗',
                      '北馆新书要付钱吗', '北馆新书可以申请免费吗', ''])

    def test_duration_question_keeps_anchor_and_direction(self):
        self.compare(decision('普通学员须在回执后3天内申诉。'),
                     ['普通学员在回执后几天内申诉', '普通学员在回执后3天内申诉',
                      '普通学员几天内申诉'],
                     ['普通学员在回执后3天后申诉', '普通学员在回执前几天内申诉',
                      '普通学员在回执后几周内申诉', '普通学员在回执后几工作日内申诉',
                      '普通学员在回执后4天内申诉', '普通学员过几天申诉',
                      '普通学员从今天起几天内申诉', '普通学员近几天内申诉',
                      '普通学员上几天内申诉'])
        self.compare(decision('普通学员须提前3天报名。'),
                     ['普通学员须提前几天报名', '普通学员报名要提前几天'],
                     ['普通学员须提前几周报名', '普通学员后几天报名', '普通学员前几天报名'])

    def test_phrase_rewrite_does_not_erase_missing_or_extra_qualifiers(self):
        d = decision('第二组在十点结束报名。', exceptions='特邀来宾除外。')
        self.compare(d, ['第二组什么时候结束报名'],
                     ['什么时候结束报名', '第三组什么时候结束报名', '第二组明年什么时候结束报名',
                      '第二组特邀来宾什么时候结束报名', '第二组什么时候不再报名',
                      '第二组上个月什么时候结束报名', '第二组哪天结束报名'])
        self.assertTrue(_mismatch(d, '新青泉书社第二组什么时候结束报名'))
        self.assertTrue(_mismatch(d, '第二组什么时候结束报名'))

    def test_count_and_location_do_not_migrate_between_clauses(self):
        self.compare(decision('北馆可带2人，南馆可带3人。'),
                     ['北馆可带两人吗', '南馆可带3人吗', '北馆可带2人，南馆可带3人吗'],
                     ['北馆可带三人吗', '南馆可带2人吗', '北馆可带3人，南馆可带2人吗'])
        self.compare(decision('普通学员在1号楼上课，助教在2号楼上课。'),
                     ['普通学员在1号楼上课吗'], ['普通学员在2号楼上课吗', '助教在1号楼上课吗'])

    def test_people_documents_and_duties_do_not_migrate(self):
        self.compare(decision('普通读者凭纸卡借书，教师凭证件借阅材料。'),
                     ['普通读者凭纸卡借书吗', '教师凭证件借阅材料吗'],
                     ['普通读者凭证件借阅材料吗', '教师凭纸卡借书吗'])
        self.compare(decision('普通学员需交材料，助教学员可免交材料。'),
                     ['普通学员要交材料吗', '助教学员可免交材料吗'],
                     ['普通学员可免交材料吗', '普通学员不用交材料吗'])

    def test_and_or_bound_to_own_clause(self):
        self.compare(decision('持蓝卡或绿卡均可报名，抽签和交费后参加。'),
                     ['抽签和交费后参加吗', '持蓝卡或绿卡均可报名吗'],
                     ['抽签或交费就可参加吗', '持蓝卡和绿卡才可报名吗'])

    def test_role_and_route_reversal_with_identical_words(self):
        self.compare(decision('导师带领学员参加观察。'),
                     ['导师带领学员参加观察吗'], ['学员带领导师参加观察吗'])
        self.compare(decision('学员从前门到后门。'),
                     ['学员从前门到后门吗'],
                     ['学员从后门到前门吗', '学员从后门去前门吗', '学员从后门，到前门吗',
                      '学员从后门到 前门吗'])
        self.compare(decision('学员从图书馆到体育馆。'),
                     ['学员从图书馆到体育馆吗'], ['学员从体育馆到图书馆吗'])

    def test_punctuation_cannot_separate_a_person_from_a_condition(self):
        self.compare(decision('北馆带2人，南馆带3人。'),
                     ['北馆，带2人吗', '南馆带3人，北馆带2人吗'],
                     ['北馆，带3人吗', '北馆呢，带3人吗', '北馆带，3人吗'])
        self.compare(decision('北馆带2人和南馆带3人。'),
                     ['北馆带2人和南馆带3人吗'],
                     ['北馆带3人吗', '北馆带3人和南馆带2人吗'])
        self.compare(decision('教师可凭纸卡进场，学员不用带纸卡。'),
                     ['学员，不用带纸卡吗'], ['教师，不用带纸卡吗'])

    def test_single_character_action_and_opposite_duty(self):
        self.compare(decision('普通读者凭纸卡借书。'),
                     ['普通读者凭纸卡借书吗'],
                     ['普通读者交纸卡吗', '普通读者领纸卡吗', '普通读者可以进吗'])
        self.compare(decision('新书免交材料。'),
                     ['新书要交材料吗', '新书要提交材料吗', '新书不用交材料吗'],
                     ['新书必须交材料吗', '新书领取材料吗'])
        self.compare(decision('新书在十七点停止收件。'),
                     ['新书几点停止收件'], ['新书几次收件', '新书十七点后停止收件吗'])

    def test_scope_or_rationale_never_proves_extra_conditions(self):
        d = decision('志愿者可在八点登记。', reason='嘉宾可以提前报名。',
                     topic='登记时间', exceptions='结伴出席须另核。')
        self.compare(d, ['志愿者什么时候登记'], ['嘉宾什么时候提前报名', '志愿者结伴出席可以吗',
                                                  '志愿者什么时候付费', '志愿者什么时候领取'])

    def test_question_particles_and_units_do_not_change_the_condition(self):
        self.compare(decision('每名学员可领3张票。'),
                     ['每名学员可领几张票', '每名学员能领取几张票', '每名学员可领多少张票'],
                     ['每名学员能领取几份票', '每名学员可领几次票', '每名学员可领4张票吗'])
        self.compare(decision('读者须在服务台登记。'),
                     ['请教一下读者在哪里登记', '读者需不需要在服务台登记',
                      '麻烦帮我确认读者在哪里登记', '讀者用不用在服務台登記'],
                     ['读者不用在服务台登记吗', '请教一下读者在哪里缴费', '呢', '请问一下'])
        self.compare(decision('报名后5个工作日内提交表格。'),
                     ['报名后几个工作日内提交表格', '报名后5个工作日内提交表格吗'],
                     ['报名后几个自然日内提交表格', '报名后几天内提交表格',
                      '报名后几个月内提交表格', '报名后5个工作日后提交表格吗'])

    def test_words_from_question_are_never_filled_with_stored_numbers(self):
        from vaks.query_intent import review_wording
        d = decision('开演前15分钟入场。')
        comparison = review_wording(d, '青泉书社开演前几分钟入场？')
        self.assertIn('开演前多少分钟', comparison)
        self.assertNotIn('15', comparison)
        self.assertIsNone(review_wording(d, '青泉书社开演后几分钟入场？'))
        self.assertIsNone(review_wording(d, '青泉书社开演前几天入场？'))

    def test_comparison_and_population_changes_are_not_question_forms(self):
        self.compare(decision('北馆最多带2人。'),
                     ['北馆最多带几个人', '北馆最多带2人吗'],
                     ['北馆至少带2人吗', '北馆带2人以上吗', '北馆最少可以带2人吗',
                      '北馆带>2人吗', '北馆带-2人吗', '北馆带≥2人吗'])
        self.compare(decision('北馆只限正式学员入场。'),
                     ['北馆正式学员可以入场吗'], ['北馆所有学员都能入场吗'])

    def test_ambiguous_multiple_rules_must_not_be_completed_by_guessing(self):
        self.compare(decision('普通学员每人可领2张，导师每人可领3张。'),
                     ['普通学员每人能领几张', '导师每人可领几张'],
                     ['每人可领几张', '每人可领多少张', '导师每人可领两张吗'])
        self.compare(decision('普通学员每人可领2张，导师每人可领3份。'),
                     ['普通学员每人可领多少张', '导师每人可领多少份'],
                     ['普通学员每人可领多少份', '导师每人可领多少张'])

    def test_named_condition_cannot_be_replaced_by_an_alias(self):
        d = decision('北馆普通学员在十点结束登记。', aliases=['青泉社'])
        for name in ['青泉社', '新青泉社', '青泉社分部', '新青泉书社', '青泉书社分校']:
            self.assertTrue(_mismatch(d, name+'普通学员何时截止'))
        self.assertFalse(_mismatch(d, '青泉书社普通学员何时截止'))


class ReviewPath(TestCase):
    def test_original_question_and_sources_survive_rephrasing(self):
        with sandbox() as s:
            key = s.start()
            q = SUBJECT+'的北馆普通展板什么时候停止收件？'
            p = s.ask(q)
            self.assertEqual(p['knowledge'].get('id'), key)
            self.assertFalse(p['knowledge']['applicability_checked'])
            self.assertFalse(p['diagnosis']['authorizes_use'])
            self.assertEqual(p['hits'][0]['text'], ROOT)
            self.assertEqual(p['hits'][0]['origin'], 'reviewed_evidence')
            for kw in [dict(scope='其他批次'), dict(mode='history'), dict(mode='quote'),
                       dict(strategy='off'), dict(budget=1)]:
                with self.subTest(kw=kw):
                    self.assertNotIn('statement', s.ask(q, **kw)['knowledge'])
            s.put('change', SUBJECT+'的北馆普通展板临时改在十六点停止收件。')
            s.sync()
            self.assertNotIn('statement', s.ask(q)['knowledge'])
            self.assertFalse(s.call('trace', target=key)['usable_now'])

    def test_wrong_action_diagnostic_and_plain_documents(self):
        with sandbox() as s:
            s.start()
            p = s.ask(SUBJECT+'的北馆普通展板要付钱吗？')
            self.assertNotIn('statement', p['knowledge'])
            self.assertEqual(p['diagnosis']['code'], 'action_mismatch')
            self.assertFalse(p['diagnosis']['authorizes_use'])
            self.assertTrue(any(h['text']==ROOT for h in p['hits']))

    def test_history_tie_break_never_opens_or_widens(self):
        with sandbox() as s:
            s.put('base', ROOT)
            s.put('other', SUBJECT+'的北馆普通展板在十七点开始发放。')
            s.sync()
            first = s.approve()
            other = s.approve('other', topic='北馆发放时间',
                              statement=SUBJECT+'的北馆普通展板在十七点开始发放。')
            result = s.call('trace', question=SUBJECT+'何时截止？')
            self.assertEqual([r['id'] for r in result['items']], [first, other])
            self.assertTrue(all('historical' not in r and 'statement' not in r for r in result['items']))
            self.assertFalse(result['usable_now'] or result['applicability_checked'])
            self.assertEqual(s.call('trace', question=SUBJECT+'何时截止？', topic='北馆发放时间')['total'], 1)
            self.assertFalse(s.call('trace', question='何时截止？')['items'])
            self.assertEqual(s.call('trace', question=SUBJECT+'北馆发放时间何时截止？')['items'][0]['id'], other)
            self.assertEqual(result['items'][0]['scope'], SCOPE)

    def test_matching_word_not_enough_to_add_a_history_result(self):
        d = decision('本馆在十五点停止收件。', topic='交件')
        self.assertIsNone(_rank(d, '何时截止', None, None))
        self.assertIsNone(_rank(d, '青泉书社何时截止', '其他主体', None))
        self.assertIsNone(_rank(d, '青泉书社何时截止', None, '其他事项'))

    def test_tie_break_needs_one_coherent_event_and_unmodified_name(self):
        from vaks.query_intent import history_hint
        a = decision('北馆普通学员在十点结束登记。', topic='甲项', aliases=['青泉社'])
        b = decision('北馆普通学员在十点开始登记。', topic='乙项', aliases=['青泉社'])
        for name in ('青泉书社', '青泉社'):
            q = name+'什么时候截止'
            with patch('vaks.query_intent.history_hint', return_value=0):
                original = [_rank(d, q, None, None)[0] for d in (a,b)]
            self.assertEqual(*original)
            adjusted = [_rank(d, q, None, None)[0] for d in (a,b)]
            self.assertGreater(*adjusted)
            self.assertEqual([v//100 for v in original], [v//100 for v in adjusted])
        for q in ('新青泉社何时截止', '青泉社分部何时截止', '青泉书社分校何时截止',
                  '青泉书社什么时候领取', '青泉书社什么时候开始登记'):
            self.assertEqual(history_hint(a,q), 0, q)
        d = decision('十点结束登记，下午开始领取。')
        self.assertEqual(history_hint(d,'青泉书社什么时候结束领取'), 0)
