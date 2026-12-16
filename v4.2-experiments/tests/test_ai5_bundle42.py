"""Offline bundle tests use small temporary samples and never open the delivery."""
import csv
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from lab.ai5_report import Inspect,spreadsheet,add,table
from lab.ai5_verify import inventory,compare_tests,put
from lab.ai5_wire import Halt
from vaks.common import digest


class BundleChecks(TestCase):
    def test_tables_escape_arbitrary_answer_text_and_reject_active_content(self):
        markup = table(('<a>',),[['<script>alert(0)</script>']])
        self.assertIn('&lt;script&gt;',markup)
        self.assertNotIn('<script>',markup)
        for item in ('<script>','<p onclick="go">','<embed>','<base>','<img src="x">'):
            with self.subTest(item=item),self.assertRaises(Halt):
                Inspect().feed(item)

    def test_spreadsheet_unknown_is_not_a_free_attempt(self):
        amount = add([dict(calls=2,totalTokens=10,amount=0),dict(calls=3,totalTokens=11)])
        self.assertIsNone(amount['amount'])
        raw = spreadsheet([('确认','本期','A',amount)])
        rows = list(csv.reader(io.StringIO(raw.decode('utf-8-sig')),delimiter='\t'))
        self.assertEqual(rows[1][-1],'未知')
        self.assertEqual(rows[1][rows[0].index('总 token')],'21')
        self.assertEqual(rows[1][rows[0].index('已发')],'5')

    def test_inventory_is_content_bound_idempotent_and_does_not_follow_links(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            put(root/'records',b'test')
            put(root/'records',b'test')
            with self.assertRaises(Halt):
                put(root/'records',b'different')
            self.assertEqual(inventory(root),[dict(file='records',bytes=4,sha256=digest(b'test'))])
            (root/'alias').symlink_to(root/'records')
            with self.assertRaises(Halt):
                inventory(root)

    def test_same_number_of_errors_does_not_hide_a_different_failure(self):
        old = ("ERROR: alpha\nERROR: beta\nERROR: gamma\nNo module named 'study'\n"
               "No module named 'study'\nFileNotFoundError\nRan 858 tests in 1s\nFAILED (errors=3)")
        new = old.replace('858','860')
        self.assertEqual(compare_tests(old,new)['added'],2)
        for changed in (new.replace('beta','other'),new.replace('errors=3','errors=4'),
                        new.replace('FileNotFoundError','PermissionError')):
            with self.assertRaises(Halt):
                compare_tests(old,changed)
