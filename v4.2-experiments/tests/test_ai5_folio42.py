from dataclasses import replace
from unittest import TestCase

from lab.ai4_safety import opened, sandbox
from lab.ai5_reading import CASES, measure
from lab.scenario42 import as_day
from vaks.folio42 import Grant, Reading, catalogue, exposed, impact, independent
from vaks.scope42 import key


def collect(s, grant=Grant('湖区'), *, persist=False):
    with opened(s,write=persist) as b:
        with b._access(write=persist):
            b._project()
            return catalogue(b,grant,persist=persist)


def allowed(s, grant, rev, inputs):
    with opened(s) as b:
        with b._access():
            b._project()
            return exposed(b,grant,rev,inputs)


class ReaderBoundaries(TestCase):
    def test_no_history_and_three_budgets(self):
        rows = {name:measure(name) for name in CASES}
        self.assertEqual({n for n,c in rows.items() if c['ai4']['delivered']},{'eight'})
        for name,covered in [('same',{'eight'}),('pages',{'eight','nine','units'}),
                             ('large',set(rows)-{'too_many'})]:
            self.assertEqual({n for n,c in rows.items() if c[name]['complete']},covered)
        self.assertEqual(rows['long']['source']['chars'],[641])
        self.assertTrue(rows['too_many']['large']['omitted'])

    def test_context_not_split_or_truncated(self):
        with sandbox() as s:
            s.put('table',CASES['table'][0],project='湖区')
            s.sync()
            c = collect(s)
            self.assertEqual(len(c.sheets),1)
            text = c.sheets[0].page.text
            self.assertEqual(text,CASES['table'][0])
            self.assertIn('签章单位',text)
            self.assertIn('脚注',text)
            self.assertEqual(Reading().group([c.sheets[0].page]),([],['r1']))

    def test_multiline_rechecks_omit_unsafe(self):
        for extra in ('\n~~失效~~','\n<!-- 隐藏 -->','\n草稿内容','\n请阅读 /Users/example/a'):
            with self.subTest(extra=extra), sandbox() as s:
                s.put('table',CASES['table'][0]+extra,project='湖区')
                s.sync()
                c = collect(s)
                self.assertEqual(len(c.sheets),0)
                self.assertTrue(c.blocked)

    def test_index_catches_late_incoming_move_and_delete(self):
        with sandbox() as s:
            for k in range(12):
                s.put('a'+str(k),'笺'+str(k)+'。',project='别组' if k else '湖区')
            s.sync()
            first = collect(s,persist=True)
            self.assertEqual((first.touched,first.enumerated),(12,1))
            self.assertEqual(collect(s).touched,0)
            s.put('a5','新限制。',project='湖区')
            s.remove('a0')
            s.sync()
            now = collect(s,persist=True)
            self.assertEqual((now.touched,now.enumerated),(2,1))
            self.assertEqual(len(now.differences(first.members)),2)
            self.assertEqual([x.page.text for x in now.sheets],['新限制。'])
            self.assertFalse(allowed(s,first.grant,first.stamp[0],first.members))

    def test_project_move_and_back_does_not_restore_exposure(self):
        with sandbox() as s:
            for i,project in enumerate(('湖区','别组','湖区')):
                s.put('x','原文未改。',project=project)
                s.sync()
                if not i:
                    old = collect(s)
            self.assertFalse(allowed(s,old.grant,old.stamp[0],old.members))
            self.assertNotEqual(collect(s).token,old.token)

    def test_purpose_and_time(self):
        with sandbox() as s:
            s.put('a','正式材料。',project='湖区')
            s.put('b','蓝塔过桥。',project='湖区',type='script')
            s.put('c','尚未启用。',project='湖区',valid_from='2026-12-30')
            s.put('d','何时交稿待确认。',project='湖区')
            s.put('e','旧摘要。',project='湖区',kind='summary')
            s.put('f','未分区。')
            s.put('g','过期。',project='湖区',valid_to='2026-12-29')
            s.put('k','两组。',project='[湖区, 其他]')
            s.sync()
            c = collect(s)
            self.assertEqual([x.page.role for x in c.sheets],['original','question'])
            self.assertEqual(c.future,1)
            self.assertEqual(len(collect(s,Grant('湖区',include_unassigned=True)).sheets),3)
            self.assertEqual([x.page.role for x in collect(s,Grant('湖区','fiction')).sheets],['fiction'])
            with as_day('2026-12-30'):
                n = collect(s)
                self.assertEqual(n.future,0)
                self.assertEqual(len(n.sheets),3)
                self.assertNotEqual(n.token,c.token)

    def test_explicit_replacement_and_copy_cannot_vote(self):
        with sandbox() as s:
            s.put('a','旧规定。',project='湖区')
            s.put('b','正式规则。',project='湖区',source_id='alpha',supersedes='a')
            s.put('c','转贴增加一点说明。',project='湖区',source_id='alpha')
            s.put('d','转贴增加一点说明。',project='湖区')
            s.put('f','何时公布待确认。',project='湖区')
            s.sync()
            c = collect(s)
            self.assertNotIn('旧规定。',[x.page.text for x in c.sheets])
            self.assertEqual(independent(c.sheets),1)
            self.assertEqual(independent(reversed(c.sheets)),1)

    def test_uncited_intermediate_copy_does_not_create_a_second_family(self):
        with sandbox() as s:
            put = lambda k,t,**kw:s.put(k,t,project='湖区',**kw)
            put('a','第一版。',source_id='alpha')
            put('b','第二版。',source_id='alpha',source='gamma')
            put('c','第三版。',source_id='gamma')
            put('d','独立。')
            s.sync()
            a,_,c,d = collect(s).sheets
            self.assertEqual(independent([a,c]),1)
            self.assertEqual(independent([a,c,d]),2)

    def test_mandatory_recall_independent_of_top_n_and_probe(self):
        with sandbox() as s:
            s.put('a','秋课补考须在周四报名。',project='湖区')
            s.put('b','补考费用在售票处另付。',project='湖区')
            s.sync()
            c = collect(s)
            t = c.sheets[0].source
            def card(text, dep=False, ask=False):
                return dict(sources=[t] if dep else [],topic=text, open=ask)
            cards = {'direct':card('词汇完全不同',True),'large':card('秋课补考周四报名'),
                     'unlinked':card('报名',ask=True),'quiet':card('竹笔修理'),
                     'extra':card('无关蓝图')}
            local = impact(cards,c,{t},take=1,cold=1)
            self.assertEqual(local['hard'],['direct'])
            self.assertIn('large',local['forward'])
            self.assertIn('unlinked',local['reverse'])
            self.assertEqual(len(local['cold']),1)
            self.assertEqual(len(local['deferred']),1)
            self.assertEqual(impact(cards,c,{t},take=0,cold=0)['selected'],['direct'])
            self.assertEqual(len(impact(cards,c,{t},full=True)['selected']),5)
            self.assertEqual(len(impact(cards,c,{t},take=3,cold=0)['forward']),2)

    def test_superseded_cannot_return_after_expiry_withdrawal_or_deletion(self):
        with sandbox() as s:
            s.put('a','旧规定。',project='湖区')
            s.put('b','新规定。',project='湖区',supersedes='a',valid_to='2026-12-30')
            s.sync()
            self.assertEqual([i.page.text for i in collect(s,persist=True).sheets],['新规定。'])
            with as_day('2026-12-30'):
                self.assertEqual(collect(s).sheets,())
            s.put('b','新规定。',project='湖区',status='withdrawn')
            s.sync()
            self.assertEqual(collect(s,persist=True).sheets,())
            s.remove('b')
            s.sync()
            self.assertEqual(collect(s).sheets,())
