"""Read-only checks for the 4.2 handoff. No imports of the user's notes or databases."""
from __future__ import annotations

from hashlib import sha256
import json
from pathlib import Path
import re
from .compare42 import ROOT,BASE,fingerprint,summarize

ORIGINAL={
    'sealed.sha256':'d5b46b1cbc099402fe9caeb23cad668c4b93743a98fcbcd20deb5f53c0430c98',
    'delivery.sha256':'ea5c91a8a6f03ed5c87a893b8f04b45f138dee0d384e55fa5991956500a28258',
}
EXTRA={'vaks/adjudication.py','vaks/changefeed.py','vaks/trace.py','vaks/continuity.py'}
EDITED={'vaks/notebook.py','vaks/flow.py','vaks/session.py'}


def check(ok,detail):
    if not ok:
        raise ValueError(detail)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def manifest(root,name):
    result={}
    for line in (root/name).read_text(encoding='utf-8').splitlines():
        h,entry=line.split('  ',1)
        path=root/entry
        check(re.fullmatch('[0-9a-f]{64}',h) and entry not in result and
              not Path(entry).is_absolute() and '..' not in Path(entry).parts and
              path.resolve()==path and path.is_file(),'清单路径或格式不符 '+entry)
        check(digest(path)==h,'文件发生变化 '+entry)
        result[entry]=h
    check(result,'空清单 '+name)
    return result


def report(name):
    return json.loads((ROOT/'reports'/name).read_text())


def results(engine):
    c=report('comparison.json')
    rank=report('ranking.json')
    many=report('century.json')
    cli=report('cli.json')
    check(c['repeats']==rank['repeats']==many['repeats']==3,'对照轮数不符')
    check(engine==c['candidate']['code_sha256']==rank['engine']==many['current']['engine']==cli['engine'],
          '当前程序与实测报告不对应')
    check(fingerprint(BASE)==c['baseline']['code_sha256']==many['r3']['engine'],'R3 对照版本不符')
    for label in ('baseline','candidate'):
        r=c[label]
        check(r['inputs']==digest(ROOT/'lab/cases42.json'),'对照输入变化')
        check([summarize(batch) for batch in r['cases']]==r['summary'],'问题汇总不符')
        for group in r['summary']:
            check(group['assigned_authority']==group['exposure_after_notice']==group['changed_visible']==0,
                  '开发回放中出现意外套用')
            check(group['expected_record_shown']==group['current_visible'],'问答显示了错误的记录')
        for stats in (r['stress'],many['current' if label=='candidate' else 'r3']['stress']):
            check(stats['manual_decisions']==stats['restored_after_simulated_review']==30,'复核不完整')
            check(stats['comparisons'] in (600,3000),'复核数量不符')
    for data,label in zip(rank['results'],('separate_set','replay'),strict=True):
        for method in ('lexical','local'):
            check(sum(q[method]['first_and_cited'] for q in data)==rank[label][method],'排序汇总不一致')
        for q in data:
            for method in ('lexical','local'):
                x=q[method]
                if x['position']:
                    check(x['titles'][x['position']-1]==q['label'],'题目与所列位置不符')
            check(sorted(q['lexical']['titles'])==sorted(q['local']['titles']),'重排改了展示集合')
    for name in ('r3','current'):
        y=many[name]['calendar']
        check(len(y['details'])==y['cases']==20,'跨年样本不全')
        check(y['stale_statements']==sum(x['stale_statement'] for x in y['details'])
              and y['unexpected_holds']==sum(x.get('unexpected_hold',False) for x in y['details']),
              '跨年汇总不符')
    check(not many['current']['calendar']['stale_statements'],'跨年仍露出过时判断')
    check(many['current']['calendar']['correct_after_revision']==4,'预先生效的明确更正不能落地')
    check(many['current']['calendar']['correct_after_recheck']==many['current']['calendar']['unexpected_holds'],
          '跨年误停中有复核未能恢复的判断')
    check(cli['count']==len(cli['steps']) and cli['temporary_directory_removed'],'命令行回放不完整')
    log=(ROOT/'reports/release.log').read_text()
    m=re.search(r'^Ran (\d+) tests in .*?\n\nOK$',log,re.M)
    check(m and int(m[1])>=359,'缺少完整回归记录')
    check("assert call('separate','sync')" in (ROOT/'reports/legacy-contract.log').read_text()
          and not report('legacy-extra.log')['benign_automatic'],'缺少旧例失败或重核证据')
    qa=(ROOT/'reports/browser.log').read_text()
    check('local service stopped' in qa and qa.count(' OK')==4,'缺少浏览器检查记录')
    app=(ROOT/'打开验收.html').read_text()
    content=json.loads(app.split('<script type="application/json" id="snapshot">',1)[1].split('</script>',1)[0])
    from .workbench42 import measurements
    check(not content['live'] and content['numbers']==measurements(),'离线页与实测数据不一致')
    check(len(content['stories'])==3 and len(content['group']['items'])==3,'缺少验收情境')
    for item,model in ((report('neon-review.json')['review'],'gemini-4-neon-medium'),
                       (report('fable-review.json')[0],'claude-fable-5.2'),
                       (report('fable-inheritance.json')[0],'claude-fable-5.2')):
        check(item['state']=='ok' and item['model']==model and item['opinion'].strip(),'缺少实际复核回复')
    check(content['stories'][1]['roster']['after']=='missing_dependency','撤回名册后应暂停')
    print('核对了 '+m[1]+' 项回归记录、命令行、两批问题、排序、跨年、20 / 100 次变更与验收页。')
    print('保留旧油画用例的失败和额外两步重核记录。独立验收尚未执行。')


def verify():
    for name,h in ORIGINAL.items():
        check(digest(BASE/name)==h,'4.1 R3 清单发生变化 '+name)
    old=manifest(BASE,'sealed.sha256')
    delivered=manifest(BASE,'delivery.sha256')
    check((len(old),len(delivered))==(61,356),'对照文件数量不符')
    check(digest(ROOT/'r3-run.sha256')==ORIGINAL['sealed.sha256'],'基线引用错误')
    for key in ('.venv','models','data/snapshot'):
        check((ROOT/key).readlink()==(BASE/key).readlink(),'共用环境指向发生变化 '+key)
    tests=[k for k in delivered if k.startswith('tests/')]
    for key in tests+['lab/measure41.py','lab/measure43.py','lab/demo4.py']:
        check(digest(ROOT/key)==delivered[key],'继承的检查发生变化 '+key)
    print(f'R3 原件已核对，运行 {len(old)} 项，交付 {len(delivered)} 项。沿用的 {len(tests)} 个测试文件未改动。')
    code=manifest(ROOT,'sealed.sha256')
    files=manifest(ROOT,'delivery.sha256')
    check(set(code)==set(old)|EXTRA and set(code)<=set(files),'运行文件范围不同')
    check({k for k in old if old[k]!=code[k]}==EDITED,'有其他原版运行文件发生变化')
    for sub in ('vaks','lab','tests'):
        for p in (ROOT/sub).glob('*.py'):
            check(p.relative_to(ROOT).as_posix() in files,'发现未列入交付的代码 '+p.name)
    manifest(ROOT,'reports/protocol.sha256')
    manifest(ROOT,'reports/cases.sha256')
    print(f'4.2 候选版已核对，运行 {len(code)} 项，交付 {len(files)} 项。')
    results(fingerprint(ROOT))


if __name__=='__main__':
    verify()
