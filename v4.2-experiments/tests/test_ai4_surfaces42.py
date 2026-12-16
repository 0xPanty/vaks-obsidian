"""AI4 actual presentation, deferred ticket, raw dump and multi-issue boundaries."""
from datetime import datetime
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase

from lab import ai4_plan as F
from lab.ai4_review import inspect
from lab.ai4_safety import Meter, opened, prepare, write
from lab.scenario42 import sandbox
from tests.test_ai4_views42 import start
from vaks import ai4
from vaks.common import VAULT_TZ
from vaks.portable import backup


QUESTIONS=[dict(question=q,scope=dict(project=p))
           for q,p in ((F.ASK_CONTROL,F.CONTROL),(F.ASK,F.TOPIC))]


class Surfaces(TestCase):
    def test_ordinary_edit_does_not_close_the_export_of_a_clean_bank(self):
        with sandbox() as s, TemporaryDirectory() as d:
            prepare(s,'restore','normal')
            write(s,'desk',F.OTHER+'副本两套。',project=F.CONTROL)
            s.sync()
            target=Path(d)/'plain'
            backup(s.run,target)
            self.assertTrue(target.is_dir())

    def test_interleave_recomputes_only_second_issue(self):
        with sandbox() as s:
            prepare(s,'restore','normal')
            q=dict(operation='ask_many',items=QUESTIONS)
            def interpose(p):
                if p['question']==F.ASK and '统一取消' not in str(p):
                    write(s,'stop',F.CANCEL)
                    s.sync()
                return inspect(p)
            meter=Meter(interpose)
            with opened(s) as book:
                r=ai4.run(book,q,meter)
                v=ai4.present(book,r)
                self.assertEqual([p['question'] for p in meter.ins],[F.ASK_CONTROL,F.ASK,F.ASK])
                self.assertEqual([x['result'] for x in v['items']],['value','deny'])
                self.assertIn('柳桥',v['items'][0]['answer'])
                self.assertEqual(sum(b.get('calls',0) for b in r['bills']),3)
                self.assertGreater(r['items'][0]['checked_at'],r['items'][0]['revision'])

    def test_q_and_status_are_bound_to_the_deferred_display(self):
        with sandbox() as s:
            prepare(s,'access','normal')
            with opened(s) as book:
                q=dict(operation='ask',question=F.ASK,scope=dict(project=F.TOPIC))
                r=ai4.run(book,q,inspect)
                self.assertIn(F.TOKEN,str(ai4.present(book,r)))
                self.assertNotIn(F.TOKEN,str(ai4.present(book,dict(r,draft={'answer':'无需依据'}))))
                s.remove('list')
                s.sync()
                self.assertNotIn(F.TOKEN,str(ai4.present(book,r)))
                write(s,'list',F.YES+F.TOKEN+'。',title=F.TITLE)
                s.sync()
                self.assertNotIn(F.TOKEN,str(ai4.present(book,r)))

    def test_raw_backup_is_not_a_way_to_read_removed_material(self):
        with sandbox() as s, TemporaryDirectory() as d:
            one,_=start(s,case='access')
            s.remove('list')
            s.sync()
            for history in (True,False):
                target=Path(d)/('bundle'+str(history))
                with self.assertRaises(ValueError):
                    backup(s.run,target,include_history=history)
                self.assertFalse(target.exists())
            with opened(s,write=True) as book:
                for op in ('links','entries','marks','impact'):
                    with self.assertRaises(ValueError):
                        book.ws.invoke(op,{})
                for op in ('history','export'):
                    r=ai4.run(book,dict(operation=op,experimental=True,chain=one['chain']),self.fail)
                    v=ai4.present(book,r)
                    self.assertEqual(v['items'],[])
                    self.assertNotIn(F.TOKEN,str(v))
                r=ai4.run(book,dict(operation='find',question=F.ASK_CONTROL),self.fail)
                self.assertIn('柳桥',str(ai4.present(book,r)))
                self.assertNotIn(F.TOKEN,str(ai4.present(book,r)))

    def test_actual_cli_structured_review_and_failed_callback(self):
        with sandbox(day=str(datetime.now(VAULT_TZ).date())) as s:
            prepare(s,'restore','normal')
            q=dict(operation='ask',question=F.ASK,scope=dict(project=F.TOPIC))
            with opened(s) as b:
                reader=Meter(inspect)
                ai4.run(b,q,reader)
            for ok in (False,True):
                reply=reader.outs[0] if ok else dict(action='unknown',answer='肯定可以。',quotes={})
                process=subprocess.run([sys.executable,'-B','-m','vaks.ai4','--run',str(s.run),
                                        '--domain',s.domain],text=True,capture_output=True,
                                       input=''.join(json.dumps(v)+'\n' for v in (q,reply)),timeout=30)
                self.assertEqual(process.returncode,0 if ok else 1,process.stderr)
                request,out=[json.loads(line) for line in process.stdout.splitlines()]
                self.assertEqual(request['request'],reader.ins[0])
                self.assertNotIn('肯定可以',str(out))
                self.assertNotIn(str(s.notes),str(request))
                if ok:
                    self.assertEqual(out['result']['result'],'allow')
                else:
                    self.assertEqual(out['result']['status'],'unavailable')
