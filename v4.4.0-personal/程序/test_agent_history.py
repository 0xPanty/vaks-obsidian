"""Offline personal workbench tests. Never launch a model or open a real vault."""
from contextlib import redirect_stdout
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import tomllib
import unittest
from unittest.mock import patch

import start as app
from vaks.wiki_start import init_vault
import history_links
import history_mcp
import worklog


class AgentHistory(unittest.TestCase):
    question = '  上次的展览为什么调整？  '
    reply = '  请核对展览的最新安排。\n第二行。\n'

    def setUp(self):
        td = TemporaryDirectory()
        self.addCleanup(td.cleanup)
        home = Path(td.name).resolve()
        self.enterContext(patch.dict(os.environ, HOME=str(home), TMPDIR=str(home)))
        top = home/'含 空格和"引号"'
        program = top/'程序'
        program.mkdir(parents=True)
        (program/'history_mcp.py').touch()
        self.enterContext(patch.multiple(app, TOP=top, APP=program))
        self.v, self.demo = top/'我的知识库', top/'示例库'
        self.state = top/'本机历史'/self.v.name
        for vault in (self.v, self.demo):
            init_vault(vault)
            (vault/'04-历史记录/反馈/不进副本.md').write_text('只留在反馈原处')
            (vault/'06-Wiki/说明.md').write_text('展览说明')
        self.links = self.enterContext(patch.object(history_links, 'check_links', wraps=history_links.check_links))
        self.enterContext(patch.object(app, 'find_codex', return_value='offline-double'))
        self.proc = self.enterContext(patch.object(app.subprocess, 'run', side_effect=self.fake))
        self.output = self.enterContext(redirect_stdout(StringIO()))
        self.final = None
        self.returncode = 0
        self.expected = self.v

    def fake(self, flags, cwd, input, **kw):
        self.assertEqual(flags[:2], ['offline-double', 'exec'])
        self.assertEqual(flags[-1], '-')
        self.assertEqual(flags[flags.index('--sandbox')+1], 'read-only')
        self.assertEqual(flags[flags.index('-C')+1], str(cwd))
        self.assertIn('--ephemeral', flags)
        self.assertIn('--ignore-user-config', flags)
        self.assertNotIn('--trust', flags)
        self.assertEqual(kw['stdout'], subprocess.DEVNULL)
        self.assertEqual(kw['stderr'], subprocess.DEVNULL)
        config = tomllib.loads('\n'.join(flags[i+1] for i,k in enumerate(flags) if k=='-c'))
        self.assertEqual(config['web_search'], 'disabled')
        self.assertEqual(config['mcp_servers'], dict(vaks_history=dict(required=True,
            command=sys.executable, args=['-I','-S','-B',str(app.APP/'history_mcp.py'),
                                          '--身份','agent','--库', self.expected.name])))
        self.assertIn('history_trace', input)
        self.assertTrue(input.endswith(self.question))
        self.assertNotIn(self.question, str(flags))
        self.assertNotIn('不进副本', input)
        self.assertNotIn('只留在反馈原处', input)
        self.assertNotIn('日志里的内容', input)
        self.assertEqual(sorted(str(f.relative_to(cwd)) for f in cwd.rglob('*') if f.is_file()),
                         ['06-Wiki/说明.md', 'AGENTS.md'])
        self.final = Path(flags[flags.index('--output-last-message')+1])
        self.assertEqual(self.final.parent, cwd.parent)
        if self.reply is not None:
            self.final.write_text(self.reply)
        return subprocess.CompletedProcess(flags, self.returncode, '内部过程不显示', '错误详情不显示')

    def rows(self, vault):
        return worklog.history(vault, 'personal', dict(op='query', only='journal',
            sql='SELECT id, session, role, source, text, kind, replaces FROM events ORDER BY pos'))['rows']

    def ask(self, *answers):
        with patch('builtins.input', side_effect=answers):
            app.ask_agent(self.v, self.state)

    def seed(self):
        e = dict(id='prev', role='assistant', text='日志里的内容', session='prior')
        worklog.history(self.v, 'personal', dict(op='append', events=[e]), save=True)

    def test_cancel_and_read_only(self):
        self.ask(' ')
        self.ask(self.question, '')
        self.ask(self.question, '保存')
        self.proc.assert_not_called()
        self.links.assert_not_called()
        self.ask(self.question, 'AI', '')
        self.proc.assert_called_once()
        self.assertEqual(self.links.call_args.args, (self.v, {'06-Wiki/说明.md':'展览说明'}))
        self.assertIn(self.reply, self.output.getvalue())
        self.assertFalse(self.final.parent.exists())
        self.assertFalse(worklog.root_key(self.v, 'personal').exists())
        self.assertFalse(self.state.exists())

    def test_real_link_warning_and_mcp_trace(self):
        self.seed()
        correction = dict(id='fixed', session='later', kind='correction', replaces='prev',
                          role='user', text='新地点改到北门')
        worklog.history(self.v, 'personal', dict(op='append', events=[correction]), save=True)
        (self.v/'06-Wiki/说明.md').write_text('展览说明〔经历 prev〕')
        self.ask(self.question, 'AI', '')
        prompt = self.proc.call_args.kwargs['input']
        self.assertIn('fixed', prompt)
        self.assertNotIn(correction['text'], prompt)
        flags = self.proc.call_args.args[0]
        config = tomllib.loads('\n'.join(flags[i+1] for i,k in enumerate(flags) if k=='-c'))
        args = config['mcp_servers']['vaks_history']['args']
        messages = [
            dict(id=1, method='initialize', params=dict(protocolVersion='2025-06-18', capabilities={}, clientInfo={})),
            dict(method='notifications/initialized'),
            dict(id=2, method='tools/call', params=dict(name='history_trace', arguments=dict(id='prev'))),
        ]
        data = ''.join(json.dumps(dict(jsonrpc='2.0', **m))+'\n' for m in messages).encode()
        out = BytesIO()
        with patch.object(app.notes, 'root', return_value=self.v):
            session = history_mcp.Session(args[args.index('--身份')+1], args[args.index('--库')+1])
            self.assertEqual(session.vault, self.v)
            history_mcp.serve(BytesIO(data), out, session)
        result = json.loads(out.getvalue().splitlines()[-1])['result']
        self.assertFalse(result['isError'])
        trace = json.loads(result['content'][0]['text'])
        self.assertEqual(trace['latest_id'], 'fixed')
        self.assertEqual(trace['rows'][-1]['snippet'], correction['text'])
        self.assertEqual(len(self.rows(self.v)), 2)
        self.assertEqual(self.rows(self.demo), [])

    def test_record_only_exact_visible_pair_in_selected_vault(self):
        self.seed()
        for index, vault in [('1', self.v), ('2', self.demo)]:
            self.expected = vault
            with patch('builtins.input', side_effect=[index, '6', self.question, 'AI', '保存', '']):
                app.main()
            rows = self.rows(vault)
            self.assertEqual(len(rows), 3 if vault==self.v else 2)
            user, answer = rows[-2:]
            self.assertEqual(user[2:], ['user', 'agent', self.question, 'message', None])
            self.assertEqual(answer[2:], ['assistant', 'agent', self.reply, 'message', None])
            self.assertEqual(user[1], answer[1])
            self.assertRegex(user[1], r'^agent\.[0-9a-f]{32}$')
            self.assertNotEqual(user[0], answer[0])
            for eid in (user[0], answer[0]):
                self.assertIn('〔经历 '+eid+'〕', self.output.getvalue())
        self.assertNotEqual(self.rows(self.demo)[0][1], self.rows(self.v)[-1][1])
        self.assertNotIn('内部过程', self.output.getvalue())
        self.assertNotIn('错误详情', self.output.getvalue())
        self.assertFalse(self.final.parent.exists())

    def test_failed_or_missing_final_never_falls_back_to_streams(self):
        for self.returncode, self.reply in [(1, '部分输出'), (0, None), (0, ' '), (0, '坏\x00文本')]:
            with self.assertRaises(app.IntegrityError):
                self.ask(self.question, 'AI')
            self.assertFalse(self.final.parent.exists())
        self.assertNotIn('部分输出', self.output.getvalue())
        self.assertNotIn('内部过程', self.output.getvalue())
        self.assertNotIn('错误详情', self.output.getvalue())
        self.assertEqual(self.rows(self.v), [])

    def test_no_silent_truncation_or_partial_pair(self):
        for self.reply in ['甲'*32769, '不可见\x1b']:
            self.ask(self.question, 'AI', '保存')
        self.assertEqual(self.rows(self.v), [])
        self.assertNotIn('\x1b', self.output.getvalue())

    def test_vault_scope_and_replacement_before_save(self):
        with self.assertRaises(app.IntegrityError):
            app.ask_agent(app.TOP/'其他', self.state)
        self.proc.assert_not_called()
        def confirm(prompt):
            if '留空' in prompt:
                return self.question
            if '授权' in prompt:
                return 'AI'
            self.v.rename(app.TOP/'原库')
            init_vault(self.v)
            return '保存'
        with patch('builtins.input', side_effect=confirm), self.assertRaises(app.IntegrityError):
            app.ask_agent(self.v, self.state)
        self.assertEqual(self.rows(self.v), [])

    def test_optional_local_correction_keeps_original_and_links_latest(self):
        self.seed()
        for confirm in ['', '保存', '保存']:
            previous = app.current_event(self.v, 'prev')
            text = '现在改在北门' if previous['id']=='prev' else '后改为西门'
            with patch('builtins.input', side_effect=['日志里的内容', '1', '更正', text, confirm]):
                app.recall(self.v, self.state)
            rows = self.rows(self.v)
            self.assertEqual(rows[0][4], '日志里的内容')
            if confirm:
                self.assertEqual(rows[-1][2:], ['user','manual',text,'correction',previous['id']])
                self.assertEqual(app.current_event(self.v, 'prev')['text'], text)
            else:
                self.assertEqual(len(rows), 1)
        with patch('builtins.input', side_effect=['只留在反馈原处','1','更正']):
            app.recall(self.v, self.state)
        self.assertEqual(len(self.rows(self.v)), 3)
        self.proc.assert_not_called()
