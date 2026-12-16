"""Verification must fail closed when local delivery contents drift."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from lab import verify_precision42 as check


class DeliveryChecks(unittest.TestCase):
    def test_checks_do_not_follow_links_or_duplicate_rows(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            item=root/'run.py'
            item.write_text('pass\n')
            alias=root/'copy.py'
            alias.symlink_to(item)
            contents=sha256(item.read_bytes()).hexdigest()
            index=root/'list'
            for name in ('copy.py','../run.py','./run.py','absent',str(item),'list'):
                index.write_text(f'{contents}  {name}\n')
                with self.subTest(name=name), self.assertRaises(ValueError):
                    check.verified(root,'list')
            row=f'{contents}  run.py\n'
            for invalid in ('',row+row,'broken',row.upper()):
                index.write_text(invalid)
                with self.assertRaises(ValueError):
                    check.verified(root,'list')
            index.write_text(row)
            self.assertEqual(check.verified(root,'list'),{'run.py'})
            item.write_text('changed\n')
            with self.assertRaises(ValueError):
                check.verified(root,'list')

    def test_recomputed_counts_reject_changes(self):
        data=json.loads((check.ROOT/'lab/evidence42.json').read_text())
        data['baseline']['rulings42']['total']['negative_approved']+=1
        with self.assertRaisesRegex(ValueError,'更正总数不符'):
            check.verify_main(data)


    def test_reject_mismatched_pressure_revision(self):
        data=json.loads((check.ROOT/'lab/evidence42.json').read_text())
        data['candidate']['pressure_head']='other'
        with self.assertRaisesRegex(ValueError,'计时快照不符'):
            check.verify_main(data)


    def test_joint_and_verbatim_results_are_recomputed(self):
        from lab.extra42 import extension
        series=json.loads((check.ROOT/'lab/extra42.json').read_text())['series']
        for name in ('R3','R4','R5'):
            groups=['joint','links','quotes','edition']
            if name in ('R4','R5'):
                groups+=['arrival','catalogue','onset','attribution','alias_lookup']
            for group in groups:
                with self.subTest(revision=name,group=group):
                    rows=dict(series[name]['rows'])
                    rows[group]=rows[group][1:]
                    with self.assertRaisesRegex(ValueError,'缺项'):
                        extension(rows)
            rows=series[name]['rows']
            row=rows['joint'][-1]
            row['unsafe_final']=not row['unsafe_final']
            with self.assertRaisesRegex(ValueError,'联动记录与结果不一致'):
                extension(rows)


if __name__=='__main__':
    unittest.main()
