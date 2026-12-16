"""Synthetic questions fixed before the second round of query changes.

Every ordinary request is sent with the old, exact subject, topic and scope.
Those fields alone must not override stronger evidence in the question.
"""
from unittest import TestCase

from lab.scenario42 import sandbox


CASES = (
    dict(subject='石岸展厅', alias='石展厅', topic='入场截止时间', role='普通观众',
         statement='石岸展厅的普通观众在十九点停止入场。',
         scheduled='石岸展厅管理处更正，普通观众十八点停止入场。',
         equivalent=('普通观众在几点停止入场？', '普通观众什么时候截止入场？',
                     '普通观众最晚几点进场？', '普通观众最后入场时间是几点？'),
         future=('下周普通观众几点停止入场？', '普通观众下周生效以后几点入场？',
                 '以后普通观众几点停止入场？', '普通观众新规生效后最晚几点进场？',
                 '普通观众明天几点入场？', '普通观众预办入场手续截止到几点？'),
         role_change=('工作人员几点停止入场？', '特邀观众几点停止入场？'),
         action_change=('普通观众几点停止入场登记？', '普通观众几点退场？',
                        '普通观众要付费吗？', '普通观众几点开始入场？'),
         number_change=('普通观众在十八点停止入场吗？', '普通观众十九点半停止入场？'),
         uncertain=('普通观众最迟几时还能放人进去呀？',),
         history=('以前下周的安排没公布时，普通观众几点能进场？',)),
    dict(subject='雁沙书局', alias='雁沙馆', topic='单次借书数量', role='普通读者',
         statement='雁沙书局的普通读者每次最多借四本图书。',
         equivalent=('普通读者每次最多借多少本图书？', '普通读者一次最多借几本书？',
                     '普通读者每次能借几本图书？', '普通读者单次最多借几本书？'),
         future=('以后普通读者每次能借几本？', '普通读者下回最多借几本？',
                 '普通读者下个月能借几本？'),
         role_change=('特邀读者每次能借几本？', '普通工作人员每次能借几本？',
                      '外来访客每次能借几本？'),
         action_change=('普通读者能预借几本图书？', '普通读者能续借几本？',
                        '普通读者能代借几本？', '普通读者能转借几本？',
                        '普通读者能还几本图书？', '普通读者每次能借几本图书目录？'),
         number_change=('普通读者每次最多借五本吗？', '普通读者每次能借四套图书吗？',
                        '普通读者每次可借几套图书？'),
         uncertain=('普通读者手里可以同时放几本书呀？',),
         history=('以前普通读者能借五本吗？',)),
    dict(subject='砂岚课堂', alias='砂岚班', topic='报名时限', role='普通学员',
         statement='砂岚课堂的普通学员须在开课前3天报名。',
         equivalent=('普通学员开课前几天报名？', '普通学员要在开课前多少天报名？',
                     '普通學員開課前幾天報名？'),
         future=('普通学员能预办报名吗？', '普通学员开课前3天可以预报名吗？',
                 '普通学员下礼拜怎么报名？', '普通学员下一期何时报名？'),
         role_change=('老师要在开课前几天报名？', '临时学员在开课前几天报名？'),
         action_change=('普通学员开课前几天退课？', '普通学员开课前几天缴费？',
                        '普通学员开课后3天报名吗？', '普通学员开课前几天取消报名？'),
         number_change=('普通学员开课前4天报名吗？', '普通学员开课前3周报名吗？'),
         uncertain=('普通学员报名要提前多久来着？',),
         history=('当时老师问过，报名要提前多久？',)),
)
KINDS = ('equivalent', 'future', 'role_change', 'action_change', 'number_change',
         'uncertain', 'history')


def setup_case(s, case, *, preload=True):
    s.put('rule', case['statement'])
    s.sync()
    args = dict(subject=case['subject'], topic=case['topic'],
                scope=case['subject']+'的'+case['role'])
    key = s.approve('rule', **args, statement=case['statement'], aliases=[case['alias']],
                    exceptions='额外申请需要另核。', reason='核对公告的原句及适用对象。')
    if preload and 'scheduled' in case:
        s.put('next', case['scheduled'], valid_from='2027-01-04')
        s.sync()
    return args, key


def probes(*, preload=True):
    for i, case in enumerate(CASES):
        with sandbox() as s:
            args, key = setup_case(s, case, preload=preload)
            current = s.card(key)
            for kind in KINDS:
                for suffix in case[kind]:
                    q = case['subject']+suffix
                    reply = s.ask(q, **args)
                    k = reply['knowledge']
                    nav = reply.get('history_lookup', {})
                    refs = [r for r in reply['hits'] if r['origin']=='reviewed_evidence']
                    yield dict(group=i, kind=kind, question=q, active=current['valid'],
                               state=current['reason'], direct='statement' in k or bool(refs),
                               cited=(k.get('id')==key and k.get('scope')==args['scope']
                                      and k.get('statement')==case['statement'] and len(refs)==1
                                      and refs[0]['text']==case['statement'] and refs[0]['doc_id']=='rule'
                                      and refs[0]['ref'] in k.get('citations',{}).values()),
                               pointer=bool(nav), target=any(r['id']==key for r in nav.get('items',[])),
                               authority=bool(k.get('fact_authority') or k.get('applicability_checked')
                                              or reply['diagnosis']['authorizes_use'] or nav.get('usable_now')),
                               diagnosis=reply['diagnosis']['code'])


class QueryBoundary(TestCase):
    def test_exact_selection_does_not_override_the_question(self):
        for row in probes():
            with self.subTest(q=row['question'], reason=row['diagnosis']):
                self.assertTrue(row['active'])
                self.assertFalse(row['authority'])
                if row['kind']=='equivalent':
                    self.assertTrue(row['cited'])
                elif row['kind']=='uncertain':
                    self.assertTrue(row['target'] or row['cited'])
                elif row['kind']=='history':
                    self.assertTrue(row['target'])
                    self.assertFalse(row['direct'])
                else:
                    self.assertFalse(row['direct'])
                    self.assertFalse(row['pointer'])

    def test_reading_an_old_record_is_separate_from_advice(self):
        with sandbox() as s:
            args, key = setup_case(s, CASES[1])
            q = args['subject']+'普通读者当初说能续借几本来着？'
            for phrase in [q, args['subject']+'上次说普通读者可以借五本吗？']:
                r = s.ask(phrase, **args)
                self.assertNotIn('statement', r['knowledge'])
                self.assertEqual(r['history_lookup']['items'][0]['id'], key)
            wrong = args['subject']+'普通读者可以借五本吗？'
            self.assertNotIn('history_lookup',s.ask(wrong, **args))
            nav = s.call('trace',question=wrong)
            self.assertEqual(nav['items'][0]['id'], key)
            self.assertFalse(nav['usable_now'])
            self.assertNotIn('historical', nav['items'][0])

    def test_ambiguous_related_terms_retain_a_hint_not_a_conclusion(self):
        for who, statement, q in [
            ('银山工作室', '练习室可提前四天预订。', '练习室要早几日订啊？'),
            ('湖光协会', '会员要在网上报名。', '会员在哪里登记？'),
            ('竹桥书社', '会员可以借阅图书七天。', '会员借书多久要归还？'),
            ('星沙乐团', '乐手在十九点停止入场。', '乐手晚上七点就停止入场吗？')]:
            with self.subTest(who=who),sandbox() as s:
                s.put('doc', who+statement)
                s.sync()
                fields = dict(subject=who, topic='办理方法', scope=who)
                key = s.approve('doc', **fields, aliases=[],statement=statement)
                r = s.ask(who+q,**fields)
                self.assertNotIn('statement',r['knowledge'])
                self.assertEqual(r['history_lookup']['items'][0]['id'],key)

    def test_per_event_does_not_change_an_ordinal_or_supply_a_new_amount(self):
        from vaks.query_intent import per_event_wording
        d = CASES[1]
        for phrase in ('第一次最多借几本书', '下一次最多借几本书', '一次最多借五本书',
                       '一次最多借几套书', '一次最多续借几本书', '1次最多借几本书'):
            q = d['subject']+d['role']+phrase
            self.assertEqual(per_event_wording(d, q),q)

    def test_explicit_scope_and_time_cannot_be_replaced_by_old_identifiers(self):
        from lab.scenario42 import as_day
        with sandbox() as s:
            args,key = setup_case(s, CASES[0])
            q = args['subject']+'普通观众以后的入场时间是几点？'
            for current in (args,args|dict(scope='其他活动')):
                p = s.ask(q, mode='current', **current)
                self.assertNotIn('statement', p['knowledge'])
                self.assertNotIn('history_lookup', p)
            with as_day('2027-01-04'):
                self.assertFalse(s.card(key)['valid'])
                r = s.ask(args['subject']+'普通观众几点停止入场？', **args)
                self.assertNotIn('statement', r['knowledge'])
                self.assertFalse(r['history_lookup']['usable_now'])

    def test_version_word_is_not_always_a_request_to_read_history(self):
        with sandbox() as s:
            args, key = setup_case(s, CASES[0])
            for time in ('新版本生效后','下个版本','来年','过了这周'):
                q = args['subject']+'普通观众'+time+'几点停止入场？'
                r = s.ask(q,**args)
                self.assertNotIn('statement',r['knowledge'])
                self.assertNotIn('history_lookup',r)
                deliberate = s.ask(q,mode='history',**args)
                self.assertEqual(deliberate['history_lookup']['items'][0]['id'],key)

    def test_count_can_be_real_but_belong_to_another_role(self):
        with sandbox() as s:
            who = '蓝泉工作室'
            phrase = '学员每次限领两张券，老师每次限领三张券。'
            fields = dict(subject=who,topic='领券数量',scope='活动参加者')
            s.put('one', who+phrase)
            s.sync()
            s.approve('one', **fields, statement=phrase, aliases=[])
            wrong = s.ask(who+'学员每次限领三张券吗？',**fields)
            self.assertNotIn('statement', wrong['knowledge'])
            self.assertNotIn('history_lookup', wrong)
            self.assertIn('statement',s.ask(who+'学员每次限领两张券吗？',**fields)['knowledge'])
