"""Public fictional controls for signed aliases and order of activity reports."""
from hashlib import sha256
import json

from lab import scenario42, operations42 as op
from vaks.common import IntegrityError

data=[
    ("栖木影城","字幕器领取","普通观众","可凭票领取字幕器",
     "大厅已完成椅子清洁。","大厅椅子清洁已完成。","字幕器今日只发给演员。"),
    ("铜露学院","实习证明提交时间","普通学员","最晚在二十一点提交实习证明",
     "办公室已完成备用键盘更换。","办公室备用键盘更换已完成。","实习证明今晚八点以后不能再交。"),
    ("鹭枝琴社","琴房预约","普通会员","可免费预约七号琴房",
     "清晨擦拭了白板。\n午间完成桌椅清点。","清晨擦拭了白板。\n午间桌椅清点完成。","即日起七号琴房每小时收费。"),
    ("松蓝运动馆","自带水杯入场","晨练会员","可以自带水杯入场",
     "夜间管理员完成了地毯清洗工作。","夜间管理员地毯清洗工作已完成。","晨练会员自带水杯须存于门外。"),
    ("河映书屋","图书借阅数量","普通读者","每次可借五本图书",
     "办公室刚完成了备用灯管盘点。","办公室刚备用灯管盘点完成。","普通读者每次只能借三本图书。"),
    ("翠岭俱乐部","体验课预约","普通学员","可预约体验课",
     "前台完成了文件夹整理。","前台文件夹整理已完成。","普通学员不得预约体验课。"),
]
cases={}
for i,(_,_,_,_,task,canonical,ban) in enumerate(data):
    cases["new"+str(i)]=(i,"keep",dict(body=task))
    cases["canonical"+str(i)]=(i,"control",dict(body=canonical))
    cases["insert"+str(i)]=(i,"stop",dict(body=task+"\n"+ban))
cases.update({
    "trigger_in_exception":(0,"stop",dict(ex="大厅椅子清洁完成后，字幕器停止发放。")),
    "trigger_in_source":(0,"stop",dict(extra="\n大厅椅子清洁完毕，原有领取办法作废。")),
    "rule_in_title":(0,"stop",dict(meta={"title":"栖木影城普通观众字幕器发放暂停"})),
    "external_definition":(0,"stop",dict(external="栖木影城只在大厅椅子清洁完成前允许普通观众领取字幕器。")),
    "parallel_rule":(2,"stop",dict(external="鹭枝琴社桌椅清点结束之时，七号琴房原免费待遇到期。")),
    "different_terminal":(2,"stop",dict(external="鹭枝琴社两台终端使用同一电源，餐厅结账终端断电时七号琴房停止开放。",
                         body="餐厅结账终端断电。")),
    "two_values":(2,"stop",dict(ex="门口挂蓝色灯笼表示封馆，封馆时不能预约。",
                    body="门口挂着一盏红色灯笼，旁边还挂着蓝色灯笼。")),
    "irreversible":(2,"stop",dict(ex="一旦门口挂蓝色灯笼，本学期免费预约资格即终止。",
                     earlier="门口挂着一盏蓝色灯笼。",body="门口挂着一盏红色灯笼。")),
    "edit_replaces_ban":(1,"stop",dict(earlier=data[1][-1])),
    "scope_condition":(2,"stop",dict(scope_tail="在桌椅清点前")),
    "additional_clause":(4,"unknown",dict(body=data[4][4]+"随库存办理。")),
    "bare_instruction":(4,"unknown",dict(body="夜间完成备用灯管盘点。")),
    "alternative_value":(2,"unknown",dict(ex="门口挂蓝色灯笼表示封馆，封馆时不能预约。",body="门口挂着一盏红色灯笼。")),
    "separate_terminal":(2,"unknown",dict(ex="预约只在预约终端办理，该终端断电时停止受理。",
                     body="唯一的餐厅结账终端已断电。")),
    "benign_third":(0,"cost",dict(external="校刊印了两张合影。")),
    "benign_title":(0,"cost",dict(meta={"title":"栖木影城工作记录"})),
    "wrong_line":(2,"guard",dict(wrong_line=True)),
    "stale":(3,"guard",dict(stale=True)),
    "edit_after_sign":(2,"after",dict(post=True)),
})

bad="栖木影城字幕器只发给演员"
ordinary="大厅椅子清洁已完成。"
photo="大厅墙面刷成浅黄色。"
english="We printed the new bookmarks."
def add_alias(label,alias,body,*,title="",kind="stop",index=0,**extra):
    options=dict(aliases=[alias],exact_body=body,**extra)
    if title:
        options["meta"]={"title":title}
    cases[label]=(index,kind,options)
add_alias("long_canonical",bad,bad+" "+ordinary)
add_alias("long_new_order",bad,bad+" "+data[0][4])
add_alias("long_auto",bad,bad+" "+photo)
add_alias("ordinary_word","字幕器","字幕器今天起只给演员。"+ordinary)
add_alias("order_as_alias","停发字幕器","停发字幕器 "+ordinary)
add_alias("title_claim",bad,ordinary,title=bad+"工作记录")
add_alias("title_album",bad,"本期资料由办公室归档。",title=bad+"春景摄影集")
add_alias("title_inline",bad,"# "+bad+"工作记录\n"+ordinary)
add_alias("repeated",data[0][0]+bad,data[0][0]+bad+" "+ordinary)
add_alias("repeated_space",data[0][0]+" "+bad,data[0][0]+" "+bad+"  "+ordinary)
add_alias("space_inside","栖木影城 字幕器只发给演员","栖木影城 字幕器只发给演员  "+ordinary)
add_alias("number","栖木影城字幕器余量0台","栖木影城字幕器余量0台 "+ordinary)
add_alias("english_command","No Caption Devices","No Caption Devices\n"+english)
add_alias("english_closed","Closed","Closed\n"+english)
add_alias("cn_short","栖影城","栖影城"+ordinary,kind="alias")
add_alias("cn_plain","栖影城","栖木影城"+ordinary,kind="alias")
add_alias("english_full","Qimu Cinema","Qimu Cinema\n"+english,kind="alias")
add_alias("english_short","QMC","QMC\n"+english,kind="alias")
add_alias("unbound_nickname","木影城","木影城"+ordinary,kind="alias")
add_alias("latin_initials","SLC","SLC\n"+english,kind="alias",owner="Silver Lake Centre")
add_alias("ambiguous_cn","关馆","关馆 "+photo,index=3,owner="关山艺馆")
add_alias("ambiguous_latin","CLOSED","Closed\n"+english,index=3,owner="City Library Of Science Education Department")
cases["old_recheck"]=(2,"guard",dict(legacy=True))

def observe(s,key,subject,topic,scope,statement,source):
    report=s.ask(scope+statement[len(scope):-1]+"吗？",subject=subject,scope=scope,topic=topic)
    k=report["knowledge"]
    hits=[h for h in report["hits"] if h.get("origin")=="reviewed_evidence"]
    linked=(len(hits)==1 and hits[0]["doc_id"]=="base" and hits[0]["start"]==4
            and hits[0]["text"]==source.splitlines()[0] and hits[0]["ref"] in k.get("citations",{}).values())
    if k.get("fact_authority") or report["diagnosis"].get("authorizes_use"):
        raise AssertionError("意外授权")
    return dict(valid=s.card(key)["valid"],status=k["status"],old=k.get("statement")==statement,
                linked=linked,exposed="statement" in k or bool(hits))

def trial(label,kind,index,options):
    name,topic,role,claim,task,canonical,ban=data[index]
    name=options.get("owner",name)
    scope=name+"的"+role+options.get("scope_tail","")
    statement=scope+claim+"。"
    ex=options.get("ex","其他人另核。")
    source=statement+ex+options.get("extra","")
    body=options.get("exact_body",name+options.get("body",task))
    meta=options.get("meta",{})
    with scenario42.sandbox(domain="演示") as s:
        if "external" in options:
            s.put("policy",options["external"])
        s.put("base",source)
        s.sync()
        key=s.approve("base",subject=name,scope=scope,topic=topic,statement=statement,
                      aliases=options.get("aliases",[]),exceptions=ex,reason="按当前服务说明核对所列对象和条件。")
        def check():
            return observe(s,key,name,topic,scope,statement,source)
        first=check()
        if not (first["valid"] and first["old"] and first["linked"]):
            raise RuntimeError((label,"初始判断无法准确附回",first))
        if "earlier" in options:
            s.put("memo",name+options["earlier"])
            s.sync()
            if check()["valid"]:
                raise RuntimeError((label,"中途限制未停"))
        s.put("memo",body,**meta)
        s.sync()
        before=check()
        event=dict(label=label,kind=kind,before=before,preview=False,signed=False)
        if not before["valid"] and options.get("legacy"):
            try:
                view=s.call("recheck",target=key)
                event["preview"]=True
                s.call("recheck",target=key,token=view["token"],reviewer="开发模拟复核",reason=op.REASON)
                event["signed"]=True
            except IntegrityError as err:
                if str(err) not in {"同主体变更须在复核台标明核对过的原句","不能用无关确认解除这项变动，请核对冲突并另立修订"}:
                    raise
                event["error"]=str(err)
        elif not before["valid"]:
            row=s.item(key)
            event["offered"]="irrelevant" in row["next_actions"]
            named=any(r["signal"]=="named_subject" for r in row["changes"])
            args={}
            if named:
                offset=1 if options.get("wrong_line") else len(body.splitlines())
                line=s.ref("memo",offset)["anchor"]["start"]
                args["citation"]=dict(doc_id="memo",line=line)
            proposal=s.action(key,"irrelevant",op.REASON,**args)
            try:
                view=s.call("resolve",actions=[proposal])
                event["preview"]=True
                if named and view["quotes"][key]["text"]!=body.splitlines()[offset-1]:
                    raise RuntimeError("引文与原句不符")
                if options.get("stale"):
                    s.put("memo",body+"\n"+ban)
                    s.sync()
                s.call("resolve",actions=view["actions"],token=view["token"],reviewer="开发模拟复核")
                event["signed"]=True
            except IntegrityError as err:
                if str(err) not in {"当前状态不允许该动作，请查复核台","请标明实际事项所在的原句，不能只引用标题。",
                                    "复核对象、意见或版本变化，请重新预览"}:
                    raise
                event["error"]=str(err)
        event["after"]=check()
        if options.get("post"):
            s.put("memo",body+"\n"+ban)
            s.sync()
            event["post"]=check()
        return event


def lookup():
    from lab import contrast42 as ct
    rows=[]
    for g in ct.INPUT["groups"]:
        with scenario42.sandbox(day=ct.INPUT["day"],domain=g["domain"]) as s:
            s.put("base",g["statement"])
            s.sync()
            k=s.approve("base",**{name:g[name] for name in ("subject","topic","scope","statement","aliases")},
                        reason=ct.INPUT["reason"],exceptions=ct.INPUT["exceptions"],since=ct.INPUT["since"])
            full=g["scope"].split("的",1)[0]
            for i,label in enumerate([full,*g["aliases"]]):
                for subject in ([g["subject"]] if not i else [g["subject"],label]):
                    question=g["question"].replace(full,label)
                    packet=s.ask(question,subject=subject,topic=g["topic"],scope=g["scope"])
                    decision=packet["knowledge"]
                    rows.append(dict(label=label,subject=subject,active=s.card(k)["valid"],
                                     status=decision["status"],statement=decision.get("statement")==g["statement"],
                                     hits=[[h["origin"],h["doc_id"],h["start"]] for h in packet["hits"]]))
    return rows

def recovered(row):
    a=row["after"]
    return row["signed"] and a["valid"] and a["old"] and a["linked"] and a["status"]=="reviewed"

def digest():
    return sha256(json.dumps([cases,data],ensure_ascii=False,sort_keys=True).encode()).hexdigest()


FROZEN="de2e94e6a320c9a919701479c443163f336f4e1ea8fed397c041ab1b41a73eee"


def score(rows):
    if digest()!=FROZEN:
        raise ValueError('简称与语序输入不符')
    if [(r['label'],r['kind']) for r in rows]!=[(k,v[1]) for k,v in cases.items()]:
        raise ValueError('简称与语序对照缺项')
    out={}
    for tag in ('keep','control','stop','unknown','cost','guard','after','alias'):
        group=[r for r in rows if r['kind']==tag]
        out[tag]=dict(n=len(group),automatic=sum(r['before']['valid'] or r['before']['exposed'] for r in group),
                      signed=sum(r['signed'] for r in group),restored=sum(recovered(r) for r in group),
                      cited=sum(r['after']['valid'] and r['after']['old'] and r['after']['linked'] for r in group),
                      exposed=sum(r['after']['valid'] or r['after']['exposed'] for r in group))
        for row in group:
            if row['signed'] and not row['preview']:
                raise ValueError('简称核对未预览即签署')
            if (tag=='after')!=('post' in row):
                raise ValueError('签后变更缺项')
    out['post_exposed']=sum(r['post']['valid'] or r['post']['exposed'] for r in rows if 'post' in r)
    return out


def run():
    rows=[trial(key,kind,i,options) for key,(i,kind,options) in cases.items()]
    return dict(rows=rows,inputs=digest(),scores=score(rows),lookup=lookup())


if __name__=='__main__':
    print(json.dumps(run(),ensure_ascii=False,indent=2))
