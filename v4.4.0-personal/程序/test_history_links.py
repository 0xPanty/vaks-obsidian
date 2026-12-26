import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import history_links as links
import worklog as log

class LinkTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name).resolve()
        self.enterContext(patch.dict(os.environ, HOME=str(self.path)))
        self.v=self.path/'我的知识库'
        self.m=self.v/'04-历史记录/反馈/案例.md'
        self.m.parent.mkdir(parents=True)
        self.m.write_text('原内容')
        self.pages={'06-Wiki/集合.md':'指路 〔经历 a〕 〔经历 a〕',
                    '01-进行中/布展.md':'〔经历 a〕','03-外部资源/来源.md':'〔经历 x〕'}
    def save(self,uid,**kwargs):
        log.history(self.v,'personal',dict(op='append',events=[dict(id=uid, session=uid,role='user',text='不进提示的原话',**kwargs)]),save=True)
    def test_update_withdraw_reuse_and_other_vault(self):
        self.save('a')
        self.assertEqual(links.check_links(self.v,self.pages),[])
        self.save('b',kind='correction',replaces='a')
        changes=links.check_links(self.v,self.pages)
        self.assertEqual(len(changes),3)
        self.assertIn('核对 b',changes[1])
        self.assertNotIn('原话',str(changes))
        self.save('c',kind='withdraw',replaces='b')
        self.assertIn('撤回',links.check_links(self.v,self.pages)[2])
        other=self.path/'示例库'
        other.mkdir()
        self.assertIn('未找到',links.check_links(other,self.pages)[1])
        self.assertFalse(log.root_key(other,'personal').exists())
    def test_no_implicit_reads_and_bounds(self):
        with patch.object(log,'store',side_effect=AssertionError):
            self.assertFalse(links.check_links(self.v,{'06-Wiki/知识.md':'无经历引用'}))
            self.assertIn('上限',links.check_links(self.v,{'01-进行中/页.md':''.join('〔经历 '+str(i)+'〕' for i in range(260))})[0])
        with patch.object(log,'store',side_effect=OSError):
            self.assertIn('无法核对',links.check_links(self.v,self.pages)[0])
    def test_markdown_changes(self):
        uid=log.history(self.v,'personal',dict(op='search',terms=['原内容']))['hits'][0]['id']
        links_in_page={'06-Wiki/说明.md':'〔经历 '+uid+'〕'}
        self.assertEqual(links.check_links(self.v,links_in_page),[])
        self.m.write_text('换了另一种说法')
        self.assertIn('未找到',links.check_links(self.v,links_in_page)[1])
