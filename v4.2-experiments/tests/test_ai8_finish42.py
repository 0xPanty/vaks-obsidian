import unittest
from unittest.mock import patch

from lab.ai5_wire import Halt
from lab.ai8_finish import ask_pairs, malformed


class Finish(unittest.TestCase):
    def test_no_salvage_or_transport_bypass(self):
        row = dict(status='failed',error='JSONDecodeError',output='{"x":1}}')
        with self.assertRaises(Halt):
            malformed(dict(row,error='timeout'))
        with patch('lab.ai8_finish.validated') as terminal:
            self.assertTrue(malformed(row))
            self.assertFalse(malformed(dict(row,output='{"x":1}')))
            self.assertEqual(row['status'],'failed')
            terminal.side_effect = Halt('no_terminal_receipt')
            with self.assertRaises(Halt):
                malformed(row)

    def test_missing_pair_not_asked(self):
        from types import SimpleNamespace
        with patch('lab.ai8_finish.read') as read:
            ask_pairs(SimpleNamespace(),{'q3A':{'pages':{}}},False)
            read.assert_not_called()
