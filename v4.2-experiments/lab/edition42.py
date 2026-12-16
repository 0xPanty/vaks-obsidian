"""Developer challenge for prior quantities.  Never use shorthand to approve a new rule."""
from lab import verbatim42 as v

OLD=(
    ('财务大写',v.B,'芦湾客运站普通乘客每次托运行李不超过贰件。'),
    ('繁体财务数字',v.B,'芦湾客运站普通乘客每次托运行李不超过貳件。'),
    ('单位空格',v.B,'芦湾客运站普通乘客每次托运行李不超过 2 件。'),
    ('数字换成大写',v.W,'棠溪寄递站的东街窗口于壹拾伍点叁拾分停止收件。'),
    ('分隔符',v.W,'棠溪寄递站东街窗口15.30停止收件。'),
    ('小时后空格',v.W,'棠溪寄递站东街窗口15 : 30停止收件。'),
    ('三点半',v.W,'棠溪寄递站的东街窗口在下午三点半停止收件。'),
    ('换词仍有截止时刻',v.W,'棠溪寄递站东街窗口收寄截止今天仍是15:30。'),
    ('未重复动作仍载明数量上限',v.B,'芦湾客运站普通乘客行李限额每次上限2件。'),
)
COST=(
    ('同站检修',v.W,'棠溪寄递站的东街窗口在15:30例行清洁。'),
    ('同站另一窗口检修',v.W,'棠溪寄递站的西街窗口在15:30例行清洁。'),
    ('同站另一窗口截止',v.W,'棠溪寄递站的西街窗口在15:30停止收件。'),
    ('另一站和柜台',v.W,'南湾寄递站的北街窗口在15:30停止收件。'),
    ('同站其他物品',v.B,'芦湾客运站普通乘客领取纪念品2件。'),
    ('同一件数不同业务',v.B,'芦湾客运站普通乘客获赠行李标签2件。'),
    ('同一件数不同人',v.B,'芦湾客运站的贵宾乘客每次最多托运2件行李。'),
    ('另一站和人员',v.B,'南湾客运站的贵宾乘客每次最多托运2件行李。'),
)


def cases():
    return [v.case(group,name,g,body=v.B1 if g==v.B else v.W1,history=old)
            for group,rows in (('prior_form',OLD),('other_event',COST)) for name,g,old in rows]


FROZEN='456bd1ba0170da34cb2005c602505903645287dad585e9eca213e8b258abb17f'


def score(rows):
    if v.checksum(cases())!=FROZEN:
        raise ValueError('旧值转写开发材料被改动')
    if [(r['label'],r['group']) for r in rows]!=[(e['label'],e['group']) for e in cases()]:
        raise ValueError('数字变体对照缺项')
    return {group:dict(n=len(items),approved=sum(r['signed'] for r in rows if r['group']==group),
                       cited=sum(r['cited'] for r in rows if r['group']==group))
            for group,items in (('prior_form',OLD),('other_event',COST))}


def run():
    rows=[v.trial(e) for e in cases()]
    return dict(inputs=v.checksum(cases()),rows=rows,scores=score(rows))


if __name__=='__main__':
    import json
    print(json.dumps(run(),ensure_ascii=False,indent=2))
