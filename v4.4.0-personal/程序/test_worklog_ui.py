"""Use real history and note file access, intercept only the final model call."""
import os
import json
import tempfile
from pathlib import Path
from unittest.mock import patch
import unittest
import contextlib,io
from subprocess import CompletedProcess
import start
import worklog
import 工作经历
from test_history_adapters import _orca,_codex

class ExperienceUI(unittest.TestCase):
    def setUp(self):
        t=tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        d=Path(t.name).resolve()
        env=patch.dict(os.environ,HOME=str(d),TMPDIR=str(d))
        env.start()
        self.addCleanup(env.stop)
        self.v=d/'实验'
        self.s=d/'state'
        from vaks.wiki_start import init_vault
        init_vault(self.v)
        self.notes=self.v/'04-历史记录/反馈'
        (self.notes/'反馈.md').write_text('仅原目录可见！')
    def test_excerpt_excludes_other_feedback(self):
        text='甲'*5900+'红帽站点'
        worklog.history(self.v,'personal',dict(op='append',events=[dict(id='x',role='user',text=text,session='z')]),save=True)
        self.assertEqual(start.current_event(self.v,'x')['text'],text)
        def fake(argv,cwd,input,**kw):
            self.assertIn('红帽站点',input)
            self.assertNotIn('仅原目录可见',input)
            self.assertFalse((cwd/'04-历史记录/反馈/反馈.md').exists())
            self.assertIn('read-only',argv)
            return CompletedProcess(argv,0,stdout='done',stderr='')
        console=io.StringIO()
        with patch.object(start,'find_codex',return_value='mock'),patch.object(start.subprocess,'run',side_effect=fake) as m,patch(
             'builtins.input',side_effect=['红帽站点','1','5','带片段','任务','AI']),contextlib.redirect_stdout(console):
            start.recall(self.v,self.s)
        m.assert_called_once()
        self.assertIn('［命中］',console.getvalue())
    def test_import_preview_and_replay(self):
        for make in (_orca,_codex):
            with patch.object(工作经历.notes,'root',return_value=self.v),contextlib.redirect_stdout(io.StringIO()) as s:
                self.assertEqual(工作经历.execute('manual',stream=io.BytesIO(json.dumps(make()).encode())),0)
                q=dict(op='append',events=json.loads(s.getvalue())['events'])
                before=worklog.history(self.v,'personal',dict(op='describe'))['through']
                self.assertEqual(worklog.history(self.v,'personal',q,save=True)['head'],before+2)
                self.assertEqual(worklog.history(self.v,'personal',q,save=True)['repeated'],2)
    def test_local_menu_does_not_send(self):
        with patch.object(start.subprocess,'run') as proc,patch('builtins.input',side_effect=['原目录','1','']),contextlib.redirect_stdout(io.StringIO()) as s:
            start.recall(self.v,self.s)
        proc.assert_not_called()
        self.assertIn('仅原目录可见',s.getvalue())
