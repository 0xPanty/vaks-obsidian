#!/usr/bin/env python3
"""本机按需查经历。标准输入单个 JSON。例 {"op":"search","terms":["更正"]}。写入另需 --保存。"""
import argparse
import json
import os
import sqlite3
import sys

import 笔记维护 as notes
from worklog import history, Invalid, BATCH, check

def unique(pairs):
    d = dict(pairs)
    check(len(d)==len(pairs), '请求中请勿重复字段')
    return d

def console():
    def show(s):
        return ''.join(c if c.isprintable() or c in '\n\t' else ' ' for c in s)
    scope='personal' if notes.PERSONAL else 'workspace'
    def get(op,**kw):
        return history(notes.root(),scope,dict(op=op,**kw))
    print('VAKS  ·  本机工作经历  ·  只读\n历史只供查线索。标注的更新仅包括已关联的更正，业务结论要复核原件。')
    while True:
        try:
            words=input('\n输入关键词，空格分开，回车退出    ').split()
            if not words:
                return 0
            offset=0
            snapshot={}
            while True:
                page=get('search',terms=words,offset=offset,**snapshot)
                snapshot={'if_view':page['view_id']}
                if not page['hits']:
                    print('当前范围没有找到这些词。可拆词再查。')
                    break
                for n,h in enumerate(page['hits'],1):
                    tag='已撤回' if h['withdrawn'] else '有更新' if h['updated_by'] else ''
                    print(n, h['day'] or '日期未注明', h['role'],tag,show(' '.join(h['snippet'].split())))
                choice=input('输入序号查看，回车换词'+('，n 看下页' if page['more'] else '')+'    ').strip()
                if not choice:
                    break
                if choice=='n' and page['more']:
                    offset=page['next_offset']
                    continue
                if not choice.isdecimal() or not 1<=int(choice)<=len(page['hits']):
                    print('请用列表中的序号。')
                    continue
                hit=page['hits'][int(choice)-1]
                row=get('read',id=hit['id'],radius=0,start=hit['start'],**snapshot)['rows'][0]
                for turn in range(2):
                    print('记录',row['id'],show(row['ref'] or ''),row['role'],row['day'] or '')
                    if row['withdrawn']:
                        print('［已撤回，保留历史］')
                    elif row['updated_by']:
                        print('［已有后续更正］')
                    if row['start']:
                        print('… 以下从命中附近开始')
                    print(show(row['text']))
                    if row['next_start']:
                        print('… 还有后文，可用 read 续读。')
                    if not row['updated_by']:
                        break
                    row=get('read',id=row['updated_by'],radius=0,**snapshot)['rows'][0]
                    print('后续记录')
                break
        except (KeyboardInterrupt,EOFError):
            return 0
        except (ValueError,OSError,sqlite3.Error):
            print('未完成。请检查检索词和工作库，记录有变化时重新检索。')

def execute(who, save=False, *, stream=None, shared=False):
    try:
        data = (sys.stdin.buffer if stream is None else stream).read(BATCH+1)
        check(len(data)<=BATCH,'请求过大，请缩小范围')
        q = json.loads(data.decode('utf-8'),object_pairs_hook=unique)
        check(type(q) is dict)
        scope = 'personal' if notes.PERSONAL else 'workspace'
        if shared:
            check(not notes.PERSONAL and not save)
        if q.get('op')=='convert':
            check(scope=='personal' and who=='manual' and not save,'个人版仅本人可预览指定导出')
            from history_adapters import convert
            result = convert(q)
        else:
            result = history(notes.root(), scope, q, caller=who, save=save)
        output = json.dumps(dict(ok=True,**result),ensure_ascii=False,allow_nan=False)
        output.encode('utf-8')
        print(output)
        return 0
    except (ValueError, OSError, RecursionError, OverflowError, TypeError, sqlite3.Error) as exc:
        reason = str(exc) if isinstance(exc,Invalid) else '操作未完成，请检查格式、目录、文件状态和权限'
        print(json.dumps(dict(ok=False,reason=reason),ensure_ascii=False))
        return 2

if __name__=='__main__':
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--身份',choices=(('manual','agent','codex') if notes.PERSONAL else
                                         ('manual','maintainer','reader','codex')),required=True)
    parser.add_argument('--保存',action='store_true',help='只用于明确获准追加的工作记录')
    parser.add_argument('--查看',action='store_true',help='本人交互式只读查找')
    args=parser.parse_args()
    if args.查看:
        if args.保存 or args.身份!='manual':
            parser.error('查看只支持本人只读')
        sys.exit(console())
    sys.exit(execute(args.身份,args.保存))
