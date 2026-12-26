"""Synthetic stdio tests. Every engine call uses a disposable HOME and a synthetic vault."""
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).absolute().parent
if __name__ == '__main__':
    sys.path.insert(0, str(HERE))
import history_mcp as m


def request(method, key=1, **params):
    q = dict(jsonrpc='2.0', method=method, params=params)
    if key is not None:
        q['id'] = key
    return q


def call(operation, **args):
    return request('tools/call', name='history_' + operation, arguments=args)


def handshake(version='2025-06-18'):
    return [request('initialize', protocolVersion=version, capabilities={},
                    clientInfo=dict(name='test', version='1')), request('notifications/initialized', None)]


def wire(messages):
    return b''.join(json.dumps(q, ensure_ascii=False).encode() + b'\n' for q in messages)


class HistoryMCP(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        env = patch.dict(os.environ, HOME=str(self.home), TMPDIR=str(self.home))
        env.start()
        self.addCleanup(env.stop)
        self.vault = self.home / 'Documents/Obsidian/示例工作库'
        self.note = self.vault / '资料导航/工作维护记录.md'
        self.note.parent.mkdir(parents=True)
        self.note.write_text('## 2026-02-01 虚构记录\n银色展牌', encoding='utf-8')
        self.kit=HERE
        self.dictionary=HERE/'history_ts.txt'
        if m.notes.PERSONAL:
            self.dictionary=HERE/'opencc/dictionary/TSCharacters.txt'
            self.kit=self.home/'kit'
            self.kit.mkdir()
            for filename in ('笔记维护.py','worklog.py','history_sql.py','history_mcp.py'):
                shutil.copyfile(HERE/filename,self.kit/filename)
            shutil.copyfile(self.dictionary,self.kit/'history_ts.txt')
            for key,value in [('PERSONAL',False),('HERE',self.kit)]:
                stub=patch.object(m.notes,key,value)
                stub.start()
                self.addCleanup(stub.stop)
        self.server = m.Session('reader')
        self.assertEqual(self.server.vault, self.vault)
        for q in handshake():
            self.server.request(q)

    def result(self, answer):
        data = answer['result']
        self.assertFalse(data['isError'], data)
        return json.loads(data['content'][0]['text'])

    def run_cli(self, directory, args, *calls, success=True):
        command = [sys.executable, '-I', '-S', '-B', str(directory/'history_mcp.py'), *args]
        proc = subprocess.run(command, cwd=self.home, input=wire(handshake() + list(calls)),
                              capture_output=True, timeout=10)
        if not success:
            self.assertNotEqual(proc.returncode, 0)
            self.assertEqual(proc.stdout, b'')
            self.assertNotIn(b'PRIVATE', proc.stderr)
            return
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertEqual(proc.stderr, b'')
        replies = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual(len(replies), 1 + len(calls))
        self.assertEqual(replies[0]['result']['protocolVersion'], '2025-06-18')
        return replies[1:]

    def test_protocol_and_schemas_do_not_read_history(self):
        with patch.object(m.worklog, 'history') as engine:
            for caller in ('maintainer', 'reader', 'codex', 'manual'):
                session = m.Session(caller)
                start, ready = handshake('other')
                self.assertEqual(session.request(request('tools/list'))['error']['code'], -32002)
                self.assertEqual(session.request(start)['result']['protocolVersion'], m.VERSIONS[0])
                self.assertEqual(session.request(call('describe'))['error']['code'], -32002)
                self.assertIsNone(session.request(ready))
                self.assertIsNone(session.request(request('tools/call', None, name='history_describe')))
                self.assertEqual(session.request(request('ping'))['result'], {})
                self.assertEqual(session.request(request('write'))['error']['code'], -32601)
            tools = session.request(request('tools/list'))['result']['tools']
            self.assertEqual({t['name'] for t in tools}, {'history_' + op for op in
                             ('describe', 'list', 'search', 'read', 'range', 'trace', 'later', 'query')})
            for t in tools:
                self.assertTrue(t['annotations']['readOnlyHint'])
                schema = t['inputSchema']
                self.assertFalse(schema['additionalProperties'])
                self.assertEqual(set(schema['properties']), (m.worklog.COMMON - {'op'}) |
                                 m.worklog.OPS[t['name'][8:]])
            engine.assert_not_called()

    def test_no_privilege_or_path_overrides(self):
        for args in [('agent',), ('other',), ('maintainer', '示例库')]:
            with self.assertRaises(ValueError):
                m.Session(*args)
        with patch.object(m.worklog, 'history') as engine:
            for q in [call('append', events=[]), call('convert'), request('tools/call', name=[]),
                      request('tools/call', name='history_read', arguments='PRIVATE'),
                      request('tools/call', name='history_describe', path='PRIVATE')]:
                self.assertEqual(self.server.request(q)['error']['code'], -32602)
            for field in ('op', 'vault', 'path', 'caller', 'save', 'scope', 'events', 'preview'):
                res = self.server.request(call('describe', **{field: 'PRIVATE'}))['result']
                self.assertTrue(res['isError'])
                self.assertNotIn('PRIVATE', str(res))
            self.assertTrue(self.server.request(call('range', session='a'))['result']['isError'])
            engine.assert_not_called()
        self.run_cli(self.kit, ['--身份', 'reader', '--库', 'PRIVATE'], success=False)

    def test_transport_recovers_and_checks_final_size(self):
        bad = [b'{', b'\xff', b'{"id":1,"id":2}', b'{"a":NaN}', b'x' * (m.MAX_INPUT * 3)]
        source = io.BytesIO(b'\n'.join(bad) + b'\n' + wire([call('describe'), request('ping', 2)]))
        out = io.BytesIO()
        # Nested text fits before the JSON-RPC envelope escapes all its backslashes.
        large = dict(text='PRIVATE' + '\n' * 100000)
        with patch.object(m.worklog, 'history', return_value=large) as engine:
            m.serve(source, out, self.server)
            engine.assert_called_once_with(self.vault, 'workspace', dict(op='describe'),
                                           caller='reader', save=False)
        self.assertFalse(b'PRIVATE' in out.getvalue())
        self.assertLessEqual(max(map(len, out.getvalue().splitlines(True))), m.MAX_OUTPUT)
        replies = [json.loads(x) for x in out.getvalue().splitlines()]
        self.assertEqual([r['error']['code'] for r in replies[:-2]], [-32700] * len(bad))
        self.assertTrue(replies[-2]['result']['isError'])
        self.assertEqual(replies[-1]['id'], 2)

    def test_no_private_values_in_diagnostics(self):
        for exc in (RuntimeError, m.worklog.Invalid, SystemExit):
            def fail(*a, **kw):
                print('PRIVATE')
                print('PRIVATE', file=sys.stderr)
                raise exc('PRIVATE')
            with patch.object(m.worklog, 'history', side_effect=fail), \
                    contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
                res = self.server.request(call('search', terms=['PRIVATE']))
            self.assertTrue(res['result']['isError'])
            self.assertEqual(out.getvalue() + err.getvalue(), '')
            self.assertNotIn('PRIVATE', str(res))

    def test_stdio_read_only_and_correction_chain(self):
        events = [dict(id='a1', session='a', role='user', day='2026-02-02', text='白色展牌'),
                  dict(id='a2', session='a', role='assistant', text='排除草稿'),
                  dict(id='b1', session='b', role='user', kind='correction', replaces='a1', text='用蓝色')]
        vault,scope,params=self.vault,'workspace',['--身份','reader']
        if HERE.name == '程序':
            scope,params='personal',['--身份','agent','--库','我的知识库']
            vault=self.kit.parent/'我的知识库'
            (vault/'04-历史记录/反馈').mkdir(parents=True)
        m.worklog.history(vault, scope, dict(op='append', events=events), save=True)
        directory = m.worklog.root_key(vault, scope)
        def snapshot():
            return {p.name: p.stat().st_mtime_ns for p in directory.iterdir()}
        before = snapshot()
        requests = [
            call('describe'), call('list', session='a', preview=True),
            call('search', terms=['展牌', '草稿'], match='any', exclude=['草稿'], order='relevance', only='journal'),
            call('read', id='a1', radius=0), call('range', session='a', from_pos=1, to_pos=2, limit=1),
            call('later', id='a1'), call('trace', id='a1'),
            call('query', sql='SELECT count(*) FROM events', session='a', role='user', source='manual',
                 kind='message', since='2026-02-02', until='2026-02-02'),
            call('query', sql='DELETE FROM events'), call('read', id='b1', through=2)]
        replies = self.run_cli(self.kit, params, *requests)
        info, listing, hits, read, span, later, trace, sql = map(self.result, replies[:-2])
        self.assertEqual(info['through'], 3)
        self.assertEqual(listing['sessions'][0]['preview_id'], 'a1')
        self.assertEqual([r['id'] for r in hits['hits']], ['a1'])
        self.assertEqual(read['rows'][0]['text'], '白色展牌')
        self.assertEqual(span['next_pos'], 2)
        self.assertEqual(later['hits'][0]['id'], 'a2')
        self.assertEqual(trace['updated_by'], 'b1')
        self.assertEqual(sql['rows'], [[1]])
        for reply in replies[-2:]:
            self.assertTrue(reply['result']['isError'])
        self.assertEqual(snapshot(), before)

    def test_view_id_stops_stale_read_without_creating_database(self):
        info = self.result(self.server.request(call('describe')))
        q = call('search', terms=['展牌'], if_view=info['view_id'])
        self.assertEqual(len(self.result(self.server.request(q))['hits']), 1)
        self.note.write_text('## 2026-02-02\n新展牌', encoding='utf-8')
        self.assertTrue(self.server.request(q)['result']['isError'])
        self.assertFalse((self.home/'Library').exists())

    def test_personal_copy_selects_only_bound_vault(self):
        app = self.home/'演示工作台/程序'
        dictionary = app/'opencc/dictionary/TSCharacters.txt'
        dictionary.parent.mkdir(parents=True)
        shutil.copyfile(self.dictionary, dictionary)
        for filename in ('笔记维护.py', 'worklog.py', 'history_sql.py', 'history_mcp.py'):
            shutil.copyfile(HERE/filename, app/filename)
        names = ('示例库', '我的知识库')
        for library in names:
            note = app.parent/library/'04-历史记录/反馈/测试.md'
            note.parent.mkdir(parents=True)
            note.write_text('模拟记录' + library, encoding='utf-8')
        for library in names:
            reply, = self.run_cli(app, ['--身份', 'agent', '--库', library], call('search', terms=['模拟']))
            result = self.result(reply)
            self.assertEqual(result['scope'], 'personal')
            self.assertEqual([r['snippet'] for r in result['hits']], ['模拟记录' + library])
        for caller, library in [('manual', names[0]), ('agent', '../PRIVATE')]:
            self.run_cli(app, ['--身份', caller, '--库', library], success=False)
        self.assertFalse((self.home/'Library').exists())


if __name__ == '__main__':
    unittest.main()
