"""Public fictional fixtures. No clock overrides outside scenario42."""
from dataclasses import replace
from types import SimpleNamespace
from unittest import TestCase

from lab.scenario42 import CLAIM, SCOPE, SUBJECT, as_day, sandbox
from vaks.changefeed import boundaries, capture
from vaks.common import digest
from vaks.schedule42 import deferred_start, explicit_return
from vaks.vault import Note, properties


TODAY = '2026-12-29'
START = '2027-01-01'
OLD = dict(subject=SUBJECT, scope=SCOPE, statement=CLAIM)
RULE = '松湾展览社管理处更正，北馆普通展板十六点停止收件。'


def fixture(body=RULE, *, key='valid_from', value=START, more=''):
    source = f'---\nvaks_id: planned\n{key}: {value}\n{more}---\n{body}\n'
    meta, front = properties(source)
    return Note('planned', 'planned.md', '/planned', digest(source), tuple(source.splitlines()),
                meta, 'vaks_id', front)


def check(note, **options):
    defaults = dict(today=TODAY, added=True, direct=False, decision=OLD,
                    calendar={'planned': [START, None]})
    return deferred_start(note, **(defaults | options))


class FutureNotices(TestCase):
    def test_exactly_one_schedule_with_the_same_start_as_policy(self):
        for key in ('valid_from', 'effective'):
            for day in (START, '20270101', '2026-W53-5', '"2027-01-01"'):
                with self.subTest(key=key, day=day):
                    note = fixture(key=key, value=day)
                    self.assertEqual(check(note), START)
                    self.assertEqual(check(note, today='2026-12-31'), START)
                    self.assertIsNone(check(note, today=START))
                    self.assertIsNone(check(note, today='2027-01-02'))

    def test_one_explicit_date_in_the_text_must_agree(self):
        for text in ('松湾展览社通知，自2027年1月1日起，北馆普通展板收件截止改为16:30。',
                     '自2027-01-01起，松湾展览社的北馆普通展板在十七点零五分停止收件。',
                     '松灣展覽社公告，從2027-01-01起北館普通展板十六點半停止收件。',
                     '松湾展览社的北馆普通展板在16:00停止收件。'):
            with self.subTest(text=text):
                self.assertEqual(check(fixture(text)), START)
        for day in ('2026-12-31', '2027年2月1日', '2028-01-01', '明日', '下月'):
            self.assertIsNone(check(fixture(f'松湾展览社通知，自{day}起，北馆普通展板十六点停止收件。')))

    def test_another_scope_and_task_do_not_depend_on_the_example_names(self):
        decision = dict(subject='河岸合唱团', scope='河岸合唱团的少年组',
                        statement='河岸合唱团少年组报名截止为18:00。')
        self.assertEqual(check(fixture('河岸合唱团公告，少年组报名截止调整为十九点。'),
                               decision=decision), START)
        for text in ('河岸合唱团公告，青年组报名截止调整为十九点。',
                     '河岸合唱团公告，少年组入场截止调整为十九点。'):
            self.assertIsNone(check(fixture(text), decision=decision))

    def test_invalid_route_or_missing_calendar_cannot_defer(self):
        for kw in [dict(direct=True), dict(added=False), dict(added=None), dict(direct=None),
                   dict(added=1), dict(decision={}), dict(calendar=None), dict(calendar={}),
                   dict(calendar={'planned': ['2027-02-01', None]}),
                   dict(calendar={'planned': [START, '2027-02-01']}),
                   dict(today='2026-02-30'), dict(today=20261229), dict(today='20261229')]:
            with self.subTest(kw=kw):
                self.assertIsNone(check(fixture(), **kw))

    def test_multiple_or_opaque_metadata_stops_even_if_policy_drops_a_field(self):
        for line in ('valid_to: 2027-01-09', 'effective: 2027-01-10', 'effective: 2027-01-01',
                     'status: draft', 'status: 已撤回', 'supersedes: old', 'date: 2026-12-30',
                     'title: 即日停止收件', 'priority: 立即执行', '# 即日更正原时限'):
            with self.subTest(line=line):
                self.assertIsNone(check(fixture(more=line+'\n')))
        for value in ('2027-02-30', '2027-W01', '2027-01-01 # 今日先预约', '[2027-01-01]', '明年'):
            self.assertIsNone(check(fixture(value=value)))
        self.assertIsNone(check(replace(fixture(), title='急件即日起执行')))
        self.assertIsNone(check(replace(fixture(), path='现行办法/通知.md')))

    def test_single_anchored_clause_only(self):
        for body in ('', '即日执行。'+RULE, RULE+'\n今日先登记。', RULE+' 现已生效。',
                     '松湾展览社通知，今日起北馆普通展板十六点停止收件。',
                     '松湾展览社通知，自2027-01-01起，北馆普通展板追溯至上月生效。',
                     '松湾展览社通知，自2027-01-01起，北馆普通展板十六点停止收件，今日开始预约。',
                     '松湾展览社通知，自2027-01-01起，自2027-01-01起，北馆普通展板十六点停止收件。',
                     '松湾展览社通知，北馆普通展板十六点停止收件，原规定立即作废。',
                     RULE.replace('十六点', '24:00'), RULE.replace('十六点', '17:60'),
                     RULE.replace('十六点', '十十点'), RULE.replace('十六点', '〇十七点'),
                     '自2027-01-01起，松湾展览社通知，自2027-01-01起，北馆普通展板十六点停止收件。',
                     RULE.replace('十六点', '十六点或十七点'), RULE.replace('普通', '临时'),
                     '# 即日执行\n'+RULE, '    '+RULE, RULE+'%%今日禁止入馆%%',
                     '松湾展览社的新规详见附表。', '请按下一份通知办理。'):
            with self.subTest(body=body):
                self.assertIsNone(check(fixture(body)))

    def test_current_or_extra_terms_are_not_ignored_at_any_position(self):
        inserts = ('追溯', '今日', '现行', '今日另行登记', '即刻', '現已生效', '另有当日安排',
                   '2026-01-01', '今日改为', '暂不', 'today', 'immediately', '不可', '<b>', '仍须预约')
        for i in range(len(RULE)+1):
            for extra in inserts:
                text = RULE[:i] + extra + RULE[i:]
                self.assertIsNone(check(fixture(text)), text)

    def test_calendar_keeps_first_added_notice_until_recheck(self):
        note = fixture()
        book = SimpleNamespace(snap=SimpleNamespace(notes={note.doc_id: note}),
                               cp={}, version=[2, 'fixture', [0, TODAY]])
        capture(book, {note.doc_id: note.sha}, [note.doc_id], [], False)
        self.assertEqual(check(note, calendar=book.cp['calendar']), START)
        for current in (TODAY, '2026-12-31', START, '2028-01-01'):
            book.version[2][1] = current
            self.assertEqual(boundaries(book, TODAY),
                             [] if current < START else [(note.doc_id, START)])

    def test_existing_day_projection_holds_without_a_second_sync(self):
        with sandbox(TODAY) as s:
            s.put('planned', RULE, effective=START)
            key = s.start()
            self.assertTrue(s.card(key)['valid'])
            with as_day('2026-12-31'):
                self.assertTrue(s.card(key)['valid'])
            with as_day(START):
                self.assertEqual(s.card(key)['reason'], 'calendar_boundary')
                self.assertFalse(s.card(key)['valid'])
                self.assertNotIn('statement', s.ask()['knowledge'])
                self.assertTrue(any(c.get('boundary') == 'start' and c['day'] == START
                                    for c in s.call('triage')['changes']))


class ReturnToCutoff(TestCase):
    def test_one_minute_of_the_day_matches_the_original(self):
        matches = []
        for minute in range(24*60):
            stamp = f'{minute//60:02d}:{minute%60:02d}'
            if explicit_return(f'到期后恢复原收件时限{stamp}。', OLD):
                matches.append(stamp)
        self.assertEqual(matches, ['17:00'])

    def test_precise_previous_deadline(self):
        for text in ('到期后恢复至原收件截止时间17:00。', '期满后，恢复十七点停止收件。',
                     '到期后恢复原时限，十七点停止收件。',
                     '节后恢复北馆普通展板收件截止为十七点。',
                     '屆滿後恢復原收件時限十七時。'):
            with self.subTest(text=text):
                self.assertTrue(explicit_return(text, OLD))
        half = OLD | dict(statement=CLAIM.replace('十七点', '十七点半'))
        self.assertTrue(explicit_return('到期后恢复收件截止时间17:30。', half))
        self.assertFalse(explicit_return('到期后恢复收件截止时间17:00。', half))

    def test_no_bare_time_or_changed_subject_condition_action_or_minute(self):
        for text in ('到期后恢复17:00。', '期满后恢复17:00开始收件。', '节后暂不恢复十七点停止收件。',
                     '期满后恢复南馆普通展板收件截止为十七点。', '到期后恢复收件时限17:01。',
                     '到期后恢复取件时限17:00。', '到期后恢复十七点停止收件，后续另行通知。',
                     '期满后恢复原收件时限十七点或十六点。', '到期后若获批准恢复收件时限17:00。',
                     '到期后恢复收件时限改为17:00。', '期满后恢复原收件时限十七点？',
                     '期满后恢复原收件时限十七点。\n不得继续收件。'):
            with self.subTest(text=text):
                self.assertFalse(explicit_return(text, OLD))
        for old in (None, {}, OLD | dict(statement=CLAIM+'仅限已预约者。')):
            self.assertFalse(explicit_return('到期后恢复十七点停止收件。', old))
