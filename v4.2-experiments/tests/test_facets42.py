"""A genuine coreference or premise cannot be dismissed as another errand."""
from unittest import TestCase

from lab.scenario42 import sandbox, REVIEWER
from lab import operations42 as ops

SUBJECT='北榆运动社'
SCOPE=SUBJECT+'的普通会员'
DAILY='按当前服务说明核对所列对象和条件。'
CAVEAT='其他人另核。'


def register(s, predicate='可免费预约一号球场', restriction=CAVEAT, *, title='', reason=DAILY,
             aliases=None, extra='', topic='球场预约'):
    statement=SCOPE+predicate+'。'
    s.put('base',statement+restriction+extra,**({'title':title} if title else {}))
    s.sync()
    return s.approve('base',statement=statement,subject=SUBJECT,topic=topic,scope=SCOPE,
                     exceptions=restriction,reason=reason,aliases=aliases or [])


def charge(number='二'):
    return SUBJECT+'普通会员预约'+number+'号球场改为每小时收费。'


class SpecificReview(TestCase):
    def refuse(self,s,k,note,**meta):
        s.put('memo',note,**meta)
        s.sync()
        self.assertFalse(s.card(k)['valid'])
        self.assertNotIn('irrelevant',s.item(k)['next_actions'])
        with self.assertRaises(ValueError):
            s.sign(s.action(k,'irrelevant','已经核对无关。',citation=dict(doc_id='memo',line=4)))
        self.assertFalse(s.card(k)['valid'])

    def test_positive_comparison_requires_same_edition_and_actual_rule_line(self):
        with sandbox() as s:
            k=register(s)
            note=SUBJECT+'收费标准调整。\n普通会员预约二号球场改为每小时收费。'
            s.put('memo',note)
            s.sync()
            self.assertFalse(s.card(k)['valid'])
            audit=s.item(k)['exclusion']['distinctions']
            detail=next(iter(audit.values()))
            self.assertEqual(detail['issue'],'unit_booking')
            self.assertEqual([(x['line'],x['relation']) for x in detail['clauses']],[(5,'numbered_resource')])
            with self.assertRaises(ValueError):
                s.sign(s.action(k,'irrelevant','只核了标题。',citation=dict(doc_id='memo',line=4)))
            a=s.action(k,'irrelevant','已逐句核对二号球场单独计费，一号未变。',
                       citation=dict(doc_id='memo',line=5))
            preview=s.call('resolve',actions=[a])
            s.sign(a)
            self.assertTrue(s.card(k)['valid'])
            self.refuse(s,k,note+'\n一号球场执行相同标准。')
            with self.assertRaises(ValueError):
                s.call('resolve',actions=[a],token=preview['token'],reviewer=REVIEWER)

    def test_equivalent_resources_and_unknown_notation(self):
        for old,new in [('一','1'),('一','１'),('两','二'),('十二','1٢'),('十二','1۲'),('十二','１２'),
                        ('一','第一'),('一','甲'),('一','一、二')]:
            with self.subTest(new=new),sandbox() as s:
                self.refuse(s,register(s,'可免费预约'+old+'号球场'),charge(new))

    def test_relationships_outside_the_short_claim(self):
        for data in ('二号球场一旦收费，本项优惠即失效。','本优惠仅在二号球场不收费时有效。',
                     '一号球场又名二号球场。','编号 2 和首场使用同一价格。','周一参考邻场决定是否免费。'):
            for field in ('restriction','title','reason','extra'):
                with self.subTest(data=data,field=field),sandbox() as s:
                    self.refuse(s,register(s,**{field:data}),charge())
        with sandbox() as s:
            self.refuse(s,register(s,aliases=['二号球场']),charge())

    def test_full_obligation_and_implicit_trigger(self):
        for restriction in ('全社任一业务开始收押金，试骑预约即关闭。','本社任何业务均不收押金时，试骑才可预约。',
                            '存包一旦收押金，试骑预约即关闭。','押金制度覆盖各项权益。'):
            for field in ('restriction','title','reason'):
                with self.subTest(field=field,restriction=restriction),sandbox() as s:
                    k=register(s,'可预约试骑',topic='试骑预约',aliases=['榆动社'],**{field:restriction})
                    self.refuse(s,k,'榆动社普通会员寄存背包须交押金。')
        for condition,change in [('换灯后本项权益终止。','更换了照明灯。'),
                                 ('换灯后本项权益终止。','更换了灯泡。'),
                                 ('换锁后本项权益终止。','更换了门锁。\n门卫把旧钥匙放在前台。')]:
            for field in ('restriction','title'):
                with self.subTest(change=change,field=field),sandbox() as s:
                    k=register(s,'可预约参观',topic='参观预约',**{field:condition})
                    self.refuse(s,k,SUBJECT+change)

    def test_ordinary_appointments_and_deposits_do_not_cancel_each_other(self):
        for case in (p for p in ops.PAIRS if p['code'] in ('A1','A2','A3','A4','B2','B3','C3')):
            with self.subTest(code=case['code']):
                good=ops.trial(sandbox,case,'keep','resolve')
                bad=ops.trial(sandbox,case,'stop','resolve')
                self.assertTrue(good['signed'] and good['after']['accurate'])
                self.assertFalse(bad['signed'] or bad['after']['valid'] or bad['after']['exposed'])

    def test_nominal_approval_never_licenses_a_partial_read(self):
        for x in (charge()+'原一号场的免费政策也取消了。',charge()+'（同时调整原场地）',
                  SUBJECT+'普通会员预约二号球场改为每小时收费，实行同价。',
                  SUBJECT+'普通会员寄存背包须交押金。预约也一样。'):
            with self.subTest(x=x),sandbox() as s:
                self.refuse(s,register(s),x)
        for title in ('一号场停止预约','按此标准全部场地同时执行','本周开始取消免费使用'):
            with self.subTest(title=title),sandbox() as s:
                self.refuse(s,register(s),charge(),title=title)

    def test_incidental_activity_may_be_the_end_of_eligibility(self):
        subject='霜亭音乐社'
        scope=subject+'的普通会员'
        claim=scope+'可预约试听。'
        event=subject+'学员演唱了一首歌曲。'
        for exception in ('唱完第一支歌即停止预约。','首曲结束后本项优惠失效。','换场时停止预约。',
                          '今日凡有人唱完一支歌便停止预约。','自首曲唱毕起停止预约。','首曲开唱起预约结束。'):
            with self.subTest(exception=exception),sandbox() as s:
                s.put('base',claim+exception)
                s.sync()
                k=s.approve('base',subject=subject,scope=scope,statement=claim,aliases=[],
                            topic='试听预约',reason='依据原文。',exceptions=exception)
                self.refuse(s,k,event)
                result=s.ask(scope+'可预约试听吗？',subject=subject,topic='试听预约',scope=scope)
                self.assertNotIn('statement',result['knowledge'])
