"""Follow-up cost and interference checks, declared *after* the main pilot.

These are repeated cases and purposefully bad links, not extra independent
successes. No production behavior depends on the tests.
"""
from lab.discovery_cases42 import PILOT, LATER
from vaks.answer42 import lookup, _lookup
from vaks.discovery42 import discover
from vaks.learning import require
from vaks.trail42 import remember

CROWD = PILOT | LATER
WRONG = ('05','10','15')
# Equal-sized second readings. Match visible length *and* encoded byte count.
# Source a is the known transfer example. New decoys were written for this probe.
UNRELATED = {
    '07': '当天装台时，排练桌的正面摆着一本崭新的道具图册和一张座位名单。',
    '08': '每次开场之前，幕布上的戏名都要请人核对，后台还有几张新印的演出海报。',
    '14': '灯架运到之后，工作人员把装完灯架的纸箱整齐地堆在墙角里。',
}


def compare_slots(book, question, *, allow_swap=False, **opts):
    """Adversarial comparison only. Never exposed by the application."""
    require(type(allow_swap) is bool, '对照选项无效。')
    if not allow_swap:
        return lookup(book, question, **opts)
    def reserve(direct, limit):
        return direct[:limit-1] if limit > 1 else None
    return _lookup(book, question, reserve, **opts)


def crowd(book, story, decide):
    return lookup(book, story.question, limit=8, decide=decide,
                  purpose='creative' if story.purpose == 'creative' else 'fact')


def interfere(book, revision, story, decide, *, swap):
    # An adversarial stand-in supplies a bogus relationship between real
    # passages. Do not let a real reader see its text or any expected mark.
    def inject(p):
        basis = {k:'强行并列两条材料' for k,v in p['materials'].items()
                 if v['text'] in (story.new, story.old[1])}
        return dict(action='propose', basis=basis, idea='两条资料一定有关。',
                    scope='相似名称', risk='同名误认', check='重新找当前文件。')
    links = remember(book, discover(book, revision, inject, mode='ai2'))
    require(len(links) == 1, '干扰用关系构造失败。')
    return compare_slots(book, story.question, method='linked', links=links, allow_swap=swap,
                         decide=decide)


def matched_packets(key):
    """A reader-only control. Do not attach invented filler to an original."""
    from vaks.answer42 import GUIDE, TRY
    story = CROWD[key]
    actual = story.old[0]
    decoy = UNRELATED[key]
    require(len(decoy.encode()) == len(actual.encode()) and len(actual) == len(decoy),
            '干扰段的字数与字节不匹配。')
    for alt in (decoy, actual):
        yield dict(question=story.question, instructions=GUIDE % 'trial' + TRY,
                   materials={k:dict(text=v) for k,v in zip(('R1','R2','R3','R4'),
                     (story.new, alt, '会后由值班人把日程表放回原处。', '文具柜的纸张周一补齐。'))})
