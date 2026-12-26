#!/usr/bin/env python3
"""VAKS 单页维护。只处理本机授权工作笔记，更新前检查版本并备份。"""
import argparse
from contextlib import contextmanager
import fcntl
import gzip
import zlib
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import tempfile
import time
import unicodedata as ud

HERE = Path(__file__).absolute().parent
PERSONAL = True  # 本发布包只允许相邻个人库，不回落到其他工作目录。
LIMIT = 32 * 1024 * 1024
BLOCK = {'raw','原件','原始资料','随库原件','历史对照','历史校验','02-成品库','保险文档检索',
         'agents.md','agents.override.md','claude.md','skill.md','soul.md','手册核对规则.md',
         '项目定位与归档原则.md','保险文档检索设计.md','vaks-按需维护.md','05-skills'}
WORK = {'资料导航','产品资料','制度资料','本地补充','项目管理','项目案例','个人记录',
        '培训与会议','表达参考','操作范例','长期计划','入职指南','常用资源',
        '邮箱与待办','活动记录'}

class Stop(ValueError):
    pass

def require(ok, note):
    if not ok:
        raise Stop(note)

def norm(s):
    return ud.normalize('NFC',s).casefold()

def token(data):
    return hashlib.sha256(data).hexdigest()

def root():
    require(PERSONAL or HERE.name in ('kit','工作文档检索'), '无法确认库位置，请使用原工具目录')
    return HERE.parent/'我的知识库' if PERSONAL else Path.home()/'Documents/Obsidian/示例工作库'

def folder(path, create=False):
    require(path.is_absolute(), '需使用本机目录')
    current = Path(path.anchor)
    for part in path.parts[1:]:
        current /= part
        if create:
            try: current.mkdir(mode=0o700)
            except FileExistsError: pass
        info = current.lstat()
        require(stat.S_ISDIR(info.st_mode), '目录不存在或经过链接')
    if create:
        require(info.st_uid == os.getuid() and not info.st_mode & 0o077, '恢复目录需要本机私有权限')
    return current

def location(name):
    require(type(name) == str and name.isprintable() and '\\' not in name, '只接受相对笔记路径')
    parts = name.split('/')
    require(all(s and not s.startswith('.') and s == s.strip() and norm(s) not in BLOCK for s in parts)
            and len(parts) >= 2 and parts[-1].endswith('.md'), '此位置不属于可维护的工作笔记')
    if PERSONAL:
        allowed = parts[0] in ('00-灵感库','01-进行中','06-Wiki') or parts[:2]==['04-历史记录','反馈']
    else:
        allowed = parts[0] in WORK
    require(allowed, '这个目录不由通用笔记入口写入，请沿用对应库的专门流程')
    p = root()/name
    folder(p.parent)
    return p

def state(p):
    key = token(norm(str(p)).encode())
    return Path.home()/'Library/Application Support/VAKS-笔记恢复'/key

def data(p,private=False):
    folder(p.parent)
    f = p.lstat()
    require(stat.S_ISREG(f.st_mode) and f.st_nlink == 1 and f.st_uid == os.getuid()
            and f.st_size <= LIMIT and (not private or not f.st_mode & 0o077), '文件类型、所有者、大小或链接不符合要求')
    fd = os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as inp:
        require(os.path.samestat(f,os.fstat(fd)), '目标已变化，请重读')
        body = inp.read(LIMIT+1)
        require(len(body) <= LIMIT and not (b'\0' in body and not private), '仅支持普通 UTF-8 笔记')
        return body

@contextmanager
def locked(d):
    folder(d,True)
    # 同一文件的所有维护者在同一个库外目录串行提交。
    fd = os.open(d,os.O_RDONLY|os.O_NOFOLLOW|os.O_DIRECTORY)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)

def syncdir(parent):
    fd = os.open(parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try: os.fsync(fd)
    finally: os.close(fd)

def commit(p,original,replacement,mode):
    fd, tmp = tempfile.mkstemp(dir=p.parent,prefix='.vaks-')
    try:
        with os.fdopen(fd,'wb') as out:
            out.write(replacement)
            os.fchmod(out.fileno(),mode & 0o777)
            out.flush()
            os.fsync(out.fileno())
        folder(p.parent)
        if original is None:
            os.link(tmp,p)
            os.unlink(tmp)
        else:
            require(data(p)==original,'原页刚被修改，停止覆盖，请重读')
            os.replace(tmp,p)
        syncdir(p.parent)
        require(data(p,private=p.suffix==".gz")==replacement,'读回内容有变化，请核对现场与恢复记录')
    finally:
        Path(tmp).unlink(missing_ok=True)

def receipt(d,old,new):
    rid = str(time.time_ns())+'-'+secrets.token_hex(5)
    target = d/(rid+'.gz')
    blob = gzip.compress((token(new)+'\n'+token(old)+'\n').encode()+old)
    require(len(blob)<=LIMIT,'备份超过限制，未改原页')
    commit(target,None,blob,0o600)
    return rid

def previous(d,rid,now):
    require(re.fullmatch(r'[0-9]{19,20}-[a-f0-9]{10}',rid or ''),'请指定恢复记录编号')
    import io
    with gzip.GzipFile(fileobj=io.BytesIO(data(d/(rid+'.gz'),True))) as f:
        buf = f.read(LIMIT+131)
    after,before,old = buf.split(b'\n',2)
    require(after==token(now).encode(),'这条记录之后又有改动，禁止覆盖，请用最新记录核对')
    require(len(old)<=LIMIT and token(old).encode()==before,'恢复记录不完整')
    old.decode('utf-8')
    return old

def history(d):
    try: folder(d)
    except FileNotFoundError: return []
    return sorted([p.stem for p in d.iterdir() if re.fullmatch(r'[0-9]{19,20}-[0-9a-f]{10}\.gz',p.name)],reverse=True)

def changes(old,req):
    require(type(req)==dict and set(req)=={'原段','新段'}, '需要 JSON 对象，字段为原段、新段')
    a,b = req['原段'],req['新段']
    require(all(isinstance(x,str) and x.strip() and '\0' not in x for x in (a,b)), '请提交非空局部改动')
    text = old.decode('utf-8')
    if a==b and a in text: return old
    if a not in text and b in text and (len(b)>8 or b in text.splitlines()): return old
    require(text.find(a)>=0 and text.find(a)==text.rfind(a),'原段不存在或不唯一，请带上相邻文字')
    if a in b and b in text: return old
    require(not (len(text.splitlines())>1 and a.strip()==text.strip() and a not in b),'请改具体段落，保留整页其他内容')
    return text.replace(a,b,1).encode()

def handle(action,who,name,rev='',req=None,rid='',confirm=False,preview=False):
    require(who in (('codex','manual','agent') if PERSONAL else ('maintainer','codex','manual')),
            '本入口只供已获授权的维护者使用')
    p = location(name)
    d = state(p)
    if action=='历史':
        return dict(status='history',记录=history(d))
    if action=='读版':
        doc = data(p)
        doc.decode('utf-8')
        return dict(status='ok',版本=token(doc))
    require(action in ('新建','更新','恢复'),'未知操作')
    def process():
        if action=='新建':
            require(not os.path.lexists(p) and not rev and not rid,'同名页已存在或新建参数有误，先看原页')
            require(type(req)==dict and set(req)=={'正文'} and type(req['正文'])==str and req['正文'].strip(),'需要非空正文')
            new = req['正文'].encode()
            require('原件' not in p.parts and not name.endswith('保险维护记录.md' if PERSONAL else '工作维护记录.md'),'新建仅限笔记')
            old,mode = None,0o600
        else:
            old = data(p)
            require(rev==token(old),'版本冲突，重新读取最新页，合并后再提交')
            mode = p.lstat().st_mode
            if action=='恢复':
                require(confirm or preview,'恢复前请确认，指定 --确认恢复')
                new = previous(d,rid,old)
            else:
                new = changes(old,req)
            if norm(name)=='资料导航/工作维护记录.md' or name.startswith('04-历史记录/反馈/'):
                require(action=='更新' and req['原段'] in req['新段'], '历史与维护记录只追加，不覆盖')
                if name.startswith('04-历史记录/反馈/'):
                    require(new.startswith(old),'反馈记录只在末尾追加')
                else:
                    head,sep,rest = old.partition(b'\n## ')
                    require(bool(sep) and new.startswith(head+sep) and new.endswith(sep+rest),
                            '维护记录只可在首个二级标题前追加新条目')
            if old==new: return dict(status='unchanged',版本=rev)
        require(len(new)<=LIMIT and b'\0' not in new,'仅支持普通 UTF-8 笔记')
        if preview: return dict(status='preview',写入=False,新版本=token(new))
        result = dict(status='created' if old is None else 'saved',版本=token(new))
        if old is not None:
            result['恢复编号']=receipt(d,old,new)
        commit(p,old,new,mode)
        return result
    if preview: return process()
    with locked(d):
        return process()

def main():
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False,epilog=(
        '身份沿用当前助手的授权。先读版并核对原段，更新从标准输入收 JSON {"原段":"唯一原文","新段":"修订文字"}，'
        '新建用 {"正文":"内容"}。更新、恢复传 --版本。恢复还需 --恢复编号、--确认恢复。'
        '不传正文参数，不接受批量删除或移动。--试跑 仅预检。'))
    parser.add_argument('action',choices=('读版','更新','新建','历史','恢复'))
    parser.add_argument('name',help='库内相对路径，例如 06-Wiki/学习.md')
    parser.add_argument('--身份',required=True,choices=('codex','manual','agent') if PERSONAL else ('maintainer','codex','manual'))
    parser.add_argument('--版本',default='')
    parser.add_argument('--恢复编号',default='')
    parser.add_argument('--确认恢复',action='store_true')
    parser.add_argument('--试跑','--只读',action='store_true')
    a = parser.parse_args()
    try:
        req = json.load(sys.stdin) if a.action in ('更新','新建') else None
        print(json.dumps(handle(a.action,a.身份,a.name,a.版本,req,a.恢复编号,a.确认恢复,a.试跑),ensure_ascii=False))
        return 0
    except (OSError,ValueError,EOFError,RuntimeError,OverflowError,zlib.error) as e:
        msg=str(e) if isinstance(e,Stop) else '检查文件位置、权限、版本或输入。重试前先读回笔记。'
        print(json.dumps(dict(status='stopped',原因=msg),ensure_ascii=False))
        return 3

if __name__=='__main__':
    os.umask(0o077)
    sys.exit(main())
