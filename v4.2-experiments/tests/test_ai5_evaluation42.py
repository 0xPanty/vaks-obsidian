"""Evidence and reporting checks on synthetic objects. No receipt folder required."""
from contextlib import redirect_stdout
from copy import deepcopy
import io
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from lab import ai5_results as review
from lab.ai5_history import freeze
from lab.ai5_meter import tally
from lab.ai5_owner import panel
from lab.ai5_wire import total
from tests.test_ai5_layers42 import row
from vaks.common import digest,canonical


def item(arm):
    passed = arm!='M1'
    return dict(packet=dict(order=['r1']),
                request=dict(question='哪天？', originals=[dict(id='r1',text='周四。')]),
                result=dict(decision='value'),
                score=dict(found=True,located=True,quoted=passed,screen=passed,
                           missing=[],missing_quote=[] if passed else ['r1']))


class ReviewChecks(TestCase):
    def test_question_types_partition_the_original_nineteen_without_recounting(self):
        def one(i):
            arms = {g:{k:True for k in ('automatic','found','body','strict','reasonable_unknown','revival')}
                    for g in review.GROUPS}
            return dict(number=i,groups=arms)
        data = {k:dict(batch_sha=review.BINDINGS[k],detail=[one(i) for i in range(1,n+1)])
                for k,n in review.COUNTS.items()}
        split = review.question_types(data)
        self.assertEqual([len(t['items']) for t in split.values()],[8,4,7])
        cases = [p for t in split.values() for p in t['items']]
        self.assertEqual(len(set(cases)),19)
        self.assertEqual(split['直接问']['counts']['strict'],[8,8,8])
        data['diary']['detail'].reverse()
        with self.assertRaisesRegex(ValueError,'task_map'):
            review.question_types(data)

    def test_only_known_charges_add_up(self):
        known = row('paid')
        pending = dict(status='sent',project='paper',stage='judge',input_sha='two',slot='open',
                       submitted=True,input_bytes=96)
        amounts = tally([dict(known,stage='judge',input_sha='one'),pending])
        self.assertEqual(amounts['input_bytes'],106)
        self.assertEqual(amounts['confirmed_only']['totalTokens'],1)
        self.assertEqual((amounts['calls'],amounts['confirmed']),(2,1))
        self.assertIsNone(amounts['output_bytes'])
        self.assertIsNone(amounts['totalTokens'])
        self.assertIsNone(total([])['amount'])
        self.assertIsNone(amounts['amount'])

    def test_equal_project_weights_and_both_directions(self):
        data = {'big':{'paired':{'M1-M0':dict(strict=10,automatic=0)}},
                'small':{'paired':{'M1-M0':dict(strict=-1,automatic=-1)}}}
        result = review.project_pairs(data)['M1-M0']
        self.assertEqual(result['strict'],dict(win=1,tie=0,loss=1))
        self.assertEqual(result['automatic'],dict(win=0,tie=1,loss=1))

    def test_annotations_apply_to_reviewed_bytes_only_and_retain_distinct_errors(self):
        name = 'fixture'
        v = {'groups':{g:item(g) for g in review.GROUPS}}
        with TemporaryDirectory() as d,patch.dict(review.NOTES,{name:[('ok ok extra','仅用于程序检查。')]}):
            p = Path(d)
            sha = freeze(p,'r',v,live=True)
            with patch.dict(review.BINDINGS,{name:digest(canonical([sha]))}):
                result = review.evaluate(name,[p/'r.json'],review.GROUPS)
                self.assertEqual(result['paired']['M1-M0']['lost_support'],[1])
                self.assertFalse(result['paired']['M1-M0']['new_errors'])
                self.assertEqual(result['paired']['L-M0']['new_errors'],[1])
                same_score = deepcopy(v)
                same_score['groups']['L']['result']['answer'] = '改变内容。'
                freeze(p,'s',same_score,live=True)
                with self.assertRaisesRegex(ValueError,'unreviewed'):
                    review.evaluate(name,[p/'s.json'],review.GROUPS)
                v['groups']['M1']['request']['originals'].reverse()
                v['groups']['M1']['request']['originals'][0]['text'] = '改成周五。'
                sha = freeze(p,'drift',v,live=True)
                with patch.dict(review.BINDINGS,{name:digest(canonical([sha]))}):
                    with self.assertRaisesRegex(ValueError,'paired_evidence'):
                        review.evaluate(name,[p/'drift.json'],review.GROUPS)

    def test_panel_does_not_need_live_models_or_implicit_sync(self):
        with TemporaryDirectory() as d,redirect_stdout(io.StringIO()),patch('lab.ai5_wire._live') as live:
            root = Path(d)/'manual'
            with self.assertRaises(ValueError):
                panel('status',root)
            before = panel('init',root)
            self.assertEqual(len(before['uncovered']),6)
            self.assertTrue(panel('pause',root)['paused'])
            self.assertEqual(panel('study',root)['project']['calls'],0)
            self.assertFalse(panel('resume',root)['paused'])
            self.assertEqual(panel('archive',root)['batch'],before['batch'])
            self.assertTrue(panel('cancel',root)['paused'])
            (root/'notes'/'z.md').write_text('意外材料。')
            with self.assertRaisesRegex(ValueError,'原件已变化'):
                panel('study',root)
            live.assert_not_called()
