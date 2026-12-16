from unittest import TestCase

from lab.renew42 import run_one, MODES, MATERIAL, FROZEN
from lab import routine42


class FreshDocument(TestCase):
    def test_fresh_renewal_and_five_kinds_of_insufficient_evidence(self):
        self.assertEqual(routine42.checksum(MATERIAL),FROZEN)
        for prefix,g in [('S',routine42.SCHOOL),('V',routine42.VENUE)]:
            for mode in MODES:
                with self.subTest(group=prefix,mode=mode):
                    row=run_one(prefix+'10k',g,g['pairs'][9]['keep'],mode)
                    self.assertTrue(row['held'])
                    self.assertFalse(row['old_active'])
                    for field in ('signed','shown','complete','further_stop'):
                        self.assertEqual(row[field],mode=='fresh',field)
