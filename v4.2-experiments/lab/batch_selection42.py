"""Replay AI1 and AI2 on the two pre-development selection studies.

These are fixed retrieval controls, not model outputs. Study one uses both
directions, study two varies only the arrival partition (not the final texts).
"""
from collections import defaultdict

from lab.scenario42 import sandbox
from vaks.initiative42 import Inquiry, PROFILE
from vaks.notebook import Book
from vaks.workspace import Workspace

cases=[
("预约", "陶艺馆周末只接待持有效预约的社团。", "星河社计划周六到陶艺馆参观，已申请团体入馆。",
 "陶艺馆周六入馆预约成功，星河社可凭回执参观。",
 "陶艺馆因设备检修，取消周六全部入馆预约，包括此前已确认的社团。",
 "陶艺馆周六入馆预约成功，{0}社可凭回执参观。"),
("活动","海报工坊每桌只能坐四人，不允许加椅。","向日葵组报名海报工坊，活动编号为 HX72。",
 "海报工坊向日葵组的出席人数改为十三人。",
 "场地分配表记载，HX72 只获分配三张桌子。",
 "海报工坊{0}组的出席人数改为十一人。"),
("舞台","合唱演出必须使用两只不同的无线话筒。","青鸟剧社演出的最后一幕为双人合唱，代号蓝桥。",
 "青鸟剧社蓝桥的两只无线话筒已调试完毕。",
 "设备故障公告，蓝桥右侧的收音装置损坏，直到散场后才会修复。",
 "青鸟剧社{0}的两只无线话筒已调试完毕。")]
names=('白松','红叶','飞雪','明月','海风','朝阳','新竹')
noise=('鱼缸滤棉周末更换。','读书会讨论童话结局。','自行车后轮有点漏气。','明早去买蓝色信封。','旧书店改卖明信片。','他修好了门把手。','新刻的木章有点偏。')


def populate(s,cas,kind):
    label,rule,plan,a,b,tpl=cas
    old={'rule':rule,'plan':plan}
    old.update({f'u{i}':x for i,x in enumerate(noise)})
    for k,x in old.items():s.put(k,x)
    s.sync()
    peers={'a':a,'z':b}
    if kind=='无关':peers.update({f'm{i}':v+'今天开始记录。' for i,v in enumerate(noise)})
    if kind=='相似':peers.update({f'm{i}':tpl.format(v) for i,v in enumerate(names)})
    for k,x in peers.items():
        s.put(k,x)
    return s.sync()


# 以触发文档为固定起点，其余 3 份指定原文不随分批方式而改变。
test_sets=[
('借车','晴空社借用赤桥单车站的车，集合人数为十七人。',[
'赤桥单车站可供晴空社使用的单车共有十八辆。','晴空社借用的赤桥单车中有两辆正在修理，无法出借。','晴空社本次骑行每人必须单独使用一辆车。'],[
'北区单车站为云帆社提供了十七辆单车。','晴空社过去借用旧桥单车站的十辆车。','赤桥单车站的推车适合搬运行李。','晴空社集合地点为地铁站。']),
('排练','红枫合唱团周日申请在松树厅排练两个小时。',[
'松树厅周日向红枫合唱团开放时间为十四点到十六点。','松树厅周日最后半小时留给清洁，不能排练。','红枫合唱团要求两个小时的排练必须连续。'],[
'红枫合唱团周日申请在榕树厅排练两个小时。','松树厅周日的排练室可放钢琴。','红枫合唱团周六在松树厅排练了两个小时。','枫叶合唱团周日租用了另一个厅。']),
('剧本','晨星剧本的终场共有九位演员从后门登场。',[
'晨星剧本中两次从后门登场至少间隔五秒。','晨星剧本的终场留给登场的时间为十二秒。','晨星剧本每次从后门登场的演员最多三位。'],[
'晨星剧本的终场共有九位演员从后门退场。','晨星剧本的中场共有九位演员从后门登场。','晨星剧本前门供群众演员使用。','夜星剧本的终场从后门登场。']),
('工坊','云舟工坊的午场有二十五名学员要完成木刻练习。',[
'云舟工坊木刻练习一人要用两块板材。','云舟工坊午场有五十块木刻板材。','云舟工坊午场的木刻板材须留出三块做示范，学员不能用。'],[
'云舟工坊的晚场有二十五名学员要完成木刻练习。','云舟工坊的午场有二十五名学员要完成书法练习。','云舟工坊木刻练习报名费保持不变。','青舟工坊的午场木刻练习有二十五名学员。'])
]




PROFILES = {
    'ai1_4': dict(PROFILE,batch=False,rounds=0),
    'ai2_4': dict(PROFILE,rounds=0,diversify=False),
    'ai2_4_plus': dict(PROFILE,rounds=0,diversify=True),
    'ai1_6': dict(PROFILE,batch=False,initial=6,rounds=0),
    'ai2_6': dict(PROFILE,initial=6,rounds=0,diversify=False),
    'ai2_6_plus': dict(PROFILE,initial=6,rounds=0,diversify=True),
    'ai1_8': dict(PROFILE,initial=8,limit=8,rounds=0,batch=False),
    'ai2_8': dict(PROFILE,initial=8,limit=8,rounds=0),
}


def select(book,event,seed,method):
    task=Inquiry(book,seed,revision=event['revision'],**PROFILES[method])
    task.packet()
    got={r['doc_id'] for t,r in task.refs.items() if t!='C'}
    return got,task.metrics['search_calls'],task.read


def paired():
    out=defaultdict(list)
    for case in cases:
        for kind in ('两份','无关','相似'):
            with sandbox(domain='活动') as s:
                event=populate(s,case,kind)
                with Workspace.open(s.run,semantic='off') as ws:
                    for seed in ('a','z'):
                        peer='z' if seed=='a' else 'a'
                        for mode in PROFILES:
                            got,q,ch=select(Book(ws,s.domain),event,seed,mode)
                            out[mode].append([peer in got, {'rule','plan'}<=got,
                                              {peer,'rule','plan'}<=got, q, ch])
    return {mode:dict(n=len(rows),peer=sum(c[0] for c in rows),
                      old=sum(c[1] for c in rows),all=sum(c[2] for c in rows),
                      calls=sum(c[3] for c in rows),chars=sum(c[4] for c in rows))
            for mode,rows in out.items()}


def partitioned():
    out=defaultdict(list)
    for label,anchor,facts,extras in test_sets:
        for n in range(4):
            with sandbox(domain='活动') as s:
                for i,x in enumerate(noise):
                    s.put('u'+str(i),x)
                for i,x in enumerate(extras[:2]):
                    s.put('x'+str(i),x)
                for i,x in enumerate(facts):
                    if i>=n:
                        s.put('f'+str(i),x)
                s.sync()
                for i,x in enumerate(extras[2:]):
                    s.put('y'+str(i),x)
                for i,x in enumerate(facts):
                    if i<n:
                        s.put('f'+str(i),x)
                s.put('seed',anchor)
                event=s.sync()
                with Workspace.open(s.run,semantic='off') as ws:
                    for mode in PROFILES:
                        got,q,ch=select(Book(ws,s.domain),event,'seed',mode)
                        out[mode].append((label,n,{'f0','f1','f2'}<=got,q,ch,frozenset(got)))
    def totals(rows):
        return dict(n=len(rows),all=sum(r[2] for r in rows),
                    calls=sum(r[3] for r in rows),chars=sum(r[4] for r in rows),
                    same=sum(len({r[5] for r in rows if r[0]==t[0]})==1 for t in test_sets),
                    splits=[sum(r[2] for r in rows if r[1]==n) for n in range(4)])
    return {mode:totals(rows) for mode,rows in out.items()}


def crowded():
    """Move one exception across template rows. Count exposure, not correctness."""
    counts=defaultdict(lambda:defaultdict(int))
    for name,size in [('取消',8), ('名额',8), ('日期',8), ('纸张',8), ('纸张',16), ('纸张',48)]:
        marks=range(size) if name!='纸张' else sorted({0,1,2,4,7,size//2,size-2,size-1})
        for mark in marks:
            with sandbox(domain='书院') as s:
                if name=='纸张':
                    s.put('rule','木版画工坊给每一组安排同一位指导老师。')
                    s.put('old','木版画工坊在开始前须将材料分配到组。')
                    s.sync()
                    for i in range(size):
                        n=7 if i==mark else 4
                        s.put(f'p{i:03d}',f'周末木版画工坊第{i+1}组的记录，每人领{n}张纸，并在三楼取材料。')
                    seed='a'
                    expected=f'p{mark:03d}'
                    s.put(seed,'周末木版画工坊计划给每一组都发同样数量的纸，需要核对分组记录。')
                else:
                    for i,line in enumerate(noise):
                        s.put(f'old{i}',line)
                    s.put('rule','银河戏社的周末演出按场次检票，一场一票。')
                    s.put('week','银河戏社周末演出的团体票只在服务台领取。')
                    s.sync()
                    for i,label in enumerate(('晨星','红日','低云','晚霞','微风','春雨','冬雪','秋月')):
                        start=f'银河戏社的周末演出安排，{label}场'
                        if name=='取消':
                            state='取消' if i==mark else '照常'
                            text=f'银河戏社的周末演出安排，第{label}场{state}，请各位安排好出行。'
                        elif name=='名额':
                            state='九' if i==mark else '六'
                            text=start+f'每队可有{state}位观众，请签到。'
                        else:
                            state='12' if i==mark else '11'
                            text=start+f'的取票截止日期调整到四月{state}日，逾期不留票。'
                        s.put(f'r{i}',text)
                    seed='seed'
                    expected=f'r{mark}'
                    s.put(seed,'银河戏社周末演出的团体安排已公布，我想确认所有场次是否都照常且名额相同。')
                event=s.sync()
                with Workspace.open(s.run,semantic='off') as ws:
                    item=counts[name+str(size)]
                    item['n']+=1
                    for mode in ('ai2_6','ai2_6_plus'):
                        got,calls,chars=select(Book(ws,s.domain),event,seed,mode)
                        item[mode]+=int(expected in got)
                        item[mode+'_calls']+=calls
                        item[mode+'_chars']+=chars
    return {k:dict(v) for k,v in counts.items()}


if __name__=='__main__':
    print('同批与干扰',paired())
    print('分批一致性',partitioned())
    print('同模板例外',crowded())
