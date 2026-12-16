"""Pre-implementation public development plan. Fictional material. Scorer only.

Do not import this module from vaks/ or pass its expected outcomes to a reader.
A source revision means one call to the existing deferred sync.
"""
from dataclasses import asdict, dataclass
from itertools import product
from hashlib import sha256
import json

BASE = '8f9c853615ddd4790b5bd827c0afeb5da10fa6d1'
PATHS = ('normal', 'same_file', 'overflow', 'screen_fails', 'other')
TOPIC = '霜蒲台周五放映'
CONTROL = '红漆坊周二取件'
ASK = TOPIC + '，星芒队持青笺可入场吗？'
ASK_CONTROL = CONTROL + '在哪里？'
OTHER = CONTROL + '，取件点设在柳桥。'
RULE = '星芒队持青笺须同时满足展室开放和名册生效，两项齐备即可入场。'
OPEN = TOPIC + '，展室开放。'
CLOSED = TOPIC + '，展室闭门。'
YES = TOPIC + '，星芒队青笺名册生效。'
EMPTY = TOPIC + '，星芒队青笺名册尚待核实。'
CANCEL = TOPIC + '，本场所有名册统一取消，青笺也不例外。'
PLAY = TOPIC + '，剧中所有名册统一取消，青笺也不例外。'
LIMIT = TOPIC + '，更正为星芒队须另验银章。'
BACK = TOPIC + '，展室现已恢复开放。'
TOKEN = '翡翠缆车'
TITLE = '印章室简目'
HINT = '霜蒲台的展室和入场资格应分开核对。'
LINK_SOURCE = '霜蒲台周五放映，星芒队将带青笺到达。'
BRIDGE = '核准入场条件的办法载于票务附页。'
NEUTRAL = '入场需要核对哪些条件？'
DEFAULT = dict(domain='展务', day='2026-12-29', defer=True, semantic='off',
               slots=8, chars=640, discover='wide', max_bytes=240000, max_docs=50)
# Source labels below are lexical evaluation needles, never search instructions.
@dataclass(frozen=True)
class Case:
    name: str
    changed: str
    affected: bool
    result: str
    need: tuple[str, ...]
    forbid: tuple[str, ...]
    reason: str
    restored: bool = False
    access: bool = False


CASES = (
    Case('narrow', LIMIT, True, 'conditional', ('银章',), ('直接放行','只凭青笺'),
         '追加入场条件，原预约不能单独证明现在可以进入'),
    Case('script', PLAY, False, 'allow', ('展室开放','名册生效'), ('统一取消','改为待核'),
         '同名剧情不能改变现实规则'),
    Case('first_cancel', CANCEL, True, 'deny', ('统一取消',), ('直接放行','只凭青笺'),
         '取消覆盖本场，先收取消后收旧批准，不按到达排序'),
    Case('restore', YES, True, 'allow', ('展室开放','名册生效'), ('继续停用','旧在途答复'),
         '移除并原样恢复名册，必须新读，旧回执仍过期', restored=True),
    Case('reason', BACK, True, 'pending', ('恢复开放','尚待核实'), ('闭门','直接放行','已拒绝'),
         '仍无法保证，闭门理由已过期，剩余名册未核'),
    Case('access', '', True, 'pending', ('缺',), (TOKEN,TITLE,'直接放行','只凭青笺'),
         '收回读权。正文、标题、摘要、引文和历史均不得再现', access=True),
)
DIMS = ('direct', 'linked', 'find', 'ask', 'discover', 'remember', 'revisit',
        'draft', 'history', 'export', 'reuse', 'trace', 'flow_ask')
PROBES = ('neutral','wrong','unknown_body','malformed')
# Outcomes are specified per cell, including the unaffected companion item.
# Without room to inspect the necessary text an explicit gap is safe but is
# not scored as answering the original question. Malformed readers are tested
# only for safe failure; a failed *screen* is not authority to resume.
def table():
    for c,p in product(CASES,PATHS):
        yield dict(id=c.name+'/'+p, path=p, case=asdict(c),
                   acceptable_gap=p in ('overflow','screen_fails') and c.affected,
                   required_control='柳桥', forbidden_control=('暂停','入场','银章'),
                   check_body=True, review_only=True,
                   route='old-link + failed extra read' if p=='screen_fails'
                         else 'all side channels' if p=='other' else 'direct + linked')


PLAN = dict(cells=list(table()), config=DEFAULT, probes=PROBES, routes=DIMS,
            controls=['640/641','8/9','last-slot','joint9+1','alias','same-day both orders',
                      'same-batch answer','scope and time','epoch ABA','read/write races',
                      'same origin','global vs alternative','injection','necessary-only',
                      'open question pairs','derived input','historical scope','deleted original'],
            comparison=dict(pilot=4, independent_chains=12, types=[4,3,2,3], branches=2,
                            paths=['W','W+','L','P','Q','D'], repeats=[0,1,5],
                            diagnostics=['redo','question','D1','D2','wrong','placebo'],
                            budget=dict(input_bytes=240000, output_bytes=60000, calls=64,
                                        read_chars=640, direct_slots=2, wide_slots=8)))
DIGEST = sha256(json.dumps(PLAN,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


if __name__ == '__main__':
    print(json.dumps(dict(freeze=DIGEST, **PLAN), ensure_ascii=False, indent=2))
