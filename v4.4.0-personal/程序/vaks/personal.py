"""Offline, single-user fallback for the portable Mac workbench."""
from pathlib import Path
from datetime import datetime
import sqlite3

from .workbench import checkpoint, history, render, review, reuse, saved_paths, show


def safe(text):
    # Markdown, filenames and reasons should not emit terminal controls.
    return ''.join(ch if ch in '\n\t' or ch.isprintable() else '�' for ch in str(text))


def choose(options):
    for n, text in enumerate(options, 1):
        print(n, safe(text))
    if not options:
        print('当前没有可选项目。')
        return None
    choice = input('请选择序号，回车返回  ').strip()
    if not choice:
        return None
    if not choice.isdecimal() or not 1 <= int(choice) <= len(options):
        raise ValueError('无效序号。')
    return int(choice) - 1


def archive(vault, state):
    versions = list(reversed(history(vault, state)))
    idx = choose([f"第 {r['generation']} 版 · {datetime.fromisoformat(r['created']).astimezone():%Y-%m-%d %H:%M}"
                  f" · {r['reason']}" for r in versions])
    if idx is None:
        return
    record = versions[idx]
    if record['reviewed']:
        print('已复核', safe('、'.join(record['reviewed'])))
    paths = saved_paths(vault, state, record['generation'])
    i = choose(paths)
    if i is not None:
        print(safe(show(vault, state, record['generation'], paths[i])))


def check(vault, state):
    paths = sorted(p.relative_to(vault).as_posix() for d in ('02-成品库', '05-Skills')
                   for p in (vault / d).rglob('*') if p.is_file() and p.suffix.lower() == '.md'
                   and not p.is_symlink() and not any(part.startswith('.') for part in p.relative_to(vault).parts))
    idx = choose(paths)
    if idx is None:
        return
    report = reuse(vault, state, paths[idx])
    print('同一版本首次留档于第', report['observed_at'], '版。仅列该页的引用影响，其余信息为同期全库变化。')
    print(safe(render(dict(report, generation=report['observed_at'], review_id='仅供查看'))))


def run(vault, state):
    vault, state = Path(vault), Path(state)
    print('VAKS  ·  个人知识工作台   /  本地版\n', safe(vault))
    print('用 Obsidian 打开上面的文件夹，先看「首页」。AI 需自行授权。')
    while True:
        try:
            choice = input('\n1 查看变化   2 只留档   3 完成指定页复核并留档   4 复用检查   5 历史版本   0 退出\n请选择  ').strip()
            if choice in ('0', 'q', ''):
                return
            if choice == '5':
                archive(vault, state)
                continue
            if choice == '4':
                check(vault, state)
                continue
            if choice not in ('1', '2', '3'):
                print('请输入菜单中的数字。')
                continue
            report = review(vault, state)
            print(safe(render(report)))
            if choice == '1':
                continue
            selected = []
            if choice == '3':
                pages = sorted({r['path'] for r in report['impacts'] + report['pending']})
                print('请核对以上内容，完成后仅关闭所选整页的全部新旧引用提醒。')
                idx = choose(pages)
                if idx is None:
                    continue
                selected = [pages[idx]]
                print('确认复核的页面', safe(pages[idx]))
            print('将保存指定范围的全部 Markdown，不含 PDF。历史未加密，删除原件后仍能读取。')
            print('保存位置', safe(state))
            reason = input('填写原因并回车以确认，留空取消  ').strip()
            if reason:
                result = checkpoint(vault, state, report['review_id'], reason, reviewed=selected)
                print(f"已保存第 {result['generation']} 版，未点名的提醒保留。" if result['saved'] else '没有新的变化。')
        except (OSError, ValueError, sqlite3.Error) as exc:
            print('操作未完成。', safe(exc))
        except (KeyboardInterrupt, EOFError):
            print()
            return
