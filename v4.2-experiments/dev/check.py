"""Finish one VAKS change locally. Test only the proposed Git snapshot."""
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import os
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
GUARD = ROOT / 'dev/hooks/pre-commit'
PRIVATE = re.compile(
    r'(?i)-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----|\b(?:ghp_|github_pat_|sk-|xoxb-|AIza)[a-z0-9_-]{16,}'
    r'|\b(?:password|api[_-]?key|access[_-]?token|secret[_-]?key)["\x27]?\s*[:=]\s*["\x27][^\n"\x27]{8,}'
    r'|https?://[^\s/@:]+:[^\s/@]+@'
)
EXCLUDED = re.compile(r'(?i)(?:^|/)(?:study|data|run|acceptance|reports|models|holdout|\.venv|\.obsidian)(?:/|$)'
                      r'|盲测|题库|私钥|private[_-]?key|\.env|credential|holdout|secret|password')


def require(ok, reason):
    if not ok:
        raise SystemExit(reason)


def git(*args, env=None):
    return subprocess.check_output(['git', '--literal-pathspecs', *args], cwd=ROOT, env=env)


def value(*args, **kwargs):
    return git(*args, **kwargs).decode().strip()


def current():
    branch = value('symbolic-ref', 'HEAD')
    require(branch == 'refs/heads/dev' or branch.startswith('refs/heads/work/'),
            '仅在开发分支 dev 或 work/* 自动提交。')
    for marker in ('MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-apply',
                   'rebase-merge', 'sequencer', 'BISECT_START', 'index.lock'):
        require(not (ROOT / value('rev-parse', '--git-path', marker)).exists(),
                '有其他 Git 操作正在进行。')
    require(not git('diff', '--cached', '--name-only', '-z'), '暂存区有待处理内容，已保留原样。')
    hook = ROOT / value('rev-parse', '--git-path', 'hooks/pre-commit')
    require(hook.resolve() == GUARD and os.access(GUARD, os.X_OK), '本机缺少提交一致性检查。')
    return branch, value('rev-parse', 'HEAD')


def validate(files, tracked):
    for name in files:
        p = Path(name)
        require(name and not p.is_absolute() and str(p) == name and '..' not in p.parts
                and name != '.' and not name.startswith(':') and not EXCLUDED.search(name) and '.git' not in p.parts
                and not any(ord(ch) < 32 for ch in name), '清单含有受限或无效路径。')
        require(name not in ('sealed.sha256', 'r3-run.sha256', 'delivery.sha256'),
                '封存清单不能通过日常开发检查更新。')
        ignored = subprocess.run(['git', 'check-ignore', '--no-index', '-q', '--', name],
                                 cwd=ROOT).returncode
        require(ignored == 1, '文件未列入开发范围，请先核对 .gitignore。')
        f = ROOT / p
        require(f.resolve() == f, '不处理符号链接。')
        if not f.exists():
            require(name in tracked, '清单含有不存在的文件。')
            continue
        require(f.is_file() and f.stat().st_size <= 2 * 1024 * 1024, '仅接受单个小型源码或文档文件。')
        data = f.read_bytes()
        require(b'\0' not in data and not PRIVATE.search(data.decode('utf-8')),
                '检测到二进制内容或疑似密钥，请单独核对。')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('-m', '--message', required=True)
    parser.add_argument('files', nargs='+', help='本次修改的文件，使用仓库根目录相对路径')
    args = parser.parse_args()
    files = list(dict.fromkeys(args.files))
    msg = args.message.strip()
    require(msg and not PRIVATE.search(msg), '请提供无敏感信息的简短提交说明。')
    require(not os.environ.get('GIT_INDEX_FILE') and Path(value('rev-parse', '--show-toplevel')) == ROOT,
            '仓库或 Git 索引不符合预期。')
    branch, parent = current()
    tracked = set(git('ls-tree', '-r', '--name-only', '-z', parent).decode().split('\0'))
    validate(files, tracked)
    with TemporaryDirectory(prefix='vaks-check-') as d:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(d) / 'idx'))
        git('read-tree', parent, env=env)
        git('add', '-A', '--', *files, env=env)
        tree = value('write-tree', env=env)
        if tree == value('rev-parse', parent + '^{tree}'):
            print('没有新改动，跳过空提交。')
            return
        git('diff', '--cached', '--check', parent, env=env)
        checkout = Path(d) / 'src'
        checkout.mkdir()
        git('checkout-index', '--all', '--prefix=' + str(checkout) + '/', env=env)
        tests = sorted((checkout / 'tests').glob('test*42.py'))
        require(tests, '没有找到 4.2 开发测试。')
        # The proof screen is shared with the earlier review flow.
        # The 4.2-only glob once missed two regressions in that contract.
        flow = checkout / 'tests/test_flow41.py'
        require(flow.is_file(), '缺少连续复核回归。')
        tests.append(flow)
        py = ROOT / '.venv/bin/python'
        cmd = [str(py) if py.is_file() else sys.executable, '-B', '-m', 'unittest']
        extra = [checkout / f for f in files if f.startswith('tests/test') and f.endswith('.py')
                 and (checkout / f).is_file() and checkout / f not in tests]
        clean = {k: v for k, v in os.environ.items() if not k.startswith(('GIT_', 'PYTHONPATH'))}
        subprocess.run([*cmd, *(f'tests.{p.stem}' for p in tests + extra)],
                       cwd=checkout, env=clean, check=True)
        if any(f.startswith('dev/') or f == '.gitignore' for f in files):
            subprocess.run([*cmd, 'discover', '-s', 'dev', '-p', 'test_check.py'],
                           cwd=checkout, env=clean, check=True)
        require(current() == (branch, parent), '检查期间分支或提交发生变化。')
        validate(files, tracked)
        git('read-tree', parent, env=env)
        git('add', '-A', '--', *files, env=env)
        require(value('write-tree', env=env) == tree, '测试期间有文件变化，已停止提交。')
        new = [f for f in files if f not in tracked]
        if new:
            git('add', '--intent-to-add', '--', *new)
        checked = dict(os.environ, VAKS_CHECKED_TREE=tree, VAKS_CHECKED_BRANCH=branch,
                       VAKS_CHECKED_PARENT=parent)
        print(git('commit', '--only', '-m', msg, '--', *files, env=checked).decode().strip())
        require(value('rev-parse', 'HEAD^{tree}') == tree, '提交后目录树不一致，请核查。')


if __name__ == '__main__':
    try:
        main()
    except subprocess.CalledProcessError as exc:
        if exc.output:
            print(exc.output.decode(errors='replace'), file=sys.stderr)
        sys.exit('开发检查未完成，请保留现场并核对上方错误。')
