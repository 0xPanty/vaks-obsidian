"""Use real storage, review, approval and writes to isolated files. Stub only the model."""
import contextlib,io
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from subprocess import CompletedProcess
import start
import history_links
from vaks.wiki_start import init_vault
from worklog import history

class SelectedToWiki(unittest.TestCase):
    def setUp(self):
        root=Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ,HOME=str(root),TMPDIR=str(root)))
        self.v=root/'测试库'
        init_vault(self.v)
        self.s=root/'留档'
        self.wiki=self.v/'06-Wiki/交付.md'
        self.wiki.write_text('保留旧判断。')
        (self.v/'04-历史记录/反馈/不相关.md').write_text('不相关内容')
        self.event(dict(id='alpha',session='a',role='assistant',text='北门预约须确认'))
        self.answer='保留旧判断。待核对预约。〔经历 alpha〕'
        self.edit_after_preview=False
        self.enterContext(patch.object(start,'find_codex',return_value='simulated'))
        self.proc=self.enterContext(patch.object(start.subprocess,'run',side_effect=self.model))
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
    def event(self,record):
        return history(self.v,'personal',dict(op='append',events=[record]),save=True)
    def correct(self):
        self.event(dict(id='beta',session='b',role='user',text='移到大厅',kind='correction',replaces='alpha'))
    def model(self,cmd,cwd,input,**kw):
        self.assertIn('workspace-write',cmd)
        self.assertIn('北门预约须确认',input)
        self.assertIn('〔经历 alpha〕',input)
        self.assertNotIn('不相关内容',input)
        self.assertFalse((cwd/'04-历史记录/反馈/不相关.md').exists())
        (cwd/'06-Wiki/交付.md').write_text(self.answer)
        if self.edit_after_preview:
            self.correct()
        return CompletedProcess(cmd,0,stdout='仅供演练',stderr='')
    def do(self,consent='AI',apply='写入'):
        with patch('builtins.input',side_effect=['北门','1','整理','确认集合地点',consent,apply]):
            start.recall(self.v,self.s)
    def test_propose_then_update(self):
        self.do()
        self.assertEqual(self.wiki.read_text(),self.answer)
        self.assertTrue(self.s.exists())
        self.correct()
        alerts=history_links.check_links(self.v,start._capture(self.v).bodies)
        self.assertIn('核对 beta',str(alerts))
        self.assertEqual(self.wiki.read_text(),self.answer)
    def test_stale_after_generation(self):
        self.edit_after_preview=True
        with self.assertRaisesRegex(ValueError,'经历已变'):
            self.do()
        self.assertEqual(self.wiki.read_text(),'保留旧判断。')
    def test_decline_or_no_model(self):
        self.do(consent='')
        self.proc.assert_not_called()
        self.do(apply='')
        self.proc.assert_called_once()
        self.assertEqual(self.wiki.read_text(),'保留旧判断。')
    def test_unlinked_or_unseen_source(self):
        for body in ('内容遗漏了来源。','损坏的引用〔经历 alpha〕〔经历 beta〕'):
            self.answer=body
            with self.assertRaisesRegex(ValueError,'未正确引用'):
                self.do()
            self.assertEqual(self.wiki.read_text(),'保留旧判断。')

    def test_next_page_and_back(self):
        for k in range(6):
            self.event(dict(id='x'+str(k),session='one',role='user',text='北门'+str(k)))
        with patch('builtins.input',side_effect=['北门','6','3','6','2','']):
            start.recall(self.v,self.s)
        self.proc.assert_not_called()
