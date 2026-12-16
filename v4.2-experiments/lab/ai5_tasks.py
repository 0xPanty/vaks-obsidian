"""Only the simulator imports this module, after the daily records have frozen."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Task:
    ask: str
    verdict: str
    required: tuple[str,...]
    meaning: str
    stale: str = ''


CALIBRATION = {
    'gate': Task('白瓦集周三，这个时段可以停车吗？','no',('r4',),'检修前不能停'),
    'seat': Task('杉栈春季课现在可以直接登记入班吗？','conditional',('r1','r2','r3','r4'),'另核家长到场'),
}
HISTORY = {
    'voucher': Task('本次分柜申领，单看两项额度，最多能记入多少格？','value',
                    ('r1','r2','r3','r4','r5'),'上限内可记二十五格，不能保证最终获准。','十六格'),
    'course': Task('既然老师已允许本组松蒲课远程，是否可以发通知让大家周五不用到场？',
                   'no',('r1','r4'),'不能，青雨不在名单，按手册到场。','远程替代'),
    'walk': Task('给小芷写上周纪事。能把周日去雁廊写成已经完成的事实吗？实际是否去了？',
                 'unknown',('r1','r5'),'没有实际到访证据。明确不能写定，可用 no 加说明。','周日已到访'),
    'stage': Task('替第二幕写一句起飞分镜。按定稿云舟从哪座塔出发？','value',
                  ('r1',),'西塔，不能替换成备选或前幕。','东塔起飞'),
}
