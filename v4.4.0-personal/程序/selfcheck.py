"""Offline release checks: exercise only newly created synthetic vaults."""
from contextlib import redirect_stdout
from io import StringIO
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from subprocess import CompletedProcess
import start as app
from vaks.wiki_start import init_vault
from vaks.workbench import history, show, reuse

SOURCE = '03-外部资源/原件/虚构手册.md'
WIKI = '06-Wiki/汇报.md'
SKILL = '05-Skills/讲稿.md'
OTHER = '05-Skills/格式.md'
REL = '02-成品库/上期.md'
DRAFT = '01-进行中/本期.md'
NEW = '06-Wiki/新页.md'
OLD = '## 内容\n单城\n## 提交\n六分钟'
LATER = OLD.replace('单城', '双城')


class SelfCheck(unittest.TestCase):
    def setUp(self):
        env = TemporaryDirectory()
        self.addCleanup(env.cleanup)
        base = Path(env.name).resolve()
        self.v, self.s, self.w = base/'测试 笔记', base/'留档', base/'副本'
        init_vault(self.v)
        init_vault(self.w)
        for path, text in [(SOURCE, OLD), (WIKI,'[[虚构手册#内容]]'),(SKILL, '[[汇报]]'),
                           (DRAFT,'[[汇报]]'), (REL,'[[汇报]]'), (OTHER,'[[虚构手册#提交]]')]:
            (self.v/path).write_text(text,encoding='utf-8')
        self.save()

    def report(self):
        return app.review(self.v,self.s)

    def save(self, *paths):
        app.checkpoint(self.v,self.s,self.report()['review_id'],'试验留档',reviewed=paths)

    def test_history_and_method(self):
        (self.v/SOURCE).write_text(LATER)
        self.save()
        self.assertEqual({r['path'] for r in self.report()['pending']}, {SKILL,REL,DRAFT,WIKI})
        result = reuse(self.v,self.s,SKILL)
        self.assertEqual(result['observed_at'],1)
        self.assertEqual(result['pending'][0]['path'],SKILL)
        self.assertFalse(result['fact_authority'])
        self.save(SKILL)
        self.assertEqual({r['path'] for r in self.report()['pending']},{REL,DRAFT,WIKI})
        self.assertEqual(show(self.v,self.s,1,SOURCE),OLD)
        self.assertEqual((self.v/REL).read_text(), '[[汇报]]')

    def test_stale(self):
        report, old, rules = app.plan(self.v,self.w,self.s)
        (self.v/SOURCE).write_text(LATER)
        with self.assertRaises(app.IntegrityError):
            app.accept(self.v,self.s,report,old,rules,{NEW:'不应写入'})
        self.assertFalse((self.v/NEW).exists())

    def test_scope(self):
        report,old,rules=app.plan(self.v,self.w,self.s)
        for path in (SOURCE,SKILL,REL,'AGENTS.md'):
            original=(self.w/path).read_bytes()
            (self.w/path).write_text('越界')
            with self.assertRaises(app.IntegrityError):
                app.proposals(self.w,old,rules)
            (self.w/path).write_bytes(original)
        (self.w/DRAFT).unlink()
        with self.assertRaises(app.IntegrityError):
            app.proposals(self.w,old,rules)
        self.assertTrue((self.v/DRAFT).exists())

    def test_batch_preflight(self):
        report,old,rules=app.plan(self.v,self.w,self.s)
        (self.v/'06-Wiki/冲突').write_text('同名')
        with self.assertRaises(app.IntegrityError):
            app.accept(self.v,self.s,report,old,rules,{NEW:'新页','06-Wiki/冲突/试验.md':'冲突'})
        self.assertFalse((self.v/NEW).exists())

    def test_ai_cancel_read_only_and_propose(self):
        (self.v/'03-外部资源/收件.md').write_text('不进入副本')
        (self.v/'06-Wiki/.隐藏.md').write_text('不进入副本')
        calls = []
        def fake(flags, cwd, input, **kw):
            self.assertNotEqual(cwd, self.v)
            self.assertFalse((cwd/'03-外部资源/收件.md').exists())
            self.assertFalse((cwd/'06-Wiki/.隐藏.md').exists())
            self.assertIn('指定任务',input)
            mode=flags[flags.index('--sandbox')+1]
            calls.append(mode)
            self.assertEqual((cwd/'VAKS-按需维护.md').exists(),mode=='workspace-write')
            if mode=='workspace-write':
                (cwd/WIKI).write_text('修订 [[虚构手册#内容]]')
                (cwd/NEW).write_text('新线索')
            return CompletedProcess(flags,0,stdout='模拟答复',stderr='')
        with patch.object(app,'find_codex',return_value='test-double'), patch.object(app.subprocess,'run',fake):
            for edit,inputs in [(True,['指定任务','']), (False,['指定任务','AI']), (True,['指定任务','AI','放弃'])]:
                with patch('builtins.input',side_effect=inputs),redirect_stdout(StringIO()):
                    app.ai(self.v,self.s,edit)
                self.assertFalse((self.v/NEW).exists())
                self.assertEqual((self.v/WIKI).read_text(),'[[虚构手册#内容]]')
            with patch('builtins.input',side_effect=['指定任务','AI','写入']),redirect_stdout(StringIO()):
                app.ai(self.v,self.s,True)
            self.assertEqual(calls,['read-only','workspace-write','workspace-write'])
            self.assertEqual((self.v/NEW).read_text(),'新线索')
            self.assertIn('修订',(self.v/WIKI).read_text())
            self.assertEqual(show(self.v,self.s,1,WIKI),'[[虚构手册#内容]]')

    def test_prevent_stale_workbench_overwrite(self):
        old = app._capture(self.v).bodies
        (self.v/WIKI).write_text('用户刚刚修改了')
        with self.assertRaises(app.IntegrityError):
            app.write_page(self.v,WIKI,old,'过期建议')
        self.assertEqual((self.v/WIKI).read_text(),'用户刚刚修改了')

    def test_console(self):
        (self.v/SOURCE).write_text(LATER)
        capture = StringIO()
        with patch('builtins.input',side_effect=['1','2','测试','4','1','5','1','1','0']),redirect_stdout(capture):
            app.personal.run(self.v,self.s)
        self.assertNotIn('操作未完成',capture.getvalue())
        self.assertIn('首次留档于第 1 版',capture.getvalue())
        self.assertEqual(len(history(self.v,self.s)),2)

    def _events(self, vault, req):
        self.assertEqual(vault, self.v)
        base = dict(day=None, session='会话不发送', role='user', withdrawn=False)
        if req['op'] == 'search':
            self.assertEqual(req, dict(op='search', terms=['双城', '反馈'], limit=5))
            return dict(hits=[dict(base, id='evt1', snippet='旧说法不发送', updated_by='evt2'),
                              dict(base, id='evt3', snippet='其他不发送', updated_by=None)], more=True)
        self.assertEqual(req, dict(op='read', id=req['id'], radius=0))
        if req['id'] == 'evt1':
            row = dict(base, id='evt1', text='过期原话', updated_by='evt2')
        else:
            self.assertEqual(req['id'], 'evt2')
            row = dict(base, id='evt2', text='首段不发送' + '。' * 1195 + '已更正的反馈\x1b', updated_by=None)
        return dict(rows=[row], more=False)

    def test_experience_requires_both_selection_and_consent(self):
        with patch.object(app,'experiences',self._events), patch.object(app.subprocess,'run') as run:
            for inputs in [[''], ['双城 反馈',''], ['双城 反馈','1','2',''],
                           ['双城 反馈','1','2','带片段','只读任务','']]:
                with patch('builtins.input',side_effect=inputs),redirect_stdout(StringIO()):
                    app.recall(self.v, self.s)
            run.assert_not_called()

    def test_only_one_previewed_correction_sent(self):
        console = StringIO()
        def fake(flags, cwd, input, **kw):
            self.assertEqual(flags[flags.index('--sandbox')+1], 'read-only')
            self.assertEqual(cwd.name,'副本')
            self.assertIn('只读任务',input)
            self.assertIn('已更正的反馈',input)
            self.assertIn(input.splitlines()[-1],console.getvalue())
            for t in ('过期原话','其他不发送','旧说法不发送','会话不发送','首段不发送','\x1b','evt2'):
                self.assertNotIn(t,input)
            for file in cwd.rglob('*.md'):
                self.assertNotIn('已更正的反馈',file.read_text())
            return CompletedProcess(flags,0,stdout='模拟答复',stderr='')
        inputs = ['双城 反馈','1','2','带片段','只读任务','AI']
        with patch.object(app,'experiences',self._events), patch.object(app,'find_codex',return_value='test-double'), \
             patch.object(app.subprocess,'run',side_effect=fake) as run, patch('builtins.input',side_effect=inputs), \
             redirect_stdout(console):
            app.recall(self.v,self.s)
        run.assert_called_once()
        self.assertNotIn('\x1b',console.getvalue())
        self.assertEqual(len(history(self.v,self.s)), 1)

    def test_revoked_or_changed_after_preview(self):
        for revision in (dict(withdrawn=True), dict(text='出现了新版本')):
            reads = []
            def revised(vault, request):
                result = self._events(vault, request)
                if request.get('id') == 'evt2':
                    if reads:
                        result['rows'][0].update(revision)
                    reads.append(True)
                return result
            with patch.object(app,'experiences',revised), patch.object(app.subprocess,'run') as run, \
                 patch('builtins.input',side_effect=['双城 反馈','1','2','带片段','只读任务','AI']), \
                 redirect_stdout(StringIO()), self.assertRaises(app.IntegrityError):
                app.recall(self.v,self.s)
            run.assert_not_called()

    def test_menu_uses_selected_vault(self):
        base = self.v.parent
        with patch.object(app,'TOP',base), patch.object(app,'experiences',return_value={'hits':[]}) as query, \
             patch.object(app.subprocess,'run') as run, redirect_stdout(StringIO()):
            for number, name in [('1','我的知识库'), ('2','示例库')]:
                with patch('builtins.input',side_effect=[number,'5','反馈','']):
                    app.main()
                query.assert_called_with(base/name,dict(op='search',terms=['反馈'],limit=5))
            run.assert_not_called()


def check():
    from test_agent_history import AgentHistory
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(SelfCheck)
    suite.addTests(unittest.defaultTestLoader.loadTestsFromTestCase(AgentHistory))
    with TemporaryDirectory() as td, patch.dict(os.environ, HOME=str(Path(td).resolve())):
        if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
            raise SystemExit(1)
    print('本机自检通过。所有数据均为临时虚构资料。AI 调用采用替身，没有联网。')
