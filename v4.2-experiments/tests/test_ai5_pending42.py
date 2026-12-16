"""Unscored controls for a later voluntary review after an ordinary sync."""
from dataclasses import replace
from unittest import TestCase

from lab.ai4_safety import sandbox, opened
from tests.test_ai5_work42 import G, P, Reader, explore, item, proof, put, response, start, status
from vaks import session42

FULL = replace(P, full=True)


def earlier(*actions):
    return Reader(response(*actions),choose=lambda d:['r1'] if not d['originals'] else [])


class VoluntaryReview(TestCase):
    def test_no_certification_of_a_parent_when_a_later_unlinked_rule_was_not_read(self):
        for action in ('keep','revise','withdraw'):
            with self.subTest(action=action),sandbox() as s:
                start(s)
                original = status(s)['views'][0]
                put(s,'b','本期周四交件一律取消。')
                # Real ordinary import happened before this research request.
                # There is no AI5 import reservation and no new change to invent.
                s.sync()
                self.assertFalse(status(s)['views'])
                reader = earlier(item(idea='交件限周四',action=action,target='v1',
                                      contrast='更正范围。'))
                outcome = explore(s,reader,policy=FULL)
                self.assertFalse(any(p['changed'] for p in reader.log[0][1]['catalogue']))
                self.assertEqual(outcome['status'],'incomplete')
                self.assertEqual(outcome['decisions'],[])
                self.assertEqual(outcome['skipped'],[dict(index=0,target='v1',
                                                          reason='incomplete',omitted=['r2'])])
                self.assertEqual(outcome['omitted'],['r2'])
                self.assertEqual(outcome['uncovered'],['r2'])
                self.assertFalse(status(s)['views'])
                self.assertEqual([r['version'] for r in status(s,archive=True)['views']],
                                 [original['version']])
                with opened(s) as b,b._access():
                    imports = [r for r in session42.events(b,G) if r['op']=='batch']
                    self.assertEqual((len(imports),b.seq),(1,2))

    def test_missing_pages_can_be_completed_without_another_edit(self):
        with sandbox() as s:
            start(s)
            put(s,'b','本期周四交件一律取消。')
            s.sync()
            first = explore(s,earlier(item(action='keep',target='v1')),policy=FULL)
            self.assertEqual(first['status'],'incomplete')
            self.assertEqual(status(s)['uncovered'],['r2'])
            later = Reader(response(item(action='withdraw',target='v1',refs=[proof(2,'取消')])))
            r = explore(s,later,policy=FULL)
            self.assertEqual(later.log[0][1]['catalogue'][0]['id'],'r2')
            self.assertEqual(r['decisions'],['withdraw'])
            self.assertFalse(status(s)['views'])
            self.assertEqual(explore(s,policy=FULL)['cost']['calls'],0)
            # Initial import (2), partial reading including the second stop
            # decision (3), then the complete reading and withdrawal (2).
            self.assertEqual((first['cost']['calls'],r['cost']['calls']), (3,2))
            self.assertEqual(status(s)['project']['calls'],7)

    def test_new_review_must_revisit_a_dependency_even_if_an_earlier_scan_read_it(self):
        with sandbox() as s:
            start(s)
            explore(s,Reader(response(item(action='keep',target='v1'))),policy=FULL)
            put(s,'b','本期周四交件改为周二。')
            s.sync()
            only_new = Reader(response(item(action='revise',target='v1',idea='改周二',
                                             refs=[proof(2,'周二')])),
                              choose=lambda d:['r2'] if not d['originals'] else [])
            r = explore(s,only_new,policy=FULL)
            self.assertEqual(r['status'],'incomplete')
            self.assertEqual(r['skipped'][0]['omitted'],['r1'])
            self.assertFalse(status(s)['views'])
            self.assertEqual(explore(s,policy=FULL)['cost']['calls'],0)

    def test_repeating_an_incomplete_selection_never_loops(self):
        with sandbox() as s:
            start(s)
            put(s,'b','本期周四交件改为周二。')
            s.sync()
            reader = earlier(item(action='keep',target='v1'))
            for _ in range(2):
                self.assertEqual(explore(s,reader,policy=FULL)['status'],'incomplete')
            current = status(s)['project']['calls']
            self.assertGreater(status(s)['project']['repeated'],0)
            self.assertEqual(explore(s,reader,policy=FULL)['cost']['calls'],0)
            self.assertEqual(status(s)['project']['calls'],current)
            self.assertEqual(status(s)['uncovered'],['r2'])
            self.assertFalse(status(s)['views'])
