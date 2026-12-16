"""Offline verification of the isolated precision candidate. No study data."""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re

ROOT=Path(__file__).resolve().parents[1]
RUN='docs/运行清单-R5.md'
DELIVERY='docs/交付清单-R5.md'
RUNTIME='5a20b2548c6b0751a62bd3fa20710770579c07dde493e86bd1a654aff0821b11'
ENGINES={
    'R1': ('1bdc65a2bca7ffbb7df36b2399444281a943e643','1762542256561b3cc2da2aa75528500fdfbd27f9a261b092afaa62dfb4da7aeb'),
    'R2': ('3979eece7e174d6b28e64525d9bbb186e7198e7c','52b92eff52e9fd524c9e37534dded91681ab81671eaa6d67c5989abc7c823373'),
    'R4': ('b41468d54afa659c3b01a2947066fc3be95f469d','c87f7a67e60bee7a8598fb0d814ab67e19033711a5005fed75f0193b95ea2cae'),
    'R3': ('1879e6ea249e4aff1db64638770662cd035226d1','24fa8adca3cf7d4ca1243fc07df5f606df71bad8f3b25808a0d1df1dc555f570'),
    'R5': ('a088b440ea2a7a7e3ee1aa45bb81443d1b48c62e','f22b4cb6d99975334be60c86b4fddd4aeb123abfe007e51f7bf81ebc5806783f'),
}


def check(value,msg):
    if not value:
        raise ValueError(msg)


def digest(file):
    return sha256(file.read_bytes()).hexdigest()


def member(root,name):
    path=PurePosixPath(name)
    check(bool(path.parts) and not path.is_absolute() and path.as_posix()==name and
          '..' not in path.parts and '\\' not in name and not any(ord(ch)<32 for ch in name),
          '清单含不规范的路径')
    f=root/name
    check(f.is_file() and f.resolve()==f,'文件缺失或使用了链接 '+name)
    return f


def verified(root,manifest):
    files=set()
    for raw in member(root,manifest).read_text(encoding='utf-8').splitlines():
        match=re.fullmatch(r'([a-f0-9]{64})  (\S(?:.*\S)?)',raw)
        check(match,'清单行格式不正确')
        checksum,name=match.groups()
        check(name not in files and name!=manifest,'清单重复或含自身')
        file=member(root,name)
        check(digest(file)==checksum,'校验不同 '+name)
        if name.endswith('.command') or name=='dev/hooks/pre-commit':
            check(os.access(file,os.X_OK),'脚本缺少执行权限 '+name)
        files.add(name)
    check(files,'不能使用空清单')
    return files


def inventory(root):
    check(digest(member(root,RUN))==RUNTIME,'运行清单版本不符')
    run=verified(root,RUN)
    expected={'settings.json','peer_review.py','second_opinion.py','pilot_mcp.py'}
    expected.update('vaks/'+f.name for f in (root/'vaks').iterdir()
                    if f.suffix in {'.py','.json','.txt','.zlib'})
    check(len(run)==74 and expected==run,'运行文件集合不符')
    files=verified(root,DELIVERY)
    check(run|{RUN,'lab/evidence42.json','lab/extra42.json','lab/workbench42.html',
               'lab/verify_precision42.py','lab/onset42.py','lab/arrival42.py','lab/attribution42.py',
               'lab/catalogue42.py','打开验收.html','交付记录.md','验证交付.command'}<=files,
          '交付缺少必需文件')
    for folder in ('','vaks','tests','lab','tools','dev','extensions/collect'):
        for p in (root/folder).iterdir():
            if p.suffix in {'.py','.pyc','.so','.pyd','.command','.cjs','.html','.js'} and p.is_file():
                check(p.relative_to(root).as_posix() in files,'有清单外的运行或测试程序 '+p.name)
    return len(run),len(files)


def verify_main(d):
    from . import evidence42 as e, contrast42 as c, rulings42 as r, query_report42 as q
    check(d['format']==2 and d['method']=='public-development-only' and
          d['harness']==e.harness(),'开发对照版本不符')
    check(d['repeats']==3 and d['orders']==[list(e.SIDES),list(reversed(e.SIDES)),list(e.SIDES)],
          '对照顺序不符')
    check(d['baseline']['question_inputs']==d['candidate']['question_inputs'],'问题集合不同')
    for name,key in [('R1','baseline'),('R5','candidate')]:
        side=d[key]
        check((side['revision'],side['engine'])==ENGINES[name],'历史版本不符 '+name)
        if name=='R5':
            check(side['pressure_head']==ENGINES[name][0],'主对照计时快照不符')
        controls,edits=side['contrast42'],side['rulings42']
        check(controls['input_sha256']==c.input_digest()==c.FROZEN_INPUT and
              edits['input_sha256']==r.checksum(r.INPUT)==r.FROZEN_INPUT,'开发材料发生变化')
        for g in controls['groups']:
            check(c.summarize(g['rows'])==g['summary'],'无关对照分组计数不符')
        u=[dict(row,pair=(g['domain'],row['pair'])) for g in controls['groups'] for row in g['rows']]
        check(c.summarize(u)==controls['total'] and len(u)==68,'无关对照总数不符')
        for g in edits['groups']:
            check(r.score(g['rows'])==g['summary'],'更正分组计数不符')
        z=[x for g in edits['groups'] for x in g['rows']]
        check(len(z)==90 and r.score(z)==edits['total'],'更正总数不符')
        for route in r.INPUT['routes']:
            check(r.score([x for x in z if x['route']==route])==edits['by_route'][route],
                  '分途径计数不符')
        for k in ('boundary','without_preload','positive'):
            check(q.answers(side[k]['rows'],side['history_lookup']=='available')==side[k],'提问复算不同 '+k)
        for t,n in (('replay24',24),('competition16',16),('multi37',37)):
            x=side['history'][t]
            check(len(x['rows'])==n and q.ranked(x['rows'])==x,'历史复算不同 '+t)
    e.check_prior(d['prior_r4'])
    from .paired42 import paired
    paired(dict(baseline=d['prior_r4'],candidate=d['candidate']))
    cli=d['cli']
    check(cli['count']==len(cli['steps'])==23 and cli['temporary_directory_removed'] and
          all((s['outcome'],s['expected']) in (('ok','ok'),('rejected','reject')) for s in cli['steps']),
          '命令行核对记录不完整')
    check(e.engine_hash(ROOT)==d['candidate']['engine']==cli['engine']==d['jurisdiction']['engine']
          and e.query_hash(ROOT)==d['candidate']['query_hash'],'当前程序、词典或设置与报告不同')


def reports():
    from . import extra42
    verify_main(json.loads((ROOT/'lab/evidence42.json').read_text()))
    ext=json.loads((ROOT/'lab/extra42.json').read_text())
    extra42.verify(ext)
    for key,item in ext['series'].items():
        check((item['revision'],item['engine'])==ENGINES[key],'补充对照版本不符 '+key)


def main():
    check(__debug__,'请使用正常模式，不能关闭断言')
    run,full=inventory(ROOT)
    print(f'运行清单 {run}/{run}，交付清单 {full}/{full}（清单自身除外）。')
    print('交付清单 SHA-256',digest(ROOT/DELIVERY))
    reports()
    print('五版运行指纹及公开开发对照的输入与逐项计数核对完成。')
    from .workbench42 import page
    check(page()==(ROOT/'打开验收.html').read_bytes(),'当前情境回放与静态页面不符')
    print('已用临时分区重建验收页，内容一致。独立复验结论另见交付记录。')


if __name__=='__main__':
    main()
