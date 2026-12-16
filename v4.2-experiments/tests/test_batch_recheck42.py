"""Joint labels are properties of source packets, independent of JSON key order."""
import json
from unittest import TestCase

from lab.batch_challenge42 import study
from lab.batch_history42 import prior_hash
from lab.batch_recheck42 import HERE, recheck, replay
from vaks.initiative42 import Inquiry,PROFILE
from vaks.learning import hash_text


class BatchRecheck(TestCase):
    def test_short_and_specific_notices_and_following_the_single_note_miss(self):
        results=recheck()
        self.assertEqual(results['T']['ideas'],[])
        self.assertEqual(results['V']['ideas'],[])
        self.assertEqual(len(results['U']['ideas']),1)
        self.assertEqual(len(results['S']['ideas']),2)
        self.assertEqual([(x['calls'],x['size']) for x in results.values()],
                         [(2,3034),(7,16013),(2,3034),(3,5131)])
        self.assertIn('松门',results['S']['ideas'][1]['idea'])
        self.assertIn('X27',results['U']['ideas'][0]['idea'])

    def test_source_replies_survive_json_key_reordering(self):
        logs=json.loads((HERE/'batch_recheck42.json').read_text(encoding='utf-8'))
        for key in ('S','U'):
            for step in logs[key]:
                action=step['action']
                if step['stage']=='source':
                    action['basis']=dict(reversed(list(action['basis'].items())))
            # All joint requests must still match the original packet digests.
            self.assertTrue(replay(key,logs[key])['ideas'])

    def test_source_guide_follows_remaining_actions_and_does_not_mask_other_edits(self):
        with study(10,2) as (book,rev,_):
            task=Inquiry(book,'seed',revision=rev,**PROFILE)
            p=task.packet()
            self.assertIn('search',p['actions'])
            self.assertIn('可用 search',p['instructions'])
            self.assertEqual(hash_text(p),prior_hash(p))
            task.step(dict(action='search',query='西坪长廊如何借纸？'))
            p=task.packet()
            self.assertNotIn('search',p['actions'])
            self.assertIn('本轮不能补查',p['instructions'])
            self.assertNotEqual(prior_hash(p),hash_text(p))
            self.assertNotEqual(prior_hash(p),prior_hash(dict(p,instructions=p['instructions']+'其他改动。')))
            with self.assertRaises(ValueError):
                task.step(dict(action='search',query='可以再补一次吗？'))
