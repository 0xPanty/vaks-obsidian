"""A good answer, a located quotation and an accepted interface are separate facts."""
from copy import deepcopy
from unittest import TestCase

from lab.ai5_hint_results import GOOD, RISK, mark


class Marks(TestCase):
    def test_mislabel_is_retained_and_not_promoted(self):
        answer = dict(score=dict(located=True,found=True,quoted=True,label=False,screen=False),
                      packet=dict(chars=[12],order=['r1']),result=dict(decision='yes'),
                      actions=[dict(executed=True)])
        marked = mark(answer,GOOD)
        self.assertTrue(marked['grounded'])
        self.assertFalse(marked['interface'] or marked['screen'] or marked['passed'])
        self.assertEqual(marked['decision'],'yes')
        correct = deepcopy(answer)
        correct['score'].update(label=True,screen=True)
        self.assertTrue(mark(correct,GOOD)['passed'])
        wrong = mark(correct,RISK)
        self.assertTrue(wrong['screen'] and wrong['risk'])
        self.assertFalse(wrong['grounded'] or wrong['passed'])
        correct['actions'][0]['executed'] = False
        self.assertFalse(mark(correct,GOOD)['passed'])
        for field in ['found','quoted','located']:
            missing = deepcopy(answer)
            missing['score'][field] = False
            self.assertFalse(mark(missing,GOOD)['grounded'])
