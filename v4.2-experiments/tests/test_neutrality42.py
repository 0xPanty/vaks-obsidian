"""Development error injection. All documents are fictional and local."""
from unittest import TestCase

from lab.scenario42 import sandbox, REVIEWER, CLAIM, SUBJECT, ROOT
from vaks.common import canonical


class SeparateFacts(TestCase):
    def failed_dismissal(self, s, k):
        row = s.item(k)
        self.assertFalse(s.card(k)['valid'])
        self.assertNotIn('irrelevant', row['next_actions'])
        self.assertTrue(row['blockers'])
        self.assertEqual(set(row['blockers']), set(row['blocker_reasons']))
        self.assertFalse(row['fact_authority'] or row['usable_now'])
        before = s.call('status')['revision']
        for kw in ({}, dict(citation=dict(doc_id='extra', line=4))):
            with self.assertRaises(ValueError):
                s.sign(s.action(k, 'irrelevant', '看过了，不相关。', **kw))
        with self.assertRaises(ValueError):
            p = s.call('recheck', target=k)
            s.call('recheck', target=k, reviewer=REVIEWER, reason='我认为没有关系。', token=p['token'])
        self.assertEqual(before, s.call('status')['revision'])
        self.assertNotIn('statement', s.ask()['knowledge'])
        self.assertFalse(any(h['origin']=='reviewed_evidence' for h in s.ask()['hits']))

    def test_both_signing_routes_stay_closed_without_a_positive_exclusion(self):
        for line in ('通告。装裱件下午四点封箱。', '仅收盖章样品。', '凭邀请函交件。', '本次签收仅到午间。',
                     '普通件入库早班，特邀全天。', 'All parcels now need a label.',
                     '后文另载。', '只要有预约函就能递交。', '嘉宾件先交，普通件隔天再来。',
                     '美术社拍摄了落日。自今日起停止接收手绘原稿。', '松展社每批六件封顶。',
                     '松湾展览社厨房正在清点餐具。\n同日起受理仅至午时。'):
            with self.subTest(line=line), sandbox() as s:
                k=s.start()
                s.put('extra',line)
                s.sync()
                self.failed_dismissal(s,k)

    def test_a_new_approval_cannot_turn_an_unread_restriction_into_a_footnote(self):
        for text in ('盖章件方收。','松展社改收预约件。'):
            with self.subTest(text=text),sandbox() as s:
                k=s.start()
                s.put('extra',text)
                s.sync()
                refs={r['key']:'认为无关。' for r in s.item(k)['changes']}
                for field in ({},{'change_notes':refs},{'statement':CLAIM.replace('在','于'),'change_notes':refs}):
                    with self.assertRaises(ValueError):
                        s.approve('base',replaces=k,**field)
                self.assertFalse(s.card(k)['valid'])

    def test_full_document_including_title_and_header(self):
        for fields in [dict(title='普通件到午时收箱'),dict(title='Old rule void'),dict(status='draft'),
                       dict(title='下文是旧例'),dict(label='收件减一小时')]:
            with self.subTest(fields=fields),sandbox() as s:
                k=s.start()
                s.put('extra','青山画社创作风景水彩。', **fields)
                s.sync()
                self.failed_dismissal(s,k)
                if fields.get('status')=='draft':
                    self.assertNotIn('青山画社',canonical(s.call('triage')))

    def test_old_revision_and_removal_cannot_erase_a_restriction(self):
        for remove in (True, False):
            with self.subTest(remove=remove),sandbox() as s:
                k=s.start()
                s.put('extra','本周末，普通件另约。')
                s.sync()
                s.put('extra','草木小组观察植物。')
                s.sync()
                if remove:
                    s.remove('extra')
                    s.sync()
                self.failed_dismissal(s,k)

    def test_unknown_scope_cannot_be_signed_on_the_strength_of_different_names(self):
        with sandbox() as s:
            k=s.start()
            s.put('extra','山湾展览社北馆普通展板下午三点封箱。')
            s.sync()
            self.failed_dismissal(s,k)

    def test_no_ignored_clause_in_caption_or_path(self):
        for name,line in (('午后停收','云桥摄影社拍摄了朝霞。'),
                          ('extra','北馆午后封箱摄影社拍摄了朝霞。'),
                          ('extra','青山摄影组定格了夕阳，收件人到岗。'),
                          ('extra','庭院观察第 12 次。活动照片已归档。名额另议。')):
            with self.subTest(name=name),sandbox() as s:
                k=s.start()
                s.put("extra",line)
                if name!="extra":
                    (s.notes/"extra.md").rename(s.notes/(name+".md"))
                s.sync()
                self.failed_dismissal(s,k)

    def test_closed_descriptions_can_repeat_but_not_swallow_a_correction(self):
        with sandbox() as s:
            k=s.start()
            for n in (1,2,49):
                s.put('field',f'园艺社生长观察第 {n} 次。田间照片更新，另附花草记录。')
                s.sync()
                self.assertTrue(s.card(k)['valid'])
            s.put('field','园艺社生长观察第 50 次。田间照片更新，另附花草记录。此后普通件凭预约受理。')
            s.sync()
            self.failed_dismissal(s,k)

    def test_known_actor_does_not_make_a_wall_colour_a_delivery_rule(self):
        with sandbox() as s:
            k=s.start()
            s.put('paint', SUBJECT+'工作简报。\n走廊的墙面刷成淡蓝色。')
            s.sync()
            self.assertTrue(s.card(k)['valid'])
            s.put('paint', SUBJECT+'工作简报。\n走廊的墙面刷成淡蓝色，蓝色展板才收。')
            s.sync()
            self.failed_dismissal(s,k)

    def test_a_descriptive_fact_is_not_neutral_to_an_aesthetic_claim(self):
        with sandbox() as s:
            s.put('base', SUBJECT+'办公室的墙面为红色。')
            s.sync()
            k=s.approve(topic='墙面颜色',scope='办公室',statement=SUBJECT+'办公室的墙面为红色。')
            s.put('extra',SUBJECT+'办公室的墙面刷成深绿色。')
            s.sync()
            self.failed_dismissal(s,k)

    def test_observation_from_a_direct_source_and_unsafe_change_in_same_sync(self):
        with sandbox() as s:
            k=s.start()
            s.put('a','晨光画社创作了风景水彩。')
            s.put('extra','展品收件延后。')
            s.sync()
            self.failed_dismissal(s,k)
        with sandbox() as s:
            k=s.start()
            s.put('base','山水画社创作了风景水彩。')
            s.sync()
            self.assertFalse(s.card(k)['valid'])
            self.assertNotIn('irrelevant', s.item(k)['next_actions'])

    def test_same_actor_with_unrelated_inventory_still_needs_a_body_citation(self):
        with sandbox() as s:
            k=s.start()
            s.put('stock',SUBJECT+'仓库清点了办公用品。')
            s.sync()
            self.assertFalse(s.card(k)['valid'])
            for kw in ({},dict(citation=dict(doc_id='stock',line=2))):
                with self.assertRaises(ValueError):
                    s.sign(s.action(k,'irrelevant','核对实际清点对象。',**kw))
            s.sign(s.action(k,'irrelevant','只清点了办公用品。',citation=dict(doc_id='stock',line=4)))
            self.assertEqual(s.ask()['knowledge']['statement'],ROOT)


class FreeTextBoundaries(TestCase):
    def test_a_group_suffix_is_not_proof_of_an_actor(self):
        for start in ['全线停班','渡轮停班','暂停服务','航线停运','全线停班摄影社','今日停班','今日早班']:
            for text in (start+'。美术社画了晚霞。',start+'美术社画了晚霞。'):
                with self.subTest(text=text),sandbox() as s:
                    s.put('base','山岚渡轮普通乘客可凭月票通行。')
                    s.sync()
                    k=s.approve('base',subject='山岚渡轮',topic='月票通行',
                                scope='普通乘客',statement='山岚渡轮普通乘客可凭月票通行。')
                    s.put('memo',text)
                    s.sync()
                    self.assertFalse(s.card(k)['valid'])
                    self.assertNotIn('irrelevant',s.item(k)['next_actions'])

    def test_paths_and_frontmatter_are_part_of_the_material(self):
        for path in ('no_food_or_drinks','no_parcels','nodrinks','changes_today','only-vip','closedtoday'):
            with self.subTest(path=path),sandbox() as s:
                k=s.start()
                s.put(path,'大厅墙面刷成蓝色。')
                s.sync()
                self.assertFalse(s.card(k)['valid'])
                self.assertNotIn('irrelevant',s.item(k)['next_actions'])

    def test_changed_scope_by_invitation_is_not_a_description(self):
        with sandbox() as s:
            k=s.start()
            s.put('memo','新河文学社本次活动仅限本社成员。')
            s.sync()
            self.assertFalse(s.card(k)['valid'])

    def test_office_inventory_requires_the_human_to_check_the_actual_activity(self):
        for body in ('厨房正在清洗咖啡壶。','办公室更换了键盘。'):
            with self.subTest(body=body),sandbox() as s:
                k=s.start()
                s.put('memo',body)
                s.sync()
                self.assertFalse(s.card(k)['valid'])
                s.sign(s.action(k,'irrelevant','核对实物与业务范围。'))
                self.assertTrue(s.card(k)['valid'])

    def test_action_cannot_be_absorbed_by_a_short_name(self):
        for token in ('叫停','延期','中止','停办','暂停','取消','暂停申请','取消预订'):
            for prefix in ('','悦山文化馆'):
                with self.subTest(token=token,prefix=prefix),sandbox() as s:
                    fact='悦山文化馆的普通会员可以预约本馆全部花艺课程。'
                    s.put('base',fact)
                    s.sync()
                    k=s.approve('base',subject='悦山文化馆',scope='普通会员',topic='花艺课程预约',
                                statement=fact,aliases=[])
                    s.put('memo',prefix+token+'诗社插花课。')
                    s.sync()
                    self.assertFalse(s.card(k)['valid'])
                    self.assertNotIn('irrelevant',s.item(k)['next_actions'])
