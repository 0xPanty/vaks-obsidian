"""Exercise SQLite rollback and directory exclusion in disposable *processes*.

All reader calls are fixtures. No provider, real documents or permanent locks.
"""
from __future__ import annotations

import os
from pathlib import Path
import select
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase

from lab.scenario42 import Sandbox
from tests.test_ai5_work42 import Reader, explore, item, response, put, status, opened

# Shut down only the dedicated child, without Python's exception unwinding.
# The parent never imports this text and owns the temporary directory.
CHILD = """
from types import SimpleNamespace
from pathlib import Path
import os,sys
from tests.test_ai5_work42 import Reader, explore, item, response
from vaks import revision42

root = Path(sys.argv[1])
point = sys.argv[2]
s = SimpleNamespace(notes=root/'notes',run=root/'run',domain='展务')
publish = revision42.publish

def after_insert(*args):
    views,_ = publish(*args)
    assert len(views)==1
    os._exit(94)

def encounter(label,task):
    print(label,flush=True)
    if point=='submit':
        os._exit(95)
    if point=='overlap' and label=='select1':
        print('ready',flush=True)
        assert sys.stdin.readline().strip()=='continue'

if point in ('tx','revoke'):
    revision42.publish = after_insert
explore(s,Reader(response(item()),hook=encounter))
"""


class ProcessBoundaries(TestCase):
    def run_child(self,s,point,area):
        env = dict(HOME=str(area),PATH='/usr/bin:/bin:/opt/homebrew/bin',
                   LANG='en_US.UTF-8',PYTHONDONTWRITEBYTECODE='1',PYTHONNOUSERSITE='1')
        cmd = [sys.executable,'-B','-c',CHILD,str(area),point]
        with subprocess.Popen(cmd,cwd=Path(__file__).resolve().parents[1],env=env,
                              stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                              stdin=subprocess.PIPE) as proc:
            try:
                observed = b''
                if point=='overlap':
                    while b'ready\n' not in observed:
                        self.assertTrue(select.select([proc.stdout],[],[],12)[0])
                        block = os.read(proc.stdout.fileno(),250)
                        self.assertTrue(block)
                        observed += block
                    duplicate = Reader(response(item()))
                    self.assertEqual(explore(s,duplicate)['status'],'busy')
                    self.assertFalse(duplicate.log)
                out,err = proc.communicate(input=b'continue\n',timeout=24)
                self.assertEqual(proc.returncode,{'tx':94,'revoke':94,'submit':95,'overlap':0}[point],
                                 err[-700:])
                return [v for v in (observed+out).splitlines() if v!=b'ready']
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait(timeout=5)

    def exercise(self,point):
        with TemporaryDirectory(prefix='ai5-local-exit-') as tmp:
            area = Path(tmp).resolve()
            s = Sandbox(area)
            put(s,'a','本期周四交件。')
            s.sync()
            entered = self.run_child(s,point,area)
            pre = status(s)
            self.assertEqual(len(entered),pre['project']['calls'])
            if point!='overlap':
                self.assertFalse(pre['views'])
                self.assertEqual(pre['unfinished'],1)
            if point=='revoke':
                put(s,'a','本期周四交件。',status='withdrawn')
                s.sync()
            retry = Reader(response(item()))
            result = explore(s,retry)
            post = status(s,archive=True)
            self.assertFalse(retry.log)
            self.assertEqual(result['cost']['calls'],0)
            charges = post['project']
            self.assertEqual((charges['calls'],charges['fresh']), (len(entered),0))
            self.assertEqual(charges['unresolved'],int(point=='submit'))
            self.assertEqual(len(post['views']),int(point in ('tx','overlap')))
            with opened(s) as b,b._access():
                self.assertEqual(b.db.execute('PRAGMA integrity_check').fetchone()[0],'ok')
                if point!='submit':
                    self.assertEqual(b.db.execute('SELECT COUNT(*) FROM ai5_replies').fetchone()[0],0)
            return result,post

    def test_process_exit_after_view_insert_rolls_back_and_reuses_both_receipts(self):
        result,post = self.exercise('tx')
        self.assertEqual((result['cost']['reused'],result['changes'],post['unfinished']),(2,1,0))

    def test_revocation_after_exit_suppresses_cached_result(self):
        result,post = self.exercise('revoke')
        self.assertEqual((result['status'],post['project']['calls']),('empty',2))

    def test_process_exit_after_submission_does_not_reset_spending(self):
        result,post = self.exercise('submit')
        self.assertEqual(result['status'],'unconfirmed')
        self.assertIsNone(post['project']['amount'])
        self.assertIsNone(post['project']['output_bytes'])

    def test_other_process_never_enters_second_reader(self):
        result,post = self.exercise('overlap')
        self.assertEqual((result['status'],post['project']['calls']),('covered',2))
