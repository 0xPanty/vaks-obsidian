"""Closed changes in wording. Only an exact, anchored statement can be signed."""
from unittest import TestCase

from lab.scenario42 import sandbox
from lab.rulings42 import QUANTITY, case, trial, INPUT
from tests.test_resolution42 import FINAL, conflict
from tests.test_revision42 import FIXED, SETTLE
from vaks.rule_binding import bind_rule
from vaks.workspace import Workspace


class EvidenceLanguage(TestCase):
    def test_upper_bounds_verify_frequency_direction_and_units(self):
        for suffix,ok in (
            ('每次借阅的图书不能超过两本。',True),
            ('图书，单次借阅至多2本。',True),
            ('每次借阅图书上限由五本减少到两本。',True),
            ('每次借阅图书上限由三本减少到两本。',False),
            ('每次借阅图书上限由五本增加到两本。',False),
            ('每次借阅图书上限由五套改为两本。',False),
            ('每周借阅图书不能超过两本。',False),
            ('每次借阅图书不能少于两本。',False),
            ('每次借阅图书并非不得超过两本。',False),
            ('每次借阅图书不再限定为两本。',False),
            ('每次借阅教材不超过两本。',False),
            ('每次借阅图书不超过两册。',False),
            ('每次借阅图书不超过两本，绘本另计。',False)):
            with self.subTest(suffix=suffix),sandbox(domain=QUANTITY['domain']) as s:
                s.put('decision','鹭岛书屋管理处裁定，普通读者'+suffix)
                s.sync()
                with Workspace.open(s.run,semantic='off') as ws:
                    n=ws.snapshot.notes['decision']
                    checked=bind_rule(n,n.anchor(4,4),dict(QUANTITY,statement=QUANTITY['new']),
                                      dict(QUANTITY,statement=QUANTITY['old']))
                    self.assertTrue(checked.required)
                    self.assertEqual(checked.allowed and checked.final,ok)

    def test_upper_limit_is_not_a_cancelled_decision(self):
        for route in INPUT['routes']:
            for verb,ok in [('不得超过',True),('不能超过',True),('未决定是否超过',False),('并非不得超过',False)]:
                spec=case('上限与否定',ok,'鹭岛书屋管理处裁定，普通读者每次借阅的图书'+verb+'两本。')
                with self.subTest(route=route,verb=verb):
                    row=trial(QUANTITY,spec,route)
                    self.assertEqual(row['approved'],ok)
                    self.assertEqual(row['exact_new_evidence'],ok)
                    self.assertTrue(row['old_inactive_after'] and row['child_inactive_after'])

    def test_header_is_not_a_free_text_escape(self):
        for file,title,heading,body,ok in (
            ('松湾展览社北馆普通展板收件时限规定','松湾展览社收件截止时间调整通知',
             '## 北馆普通展板收件时间',FINAL,True),
            ('reply','关于北馆普通展板收件截止时间的调整','',FINAL,True),
            ('reply','松湾展览社管理处正式裁定','','北馆普通展板收件截止时间定在16:00。',True),
            ('reply','','# 松湾展览社管理处裁定','北馆普通展板 16:00 停止收件。',True),
            ('reply','收件时间','','北馆普通展板在下午四点停止收件。',False),
            ('reply','松湾展览社管理处裁定','','南馆普通展板收件以十六点为准。',False),
            ('reply','松湾展览社北馆普通展板取件时限调整','',FINAL,False),
            ('reply','关于北馆普通展板收件时限的调整（周日试行）','',FINAL,False),
            ('reply','松湾展览社收件时间意见稿','',FINAL,False),
            ('reply','','## 南馆普通展板收件时限',FINAL,False),
            ('仅适用于周末的收件通知','','',FINAL,False),
            ('上季收件规定','','',FINAL,False),
            ('本季收件安排','','',FINAL,False)):
            with self.subTest(file=file,title=title,heading=heading,body=body),sandbox() as s:
                key=conflict(s)
                s.put('reply',(heading+'\n' if heading else '')+body,**({'title':title} if title else {}))
                if file!='reply':
                    (s.notes/'reply.md').rename(s.notes/(file+'.md'))
                s.sync()
                anchor=s.ref('reply',1+bool(heading))
                params=dict(replaces=key,statement=FIXED,settlement=SETTLE)
                if ok:
                    p=s.call('preview',s.draft(anchor,**params))
                    c=p['resolution']['rule_checks']['S1']
                    if not body.startswith('松湾展览社'):
                        self.assertEqual(c['issuer_line'],3 if title else 4)
                        self.assertTrue(c['title_used'])
                    new=s.approve(anchor,**params)
                    self.assertTrue(s.card(new)['valid'])
                    self.assertEqual(s.ask()['knowledge']['statement'],FIXED)
                else:
                    with self.assertRaises(ValueError):
                        s.approve(anchor,**params)
                    self.assertNotIn('statement',s.ask()['knowledge'])

    def test_registered_region_must_appear_on_both_sides(self):
        for source in ('绿川市','北川市',''):
            with self.subTest(region=source),sandbox() as s:
                fields=dict(subject='飞鸟书院',topic='报名截止时间',scope='绿川市飞鸟书院的新生')
                s.put('decision',source+'飞鸟书院教务处核定，新生报名截止定为十八点。')
                s.sync()
                with Workspace.open(s.run,semantic='off') as ws:
                    n=ws.snapshot.notes['decision']
                    verdict=bind_rule(n,n.anchor(4,4),dict(fields,statement='绿川市飞鸟书院的新生在十八点停止报名。'),
                                      dict(fields,statement='绿川市飞鸟书院的新生在十七点停止报名。'))
                    self.assertEqual(verdict.allowed and verdict.final,source=='绿川市')

    def test_issuer_in_a_different_section_cannot_supply_the_actor(self):
        for depth,ok in ((1,False),(2,False),(3,True),(5,True)):
            with self.subTest(depth=depth),sandbox() as s:
                old=conflict(s)
                s.put('decision','## 松湾展览社管理处裁定\n'+'#'*depth+
                      ' 北馆普通展板收件时间\n北馆普通展板在十六点停止收件。')
                params=dict(statement=FIXED,replaces=old,settlement=SETTLE)
                s.sync()
                if ok:
                    new=s.approve(s.ref('decision',3),**params)
                    self.assertTrue(s.card(new)['valid'])
                else:
                    with self.assertRaises(ValueError):
                        s.approve(s.ref('decision',3),**params)
                    self.assertFalse(s.card(old)['valid'])

    def test_dimensions_and_unambiguous_minutes(self):
        from lab.revisions42 import BAG, WINDOW
        for group,clauses in [(BAG,(
            ('每次托运的行李件数不得超过两件',True),
            ('每次托运的行李册数不得超过两件',False),
            ('每次托运行李册数上限为两件',False),
            ('每次托运的行李册数上限由四件下调到两件',False))),
            (WINDOW,(
            ('收件最后时间定在15点整半',False),
            ('收件最后时间定在15点整30分',False),
            ('收件最后时间定在下午三点整半',False),
            ('收件最后时间定在下午三点半整',False),
            ('收件最后时间定在下午三点半',True)))]:
            for suffix,ok in clauses:
                with self.subTest(suffix=suffix),sandbox(domain=group['domain']) as s:
                    issuer=group['subject']+'运营方正式决定，'
                    s.put('decision',issuer+group['scope'].split('的')[-1]+suffix+'。')
                    s.sync()
                    with Workspace.open(s.run,semantic='off') as ws:
                        n=ws.snapshot.notes['decision']
                        rule=bind_rule(n,n.anchor(4,4),dict(group,statement=group['new']),
                                       dict(group,statement=group['old']))
                        self.assertEqual(rule.allowed and rule.final,ok)

    def test_location_and_alias_are_not_a_way_to_hide_disagreement(self):
        from lab.revisions42 import WINDOW
        name=WINDOW['subject']
        prefix='柳屿市'
        for rival in (prefix+'的'+name+'负责人正式决定，东街窗口在十八点停止收件。',
                      prefix+'的'+name+'负责人明确撤销东街窗口十五点半截止的决定。',
                      '棠站撤销了前期的截止安排。',
                      '棠站东街窗口在十八点停止收件，自本周三起。'):
            with self.subTest(rival=rival),sandbox(domain=WINDOW['domain']) as s:
                fields=dict(subject=name,topic=WINDOW['topic'],scope=prefix+WINDOW['scope'],aliases=['棠站'])
                s.put('base',prefix+WINDOW['old'])
                s.sync()
                k=s.approve('base',statement=prefix+WINDOW['old'],**fields)
                s.put('decision',prefix+name+'负责人正式决定，东街窗口在十五点半停止收件。')
                s.put('counter',rival)
                s.sync()
                with self.assertRaisesRegex(ValueError,'矛盾的引文'):
                    s.approve('decision','counter',replaces=k,statement=prefix+WINDOW['new'],**fields)
                self.assertFalse(s.card(k)['valid'])

    def test_a_competing_withdrawal_inherits_possible_issuer_from_metadata(self):
        from lab.revisions42 import WINDOW
        name='柳屿市'+WINDOW['subject']
        title=name+'负责人正式决定'
        scope='柳屿市'+WINDOW['scope']
        fields=dict(subject=WINDOW['subject'],topic=WINDOW['topic'],scope=scope,aliases=[])
        for text in ('自2026年12月29日起，东街窗口在十八点停止收件。','本决定明确撤销东街窗口十五点半截止的规定。'):
            for via in ('title','section'):
                with self.subTest(text=text,via=via),sandbox(domain=WINDOW['domain']) as s:
                    s.put('base','柳屿市'+WINDOW['old'])
                    s.sync()
                    k=s.approve('base',statement='柳屿市'+WINDOW['old'],**fields)
                    s.put('decision',name+'负责人正式决定，东街窗口在十五点半停止收件。')
                    if via=='title':
                        s.put('extra',text,title=title)
                    else:
                        s.put('extra','# '+title+'\n'+text)
                    s.sync()
                    with self.assertRaisesRegex(ValueError,'矛盾的引文'):
                        s.approve('decision',s.ref('extra',1 if via=='title' else 2),replaces=k,
                                  statement='柳屿市'+WINDOW['new'],**fields)
                    self.assertFalse(s.card(k)['valid'])
