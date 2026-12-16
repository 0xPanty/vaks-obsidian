"""Build the offline AI1 walkthrough from verified, fictional development data."""
from __future__ import annotations

from argparse import ArgumentParser
from hashlib import sha256
import json

from lab.initiative42 import HERE, cases, group
from lab.try_ai42 import replay_extra
from lab.verify_ai42 import verify, manifest

OUTPUT = HERE.parent / '试用主动联想.html'
TITLES = (
    '寄丢的季刊能否免费补寄？', '看完电影，还赶得上末班船吗？', '这支镜头能用除尘券吗？',
    '第七场的铜哨会穿帮吗？', '舞台剧能沿用广播剧的设定吗？', '纸船放进茶杯后，应该在哪见面？',
    '诗背得更多，能归功于练习方法吗？', '顺着会背，打乱就忘了，怎么练？',
    '周六能拿旧卡去另一家店吗？', '出门拔掉插排，会影响浇水吗？', '晚八点半，还能去南门取包吗？',
    '口译时改过的数字，怎样不读错？',
)
FRESH = (
    '取完烘干的衣服，能赶上船吗？', '右栏空着，左栏还能多放一个字吗？',
    '做纸偶的小工具，能帮上别的忙吗？', '周三晚，三号厅的钥匙给谁？',
    '拓印更清楚，靠的是垫布还是墨浓？', '喜欢的人更多，比例也更高吗？',
    '换了叙述者，台词还说得通吗？', '录音中间的十分钟为什么空白？',
    '投完最后一封信，还能登桥吗？', '拉绳开盒的纸片能用在舞台上吗？',
)


def brief(row, case, opinion):
    result = row['result']
    # Include the exact application excerpts and the unselected alternatives.
    # Never include ledger identity, temporary paths, arbitrary host HTML or user files.
    refs = {k: {name: v[name] for name in ('text', 'relative_path', 'start', 'end', 'excerpt_sha256')}
            for k, v in result.get('evidence', {}).items()}
    visible = [dict(key='N' + str(i), text=case['documents'][doc],
                    used=doc in row['selected']) for i, doc in enumerate(row['seen'], 1)]
    missed = [dict(text=case['documents'][doc], seen=doc in row['seen'])
              for doc in case['needed'] if doc not in row['selected']]
    return dict(output={k: result[k] for k in ('questions', 'basis', 'idea', 'scope', 'check', 'risk', 'reason')
                        if k in result},
                refs=refs, visible=visible, missed=missed, exact=row['exact'], positive=row['positive'],
                turns=row['metrics']['reader_calls'], cost=row['metrics']['input_bytes'], opinion=opinion)


def payload():
    reports, review, updates, advice = verify(default=False)
    items = {}
    for fresh, titles, modes in [
        (False, TITLES, ('active', 'direct', 'compact', 'mixed_six', 'mixed_reserve', 'mixed_active')),
        (True, FRESH, ('fresh_six', 'fresh_reserve')),
    ]:
        data = {m: group(m) for m in modes}
        for (rid, raw), title in zip(cases(fresh).items(), titles, strict=True):
            key = ('F' + rid[1:]) if fresh else rid
            versions = {m: brief(reports[m]['rows'][rid], data[m][rid], review.get((m, rid)))
                        for m in modes}
            changes = {}
            if not fresh:
                for m, observations in updates.items():
                    changes[m] = [
                        dict(text=v['citation']['text'], quote=v['quote'], affected=v['affected'],
                             reason=v['reason'], verdict=v['verdict'], ref=v['citation']['excerpt_sha256'],
                             expected=v['expected'],
                             rationale=next(t['reason'] for t in raw['changes'] if t['impact']==v['expected']))
                        for v in observations['rows'].values() if v['case'] == rid]
                    changes[m].sort(key=lambda c: c['expected'])
            items[key] = dict(title=title, arrival=raw['arrival'], rationale=raw['rationale'],
                              versions=versions, changes=changes)
    files=manifest()
    files['live_case42.json']=sha256((HERE/'live_case42.json').read_bytes()).hexdigest()
    return dict(items=items, extra=replay_extra(), stats={m: r['stats'] for m, r in reports.items()},
                updates={k:v['counts'] for k,v in updates.items()}, advice=advice['counts'], files=files)


def render(data):
    template = (HERE / 'ai1.html').read_text(encoding='utf-8')
    if template.count('__PAYLOAD__') != 1:
        raise ValueError('试用页缺少数据位置')
    packed = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(',', ':'))
    return template.replace('__PAYLOAD__', packed.replace('<', '\\u003c').replace('>', '\\u003e')
                            .replace('&', '\\u0026').replace('\u2028', '\\u2028').replace('\u2029', '\\u2029'))


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    opts = parser.parse_args()
    html = render(payload()).encode()
    if opts.check:
        if OUTPUT.read_bytes() != html:
            raise SystemExit('回放与页面不一致，请核对。')
        print('页面与重新计算的内容一致。')
    else:
        OUTPUT.write_bytes(html)
        print(OUTPUT.name, len(html), 'bytes')
