"""A live host must see the same packets as the local, disposable replays."""
import json
from pathlib import Path
import subprocess
import sys
from unittest import TestCase

from lab.batch_history42 import prior_hash
from lab.try_batch42 import trial,replay,replay_large,replay_transfer
from vaks.initiative42 import NO_AUTHORITY


def client(rows):
    return subprocess.run([sys.executable,'-B','-m','lab.try_batch42','--live'],
                          input=''.join(json.dumps(row,ensure_ascii=False)+'\n' for row in rows),
                          text=True,capture_output=True,timeout=35)


class BatchHost(TestCase):
    def test_both_verified_readings_use_real_live_protocol(self):
        for name,verify in [('batch_live42.json',replay),('batch_large42.json',replay_large),
                            ('batch_transfer42.json',replay_transfer)]:
            with self.subTest(name=name):
                path=Path(__file__).parents[1]/'lab'/name
                record=json.loads(path.read_text(encoding='utf-8'))
                out=client([record['input']]+[step['action'] for step in record['steps']])
                self.assertEqual(out.returncode,0,out.stderr)
                rows=[json.loads(line) for line in out.stdout.splitlines()]
                for request,step in zip(rows[:-1],record['steps'],strict=True):
                    self.assertEqual(request['stage'],step['stage'])
                    self.assertEqual(prior_hash(request['request']),step['packet_sha256'])
                    if step['stage']=='source':
                        self.assertNotIn('search',request['request']['actions'])
                        self.assertIn('本轮不能补查',request['request']['instructions'])
                    self.assertNotIn('relative_path',str(request))
                    self.assertNotIn('doc_id',str(request))
                result=rows[-1]['result']
                self.assertEqual(result,verify()['output'])
                self.assertFalse(result['approved_count'])
                self.assertFalse(any(result[key] for key in NO_AUTHORITY))
                for k in ('ticket','ledger','checksum','generation','revision'):
                    self.assertNotIn('"'+k+'"',json.dumps(result))

    def test_first_batch_works_and_skip_makes_no_fake_fact(self):
        data=dict(old=[],arrivals=['空地适合练习排球。','花园里有两棵水杉。'])
        for mode in ('active','fixed','wide'):
            result=trial(dict(data,method=mode),lambda stage,p:dict(action='skip',reason='缺少联系。'))
            self.assertEqual(result['status'],'complete')
            self.assertEqual(result['groups'],[])
            self.assertEqual(result['calls'],dict(source=2))

    def test_invalid_or_short_stream_fails_without_exposing_error_or_approving(self):
        basic=dict(old=[],arrivals=['集合日为周日。','预计有五个人参加。'])
        for data in [dict(basic,path='不可自选目录'),dict(basic,page_size=True),dict(basic,method='auto'),
                     dict(basic,arrivals=['只有一份']),dict(basic,updates=['新文']*9),
                     dict(basic,arrivals=['来电 test@example.org','这份未获授权。'])]:
            with self.assertRaises(ValueError):
                trial(data,self.fail)
        out=client([basic,dict(action='approve',reason='不可输出的原因')])
        self.assertNotEqual(out.returncode,0)
        self.assertNotIn('不可输出的原因',out.stdout)
        end=json.loads(out.stdout.splitlines()[-1])['result']
        self.assertEqual(end['status'],'incomplete')
        self.assertFalse(end['groups'] or end['approved_count'])
