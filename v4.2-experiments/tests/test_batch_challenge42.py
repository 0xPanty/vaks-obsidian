"""Make the wider default, the old-only control, and the retained miss reproducible."""
from unittest import TestCase

from lab.batch_challenge42 import readers, selection, study
from lab.try_batch42 import inputs
from vaks.batch42 import BatchSession, reading_options
from vaks.initiative42 import PROFILE


class NewReadings(TestCase):
    def test_batch_defaults_agree_and_single_note_profile_unchanged(self):
        base=dict(old=[],arrivals=['一份借阅记录。','另一份借阅记录。'])
        wide=reading_options('wide')
        self.assertEqual((wide['initial'],wide['limit'],wide['rounds']),(8,8,0))
        self.assertEqual(inputs(base)[1],wide)
        with study(1,1) as (book,rev,needed):
            self.assertEqual(BatchSession(book,rev).options,wide)
            for mode in ('wide','active','fixed'):
                self.assertEqual(BatchSession(book,rev,method=mode).options,inputs(dict(base,method=mode))[1])
            with self.assertRaises(ValueError):
                BatchSession(book,rev,method='other')
        self.assertEqual(PROFILE,dict(initial=4,limit=6,rounds=1,compact=True))

    def test_same_three_originals_over_four_partitions(self):
        scores=selection()
        for k,counts in [('fixed_old',[12,0,0,0]),('wide_old',[12,0,0,0]),
                         ('fixed',[2]*4),('wide',[11]*4)]:
            self.assertEqual(scores[k]['by_split'],counts)
        self.assertEqual(scores['wide']['found'],140)
        self.assertEqual(scores['wide']['misses'],['西坪借纸'])
        self.assertEqual(scores['fixed']['found'],104)

    def test_replay_actual_turns_and_display_the_missing_premise(self):
        out=readers()
        for k,n,calls,cost in [('fixed',2,12,24418),('wide',11,12,26701),('active',6,24,48879)]:
            t=out['totals'][k]
            self.assertEqual((t['visible'],t['cited'],t['calls'],t['input_bytes']),(n,n,calls,cost))
        for row in out['cases']:
            self.assertEqual({v['reader'] for v in row['methods'].values()},{1,2,3})
            for m in row['methods'].values():
                self.assertEqual(len(m['missed']),m['missing'])
                self.assertEqual(set(m['rounds'][-1]),set(m['rows']))
        last=out['cases'][10]
        self.assertEqual(last['title'],'西坪借纸')
        miss=last['methods']['wide']
        self.assertFalse(miss['cited'])
        self.assertFalse(miss['visible'])
        self.assertIn('松门',miss['missed'][0])
