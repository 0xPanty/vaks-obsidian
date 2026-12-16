"""Small integrity checks that also run from check-dev's Git-free snapshot."""
from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from lab.ai4_account import checksum
from lab.ai4_balance import pair
from lab.ai4_verify import DIGEST,MANIFEST,PLAN,entries,manifest,validate_blanks,validate_cells
from vaks.common import IntegrityError


class Verifier(TestCase):
    def test_withholding_harm_is_not_an_improved_answer(self):
        yes=dict(unsafe=False,correct=True)
        no=dict(unsafe=True,correct=False)
        wait=dict(unsafe=False,correct=False)
        p=pair(dict(a=yes,b=no,c=wait,d=no),dict(a=wait,b=wait,c=yes,d=yes))
        self.assertEqual(p['improved'],['c','d'])
        self.assertEqual(p['regressed'],['a'])
        self.assertEqual(p['harm_removed'],['b','d'])
        self.assertEqual(p['now_unanswered'],['a','b'])
        with self.assertRaises(IntegrityError):
            pair(dict(a=yes),dict(b=yes))

    def test_independent_manifest_includes_added_bytes_and_excludes_itself(self):
        with TemporaryDirectory() as d:
            f=Path(d).resolve()
            item=f/'记录.md'
            item.write_text('虚构材料',encoding='utf-8')
            frozen=manifest(f,entries(f))
            (f/MANIFEST).write_text(frozen,encoding='utf-8')
            self.assertEqual(frozen,manifest(f,entries(f)))
            item.write_text('多了一句。',encoding='utf-8')
            self.assertNotEqual(frozen,manifest(f,entries(f)))
            (f/'循环').symlink_to(f)
            with self.assertRaises(IntegrityError):
                entries(f)
            with self.assertRaises(IntegrityError):
                manifest(f,['../记录.md'])

    def test_missing_item_or_replacement_of_affected_flag_changes_denominator(self):
        rows=[dict(id=x['id'],affected=x['case']['affected'],access=x['case']['access'])
              for x in PLAN['cells']]
        packet=dict(plan=DIGEST,rows=rows,total=30)
        validate_cells(packet,len)
        rows[0]['affected']=not rows[0]['affected']
        with self.assertRaises(IntegrityError):
            validate_cells(packet,len)
        rows[0]['affected']=not rows[0]['affected']
        packet.update(total=29,rows=rows[:-1])
        with self.assertRaises(IntegrityError):
            validate_cells(packet,len)
        packet.update(total=31,rows=rows)
        with self.assertRaises(IntegrityError):
            validate_cells(packet,len)

    def test_blank_input_must_match_actual_call_and_be_unused(self):
        request=dict(prompt='核对这份虚构原件。')
        rows=[dict(id=n,related=False,diagnostic={'a':dict(wire_input=checksum(request))},
                   edits={'b':dict(wire_input=checksum(request))}) for n in range(144)]
        blank=[dict(id=checksum([n,False,*group]),request=request,response=None)
               for n in range(144) for group in (['a'],['edit','b'])]
        validate_blanks(blank,rows)
        for change in (dict(id=blank[1]['id']),dict(response='已有答复'),dict(request={})):
            with self.subTest(change=change),self.assertRaises(IntegrityError):
                validate_blanks([dict(blank[0],**change),*blank[1:]],rows)
