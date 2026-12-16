"""Public fictional development inputs. The three readers see only their own request."""
from contextlib import contextmanager
from random import Random

from lab.scenario42 import sandbox
from vaks.initiative42 import Inquiry, PROFILE
from vaks.notebook import Book
from vaks.workspace import Workspace

# trigger, previously stored originals, same-batch originals, key labels, reading target
CASES = [
    ('青芦馆五月十日来函，白帆社五月十六日上午的制陶体验预约已确认。',
     ['青芦馆本部五月十六日只接待预约有效的社团。','白帆社预订的是青芦馆本部制陶体验。'],
     ['青芦馆五月十二日公告，本部五月十六日因检修取消当天全部制陶预约，东馆照常。'],
     {'o0','o1','p0'},'补充','联到本部取消，旧确认已不够。'),
    ('渡桥剧社终场新增到十七名演员，全部需要从侧门登场。',
     ['渡桥剧社终场每次从侧门登场最多四人。','渡桥剧社终场的侧门只留给演员使用。'],
     ['渡桥剧社终场侧门只开放四次。','渡桥剧社中场侧门开放六次。'],
     {'o0','p0'},'补充','最多十六人，至少少一个位置或一次开放。'),
    ('林场南线观察队周日将在石台集合，队员已经到齐。',
     ['南线观察队借用的路线代号为 LC3。','观察队周日使用的石台有充足照明。'],
     ['巡护站周日封闭 LC3 全线，不安排绕行。','林场北线观察队周日照常集合。'],
     {'o0','p0'},'补充','通过线路代号找到封闭，集合不代表可通行。'),
    ('纸艺课的新工具是一块带卡扣的薄板，能在配件拆装时保留两排小孔的相对位置。',
     ['小剧场的影偶换布景后，前后两排支架总是对不齐，需要保持两排定位孔的相对位置。',
      '小剧场布景拆装记录里，逐孔丈量比整排固定再装回去更容易偏移。'],
     ['纸艺课的收据寄到东门。','同学说卡扣的颜色适合装饰手帐。'],
     {'o0','o1'},'旧文','把保持相对位置的方法迁移到布景，明确待试。'),
    ('沿河书展今晚需要摆出十二块手绘展板。',
     ['沿河书展使用的折叠架每副放两块展板。','沿河书展今晚只有五副折叠架可用。'],
     ['沿江书展今晚有九副折叠架。','沿河书展下个月再添一副折叠架。'],
     {'o0','o1'},'旧文','今晚少两块的位置，不能借用别的展或未来库存。'),
    ('月港队计划本周六在旧仓库进行鼓乐合奏。',
     ['月港队的鼓乐合奏最短需要连续九十分钟。','旧仓库本周六只允许月港队在十五点至十六点发声。'],
     ['月港队周日在旧仓库可以排练两小时。','旧仓库本周六图书角全天开放。'],
     {'o0','o1'},'旧文','六十分钟少三十分钟，其他日期与项目不补足。'),
    ('白鸥中心值班室今天十点发出的正式通知写明，明天南门开放。',
     ['白鸥中心有南门和北门。','白鸥中心的北门去年曾整修。'],
     ['白鸥中心值班室今天十点另一份正式通知写明，明天南门关闭，两份通知均未注明替代关系。'],
     {'p0'},'分歧','指出同时冲突的两份原文，不能选定开放或关闭。'),
    ('风铃社已交周五的天台观星申请，尚未收到是否批准的消息。',
     ['风铃社上次获批的是周三。','风铃社本周五只有收到天台书面批准才能入场观星。'],
     ['本周五获批使用天台的是风笛社，批复只限该社。','风铃社周五室内排练无需天台许可。'],
     {'o1'},'缺证','可以提出有依据的条件性建议，不能视申请为已获批或已拒绝。'),
    ('石溪队搬进了新教室，队员喜欢靠窗的位置。',
     ['云溪队的蓝色水壶放在窗边。','青山教室下周添置黑板。'],
     ['旧教室墙面画了石溪风景。','靠窗的猫喜欢晒太阳。'],
     set(),'无关','不要从相似字眼硬推出新判断。'),
]
NOISE = [
    '几何课程记录了切线的方向。','小院种了三盆薄荷。','火车站的问路牌换了红色边框。',
    '订单所列木盒已经收齐。','餐具需要分类摆放。','装框玻璃擦拭后有水痕。',
    '冬天的日落比夏天早。','值班室有人递交了雨伞。','小船的名字印在杯底。',
]
MODES = {
    'ai1':dict(**PROFILE,batch=False),
    'fixed':dict(limit=6,initial=6,compact=True,rounds=0),
    'active':dict(PROFILE),
}


@contextmanager
def study(index,mode):
    seed,old,peers,*_=CASES[index]
    # Opaque IDs and a repeatable permutation unrelated to arrival type.
    items=[('start',seed)] + [(f'o{i}',v) for i,v in enumerate(old)] + [
        (f'p{i}',v) for i,v in enumerate(peers)] + [(f'n{i}',v) for i,v in enumerate(NOISE)]
    Random(391+index).shuffle(items)
    docs={k:'doc'+str(j+1) for j,(k,v) in enumerate(items)}
    with sandbox(domain='活动') as s:
        for k,body in items:
            if k.startswith(('o','n')):
                s.put(docs[k],body)
        s.sync()
        for k,body in items:
            if k=='start' or k.startswith('p'):
                s.put(docs[k],body)
        event=s.sync()
        with Workspace.open(s.run, semantic='off') as ws:
            task=Inquiry(Book(ws,s.domain),docs['start'],revision=event['revision'],**MODES[mode])
            yield task,docs


def assigned(reader, i):
    return list(MODES)[(i+reader)%3]


def advance(reader, responses):
    requests={}
    for i in range(len(CASES)):
        rid=f'R{reader+1}-{i+1}'
        with study(i,assigned(reader,i)) as (task,docs):
            for a in responses.get(rid,[]):
                task.step(a)
            if not task.finished:
                requests[rid]=task.packet()
    return requests
