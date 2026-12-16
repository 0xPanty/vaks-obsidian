"""Exercise the foreground API and the actual newline-delimited reader process."""
from datetime import datetime
import json
import subprocess
import sys
import unittest

from lab.discovery_cases42 import PILOT, load
from lab.scenario42 import sandbox
from lab.try_discovery42 import replay
from lab.bridge42 import replay as bridges
from tests.test_discovery42 import opened
from tests.test_revisit42 import question, read, STEPS
from vaks.ai3 import run
from vaks.common import VAULT_TZ


class EntryTests(unittest.TestCase):
    def test_link_fills_spare_slot_only_on_genuine_transfer_examples(self):
        rows = bridges()
        for k in ('loom','echo'):
            case = rows[k]
            self.assertEqual(case['writer']['kinds'], ['transfer'])
            self.assertEqual(case['direct']['draft']['action'],'unknown')
            self.assertEqual(case['linked']['added'],['a'])
            self.assertTrue(case['same'])
            self.assertEqual(case['linked']['draft']['action'],'trial')
            self.assertEqual(case['linked']['draft'],case['all']['draft'])
            self.assertEqual(len(case['linked']['selected']),3)
        control = rows['false']
        self.assertFalse(control['linked']['added'])
        self.assertTrue(all(control[m]['draft']['action']=='unknown'
                            for m in ('direct','linked','all')))

    def test_same_batch_exception_and_irrelevant_question_are_both_kept(self):
        x = replay()
        self.assertEqual(x['status'],'complete')
        self.assertEqual(x['sources'],14)
        self.assertEqual(x['cost']['calls'],4)
        self.assertEqual(x['state'],'unverified')
        self.assertEqual(x['added']+x['displaced'], [])
        self.assertEqual(set(x['normal']),set(x['selected']))
        proposal, question_seed = x['proposals']
        self.assertEqual(question_seed['kind'],'question')
        self.assertEqual(set(proposal['sources'].values()),{'ok','notice','plan','dock'})
        self.assertIn('自备纸张',x['draft']['answer'])
        self.assertEqual(len(x['draft']['quotes']),2)

    def test_source_first_find_never_calls_reader_or_swaps(self):
        story = PILOT['07']
        with sandbox() as s:
            load(s,story)
            with opened(s) as b:
                req = dict(operation='find',question=story.question, purpose='creative')
                row = run(b,req,self.fail)
                self.assertEqual(row['cost']['calls'],0)
                self.assertFalse(row['displaced'])
                self.assertIn('a',row['direct'])
                self.assertIn('e',row['direct'])
                self.assertLessEqual(row['chars'],640)
                for change in [dict(operation='approve'), dict(operation='sync'), dict(allow_swap=True),
                               dict(recheck=True), dict(mode='sketch')]:
                    with self.assertRaises(ValueError):
                        run(b,req|change,self.fail)

    def test_real_process_two_syncs_no_index_or_card_writes(self):
        with sandbox(day=str(datetime.now(VAULT_TZ).date())) as s:
            s.put('e','纸艺课没有说明纸张尺寸和用量。')
            rev = s.sync(bootstrap=True)['revision']
            def step(req, response=None, success=True):
                args = [sys.executable,'-B','-m','vaks.ai3','--run',str(s.run),'--domain',s.domain]
                data = [req] if response is None else [req,response]
                result = subprocess.run(args,text=True, capture_output=True,timeout=30,
                                        input=''.join(json.dumps(row)+'\n' for row in data))
                self.assertEqual(result.returncode,0 if success else 1,result.stderr)
                rows = [json.loads(row) for row in result.stdout.splitlines()]
                self.assertEqual(len(rows),len(data))
                if response is not None:
                    self.assertNotIn(str(s.notes), str(rows[0]['request']))
                return rows[-1]['result']
            old = step(dict(operation='discover',revision=rev),question({}))
            self.assertEqual(old['status'],'complete')
            self.assertFalse(old['links'])
            self.assertEqual(old['report']['findings'][0]['kind'],'question')
            self.assertEqual(s.call('status')['revision'],rev)
            s.put(*STEPS[1])
            r2 = s.sync()['revision']
            ans = read({'extra':{'X1':{'text':STEPS[1][1]}}})
            alert = step(dict(operation='revisit',report=old['report'],index=0),ans)
            self.assertEqual(alert['status'],'possible_lead')
            req = dict(operation='find',question='纸艺课用多大的纸？')
            info = step(req)
            tag = next(k for k,v in info['materials'].items() if '二十厘米' in v['text'])
            reply = dict(action='answer', answer='方纸边长二十厘米。',quotes={tag:'边长二十厘米'})
            draft = step(req|dict(operation='ask'),reply)
            self.assertEqual(draft['status'],'unverified')
            self.assertFalse(draft['fact_authority'])
            self.assertFalse(s.call('status')['cards'])
            self.assertEqual(s.call('status')['revision'],r2)
            self.assertEqual(step(dict(operation='approve'),success=False)['status'],'unavailable')
            self.assertEqual(step(dict(operation='discover',revision=rev),success=False)['status'],
                             'unavailable')
            self.assertEqual(len(list(s.notes.glob('*.md'))),2)
