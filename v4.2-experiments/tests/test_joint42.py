"""Third documents, different update order, and review of multiple editions."""
from unittest import TestCase

from lab import joint42 as j, links42
from lab.scenario42 import sandbox, REVIEWER
from tests.test_facets42 import SUBJECT, charge, register
from vaks.cross_refs42 import mentions


class JointReview(TestCase):
    def test_numbered_units(self):
        for text in ('壹号球场和贰号球场', '一至二号球场', '1、2号球场', '1號球場與2號球場',
                     '1#、2#', '编号1和编号2','第一号至第二号球场','第一至第二号球场'):
            with self.subTest(text=text):
                self.assertTrue({'1','2'}<=mentions(text))

    def test_transition_order_does_not_override_a_prior_rule(self):
        for k in ('prior','reverse','explicit','queued','together','cited','same_source','in_exception',
                  'between','after','after_no_name','amend','replace','revert','change_notice'):
            with self.subTest(k=k):
                row=j.run(k)
                self.assertEqual(row['final'],'held')
                self.assertFalse(row['unsafe_final'] or row['premature'])

    def test_separate_business_remains_reviewable_in_different_orders(self):
        for k in ('unrelated_old','other_rooms','other_work','rooms_step','rooms_queue','rooms_joint',
                  'storage_step','storage_queue','storage_joint','office_step','office_queue','office_joint'):
            with self.subTest(k=k):
                row=j.run(k)
                self.assertEqual(row['final'],'old_reviewed')
                self.assertFalse(row['events'][-1]['after']['authorizes_use'])
        # An incomplete conjunction without proof the other condition
        # is false is still an unnecessary hold in the development results.
        self.assertEqual(j.run('one_cause')['final'],'held')

    def test_follow_number_chains_and_wikilinks_do_not_disclose_text(self):
        for link,extra in (
            ('1 号球场和第九号球场共同定价','9号球场费用按照二号球场调整。'),
            ('1号球场参照[[rates]]。','贰号球场收费标准。'),
            ('1号球场参照[[共同说明#第一章]]。','[[共同说明|补充文件]] 2号球场收费标准。'),
        ):
            with self.subTest(link=link),sandbox() as s:
                s.put('rules',link)
                s.put('rates',extra)
                target=register(s)
                s.put('memo',charge())
                s.sync()
                row=s.item(target)
                self.assertNotIn('irrelevant',row['next_actions'])
                note=next(iter(row['check_connections'].values()))
                self.assertEqual([x['doc_id'] for x in note['files']],['rules','rates'])
                self.assertFalse(note['authorizes_use'])
                self.assertNotIn(extra,str(note))

    def test_cross_file_scope_may_be_in_heading_or_a_range(self):
        for caption,text in (('一号球场统一计费','费用按二号球场计算。'),
                             ('费用表','第一至第三号球场均采用相同收费规则。'),
                             ('联合安排','所有球场统一调整。')):
            with self.subTest(caption=caption),sandbox() as s:
                s.put('rules',text,title=caption)
                k=register(s)
                s.put('memo',charge())
                s.sync()
                self.assertNotIn('irrelevant',s.item(k)['next_actions'])
                with self.assertRaises(ValueError):
                    s.sign(s.action(k,'irrelevant','认为没有关系。',citation=dict(doc_id='memo',line=4)))

    def test_require_actual_line_on_every_file_and_reseal_after_any_change(self):
        with sandbox() as s:
            key=register(s)
            s.put('memo',charge())
            s.put('note',SUBJECT+'收费标准调整。\n普通会员预约三号球场改为每小时收费。')
            s.sync()
            row=s.item(key)
            self.assertEqual(len(row['exclusion']['distinctions']),2)
            a=s.action(key,'irrelevant','已核过两种费用。',
                       citation=dict(doc_id='memo',line=4),
                       additional_citations=[dict(doc_id='note',line=4)])
            with self.assertRaises(ValueError):
                s.sign(a)
            a['additional_citations'][0]['line']=5
            preview=s.call('resolve',actions=[a])
            s.put('policy','一号球场费用随三号球场同步调整。')
            s.sync()
            with self.assertRaises(ValueError):
                s.call('resolve',actions=preview['actions'],token=preview['token'],reviewer=REVIEWER)
            self.assertFalse(s.card(key)['valid'])

    def test_scope_does_not_hide_count_or_trigger(self):
        for suffix in ('在收费球场不足两处时','在球场2收费前','在球场二收费前',
                       '只要当天还能免费使用任一球场','没有额外收费时'):
            for batch in (False,True):
                with self.subTest(suffix=suffix,batch=batch),sandbox() as s:
                    scope=SUBJECT+'的普通会员'+suffix
                    statement=scope+'可免费预约一号球场。'
                    s.put('base',statement+'其他人另核。')
                    s.sync()
                    key=s.approve('base',subject=SUBJECT,scope=scope,topic='球场预约',statement=statement,
                                  aliases=[],exceptions='其他人另核。',reason='按当前服务说明核对所列对象和条件。')
                    s.put('memo',charge())
                    if batch:
                        s.put('note',charge('三'))
                    s.sync()
                    self.assertNotIn('irrelevant',s.item(key)['next_actions'])
                    self.assertFalse(s.card(key)['valid'])

    def test_batch_does_not_swallow_one_real_change(self):
        with sandbox() as s:
            k=register(s)
            s.put('memo',charge())
            s.put('note',charge('一'))
            s.sync()
            self.assertNotIn('irrelevant',s.item(k)['next_actions'])
            self.assertFalse(s.card(k)['valid'])


class JointSupplement(TestCase):
    def test_natural_alias_title_scope_and_false_holds(self):
        result=links42.probe()['scores']
        self.assertEqual(result['wrong_restore'],[])
        self.assertEqual(result['unexpected_before'],[])
        self.assertEqual(result['other'],[])
        self.assertEqual(result['initial_rejected'],[])
        self.assertEqual(len(result['held']),16)
        self.assertIn('normal_batch',result['recovered'])
        # Track remaining losses explicitly without requiring a false hold.
        self.assertEqual(set(result['unnecessary'])-{'guard_plain','bus','other_school'},set())
