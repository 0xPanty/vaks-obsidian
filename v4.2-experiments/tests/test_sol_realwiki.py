"""Offline tests for strict receipts and the primary pair rule."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, mock

from lab import sol_realwiki
from lab.sol_realwiki_report import pair_result
from vaks.common import canonical, digest


class SolRealWikiTests(TestCase):
    def test_pair_uses_evidenced_answer_before_plain_answer(self):
        self.assertEqual(pair_result([True,False,False,False], [True,True,False,False]), '胜')
        self.assertEqual(pair_result([True,True,False,False], [False,True,False,False]), '退')
        self.assertEqual(pair_result([True,True,False,False], [True,True,True,True]), '平')
        self.assertEqual(pair_result(None,[True,True,False,False]), '缺')

    def test_accepts_seven_well_formed_incremental_pages(self):
        pages = {f'page{i}':f'# Page {i}' for i in range(7)}
        index = {key:'summary' for key in pages}
        self.assertEqual(sol_realwiki.wiki(dict(pages=pages,index=index))['pages'], pages)

    def test_replay_never_submits_and_checks_private_hash(self):
        with TemporaryDirectory() as temp:
            folder = sol_realwiki.private_path(Path(temp).resolve())
            slot = 'map-q1-r1-K-read1'
            payload = {'test':'no outbound data'}
            receipt = folder/(slot+'.json')
            with mock.patch.object(sol_realwiki.wire, '_live') as live:
                with self.assertRaisesRegex(sol_realwiki.wire.Halt, 'offline_no_receipt'):
                    sol_realwiki.ask(folder, slot, payload, live=False)
                receipt.write_text('{}')
                os.chmod(receipt,0o600)
                receipt.write_text('{"hash":"wrong"}')
                with self.assertRaisesRegex(sol_realwiki.wire.Halt, 'bad_receipt'):
                    sol_realwiki.ask(folder, slot, payload, live=False)
                row = dict(input=canonical(payload),auth_type='chatgpt',status='failed',error='error')
                receipt.write_text(json.dumps(dict(row,hash=digest(canonical(row)))))
                with self.assertRaisesRegex(sol_realwiki.wire.Halt, 'offline_no_receipt'):
                    sol_realwiki.ask(folder, slot, payload, live=False)
                live.assert_not_called()
