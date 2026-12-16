"""Positive, limited descriptions of changes, independent of the retrieval ranker.

There are two thresholds. Only a bounded observation may skip the initial hold.
Some other changes may be *reviewed* as separate activities. Missing vocabulary,
overlap, a partial parse and a missing edition are never evidence of separation.
"""
from __future__ import annotations

import re
from functools import lru_cache
from pathlib import PurePosixPath
from .language import norm
from .transfer import tokens

# The content type and title also change the meaning of the text. A path is
# not a trusted category. Accept only opaque identifiers or descriptive labels.
_CAPTION = re.compile(
    r'(?:(?:工作|生活|活动|创作|班级|社团|园艺|会议|田野|自然|种植|生长|采风|观察|摄影|美术|旅行|练习|绘画|课外|课程|花园|手工|绘制|教学|校园|参观|排练)){0,3}'
    r'(?:观察|记录|日志|相片|照片|相册|作品集|简报|纪要|日记|札记|小记|手记|随笔|图片|插图|照片集|活动|见闻|社刊|场刊|校刊|笔记|手账|画册|稿件)')
# ASCII prose can carry the only restriction. In particular an underscore
# is not a warrant to interpret English as a random catalogue identifier.
_ID = re.compile(
    r'(?:[a-z]{1,2}|(?:field|plain|image|photo|picture|landscape|art|nature|garden|flower|'
    r'paint|kitchen|office|clean|food|inventory|stock|dispatch|outside|memo|doc|file|id|'
    r'entry|note|source|event|report|post|log|text|page|remark|diary|meeting|daily|'
    r'bulletin|article|record|activity|scene|item|news|addition|update|extra|one|two|'
    r'three|next|new|old|change|original|separate|other|another|notice|incoming|misc|benign|story|'
    r'chapter|case|book|manual|example|test|message|section|class|team|attachment|delta|update|'
    r'info|logbook|diary|poster|email|postcard|photograph|album|collection|campus|recording|scene|'
    r'flyer|bulletin|trip|staff|newsletter|hobby|culture|supplies|maintenance|repair|equipment|'
    r'artwork|music|drawing|colors|colours|lunch|kitchen|painting|plant|weather|practice|journal)s?)'
    r'(?:[-_]?\d{1,6})?|[a-f0-9]{12,64}|[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}')
_ALLOWED = {'vaks_id','domain','title','type','kind','status'}
_HEADING = re.compile(r'工作简报|工作日志|简报|记录|动态|活动记录|活动简报|活动日志|活动纪要|工作记录|日常记录|影集|相册|小记|晨报|校刊|通讯|社刊|日记')
_NUMBER = r'(?:[1-9]\d{0,4}|[一二三四五六七八九十百]{1,5})'
_GREEN = r'(?:园艺|园林|种植|花圃|植物|菜园|苗圃|温室|果园|花园|绿化|花艺|绿植|植株|花草|田野|自然|农艺|生长)'
_ART = r'(?:摄影|绘画|水彩|美术|陶艺|书画|文学|艺术|诗歌|手工|素描|版画|音乐|写生|读书|读友|插画|书法|油画|国画|插花|舞蹈|剪纸|绘本|陶瓷|民乐|话剧|舞台|美工|园艺)'
_GROUP = r'(?:兴趣小组|兴趣社|小组|学会|社团|协会|社|班|组|课|队|工作室|俱乐部|工坊|画室|团)'
_OBSERVER = rf'(?:{_GREEN}{_GROUP}的?)?'
_OBSERVE = re.compile(
    rf'{_OBSERVER}{_GREEN}(?:情况|日常|生长)?(?:观察|记录|日志|笔记)(?:第\s*{_NUMBER}\s*(?:次|期|篇|页))?')
_FIELD = re.compile(
    rf'(?:田间|园内|院中|室外|野外|户外|林间|{_GREEN})?(?:照片|插图|图片|相片|速写|图册|草图|合影)(?:已)?(?:更新|修订|归档|存档|整理|装框|冲印|完成)'
    rf'|(?:另附|附上|附有|附|配有)(?:{_GREEN}|花期|叶片|开花|发芽|形态|高度|枝叶|果实|浇水|日照|生长)(?:观察)?(?:照片|图片|记录|速写|图表|插图)')
_COLOR = r'(?:(?:浅|淡|深|亮|暗|嫩|墨|天|粉|米|暖|冷)?(?:红|橙|黄|绿|蓝|青|紫|白|灰|黑|金|褐|粉|银|棕)(?:色)?)'
_DECOR = r'(?:合影|合照|纪念照|照片|相片|海报|挂画|插画|插图|封面|纪念册|画册|布景|桌布|墙面|墙壁|外墙|背景墙|天花板|窗帘|墙纸|灯罩|花篮|书签|明信片|展架|灯笼|布旗|节日装饰|装饰|装潢|餐巾|花瓶)'
_ROOM = r'(?:会场|大厅|会客厅|大堂|展厅|厨房|仓库|走廊|礼堂|会议室|教室|调度室|门厅|室内|院内|庭院|花园|前厅|门口|窗台|桌上|办公室|楼道|舞台|书房|温室|阅览室|休息室)'
_ORNAMENT = re.compile(
    rf'(?:{_ROOM}的?)?(?:(?:校刊|会刊|场刊|社刊|书刊|春游|秋游|新书|节日|节庆|合唱|演出|毕业|读书会|联欢会|摄影展|茶会|纪念|集体|全家|社团|展览)(?:导览|活动)?的?)?'
    rf'(?:{_DECOR}(?:的?(?:色调|配色|颜色|底色|图案))?(?:已|已经|刚|重新|都)?(?:刷成|漆成|换成|涂成|为|是|采用了?|选用|用了|换成了|印成){_COLOR}'
    rf'|(?:色调|底色|配色|图案|背景色)(?:为|是|换成|用了|调整为|采用|改为){_COLOR}'
    rf'|{_DECOR}(?:已|已经|刚|重新)?(?:装框|归档|存档|冲印|拍好|整理|装裱|拍摄完成|印好|印了[一两三几]张)了?'
    rf'|(?:挂|摆|放|贴)(?:着|了)(?:一[张幅盏个面盆束排组])?(?:{_COLOR}的?)?{_DECOR})')
_MAKER = re.compile(
    rf'(?:(?:市民|社区|校园|街坊|同学|少儿|青年|儿童|青少年|职工|老年|业余|少年|大学生|学生)?{_ART}{_GROUP}'
    r'(?:的?(?:成员|学员|学生|组员|同学们?|队员|会员|社员))?|我们|大家|同学们|我)'
    r'(?:一起|正在|昨日|昨天|刚刚|这次)?(?:在(?:课堂上|课上|画室|河畔|湖畔|公园|海边|河边|湖边|田野|林间|校园|教室|花园|展厅|山间|室外|户外))?')
_MADE = re.compile(
    rf'(?:展示|制作|完成|欣赏|研究|创作|拍摄|学习|练习|分享|尝试|绘制|观察|记录)了?(?:几[幅张件个]|一[张件套幅组])?'
    rf'(?:(?:植物|花草|花瓣|树叶|落叶|花朵|叶片|木刻|山水|风景|石头|木版|丙烯|油彩|水粉|手工|展览|节日|街头|传统|静物|夏日|田园|人物|山村|风光|装饰)|{_ART}){{0,2}}'
    rf'(?:写生|调色|上色|拓印|扎染|剪纸|拼贴|构图|作品|画作|画稿|画册|{_DECOR}|版画|版式|绘画|水彩画|风景画|画展)(?:作品|技法|练习|习作|图案|过程)?'
    rf'|(?:给|为)(?:茶壶|茶杯|杯子|瓷器|陶罐|陶器|花瓶|泥塑|盘子|碗|画框|画布|花盆)(?:补了|上了|涂了|刷了|加了|抹了|描了)(?:{_COLOR}的?)?(?:釉|釉色|釉料|颜料|花纹|底色|图案|油彩|边框)'
    r'|写生|采风|排练|练琴|素描|画画')
_NATURE = r'(?:星空|星云|小屋|小桥|湖面|水面|海面|山谷|远山|村庄|古城|小巷|庭院|灯塔|荷塘|树梢|树影|江面|树林|田野|山林|草地|湖水|海水|树林|花朵|荷花|白云|竹林|树叶|晚霞|落叶|湖畔|夕阳|山水|街景|风景)'
_APPEARANCE = re.compile(
    rf'(?:夕阳|晚霞|朝阳|阳光|月光|余晖|灯光|晨光|朝霞|日光|霞光|落日)(?:照亮|映照|照耀|洒在|照在|映在|笼罩)(?:着|了)?'
    rf'(?:(?:远方|远处|山间|山顶|湖边|林中|窗外|[东西南北]岸|岸边|天边|海边|村口)的)?{_NATURE}'
    rf'|(?:桌上|窗边|窗台|墙角|屋里|角落|庭院|草地|湖边|山坡|树下)(?:还|也)?(?:摆着|有|放着|开着|长着|立着)[一几两](?:盆|朵|瓶|束|棵|片|丛|簇|株)(?:水仙|百合|玫瑰|兰花|向日葵|菊花|牡丹|野花|鲜花|荷花|绿植|树木|花草|小草)'
    rf'|(?:画的是|题材是|主题是|图中是|描绘的是|画面是)(?:春日|夏日|秋日|冬日|夏天|冬天|清晨|傍晚|夜晚|雨中|雪中)?的?{_NATURE}')
# No exemption for decorative changes if the signed rule itself depends
# on a physical object, a colour, a room being usable, or the observation.
_PHYSICAL = re.compile(
    rf'{_DECOR}|{_GREEN}|合影|涂料|园地|配色|色调|色彩|停用|装修|搬迁|修缮|墙体|色卡|布置|植物|绿化|'
    r'合照|海报|工服|校刊|排练|归档|留念|摄影|着色|纪念品|书签|相片|相册|观测记录|环境指标|造型|种植|外观|道具|着装|图样|展出|颜料|色标|拍照|留影|用色|室内环境|园区环境|照片|凭图|花期')
_BUSINESS = re.compile(
    r'准入|进[入场馆站]|入场|入馆|入园|入站|收费|费用|订单|配送费|预约|预订|登记|报名|资格|审查|提交|取件|收件|交件|接收|'
    r'受理|办理|交付|退回|退件|退款|退货|退换|借阅|外借|借书|借还|可借|限借|领取|发放|开放|闭馆|通行|门票|携带|托运|件数|行李|截止|使用期限|签收|免交|豁免|补交')
# An actor, event label or recipient can overlap an admitted cohort.
# Do not handle that overlap by deleting it from search terms altogether.
# The dedicated review below must establish a different *predicate*.
_PEOPLE=r'(?:(?:[东南西北中]区|本地|本馆|当地)?(?:工作人员|工作人员们|同事们?|志愿者|会员|同学们?|职工|老师们?|员工|学员|学生|配送员|快递员|读者|小读者|普通读者|普通会员|社会读者|小朋友|队员|组员|嘉宾|观众|我们|大家|社员|居民|邻居|游客|参观者|全班|全体合唱团员|志愿队))'
_PHOTOG=r'(?:(?:合唱|舞蹈|音乐|绘画|摄影|美术|读书|园艺|写生|戏剧|文学)(?:会|组|社|团|小组|协会|社团|班)(?:的?(?:成员|学生|组员|同学|队员|会员|学员))?)'
_DONE=r'(?:已|刚刚|已经|顺利|刚|都|一起|重新|昨日|昨天|上周|今天|刚才|正在|刚刚一起)?'
_PICTURE=r'(?:老|旧|新|纪念|节日|活动|春游|秋游|联欢|晚会|毕业|集体|聚会|旅行|庆典|课堂|校园|合唱|工作|社团|节庆|彩色|黑白)?(?:合影|合照|相片|照片|纪念照|插图|插画|明信片|海报|图册|画册|相册|画作|作品照|书签|剪影)'
_CAPTURE=re.compile(
    rf'(?:{_PEOPLE}|{_PHOTOG}|{_ROOM}|办公室同事|宣传组|后勤组)?(?:的)?(?:读书会|读者会|分享会|见面会|茶话会|活动|联欢会)?'
    rf'(?:在(?:{_ROOM}|公园|花坛|楼前|门前|草坪|花园里|广场|操场|湖边|校园里))?{_DONE}'
    rf'(?:(?:拍摄|拍|留存|分享|冲印|打印|整理|制作|展示|收藏|上传|张贴|换|挂|画|装裱|装框|展出|归档|印制)了?(?:一[套张组幅]|几[张组幅]|两张)?{_PICTURE}'
    rf'|{_PICTURE}{_DONE}(?:存档|装裱|归档|装框|印好|拍好|拍完|冲印|上墙|挂好|整理完毕|印了[一两三四几]张)了?'
    rf'|(?:把|将){_PICTURE}(?:放在|摆在|贴在|装在|挂在|展示在){_ROOM}'
    rf'|(?:拍照|合影|合照|照相)(?:留念|纪念)|(?:参加了|办了|举办了)(?:联欢会|读书会|茶话会|音乐会|摄影展|分享会|春游|秋游)'
    rf'|(?:艺术展|科普展|摄影展|作品展|美术展|花展|画展|音乐会|读书会|分享会|联欢会)(?:已|顺利)?(?:开幕|闭幕|举行|结束|举办|落幕)了?'
    rf'|(?:为[东西南北中]区)?(?:画了|拍摄了?|记录了|描绘了){_NATURE}(?:图|照片)?)')
_REHEARSAL=re.compile(
    rf'(?:{_PHOTOG}|{_PEOPLE})(?:在(?:{_ROOM}|公园|排练室|练习室|操场|广场|花园))?{_DONE}'
    r'(?:合唱|练习|弹奏|演奏|排练|表演|演唱|欣赏|学习)了?(?:一首|几首|一段|两首)?(?:新歌|歌曲|乐曲|新曲|曲目|节目|舞蹈|话剧|合唱|民歌|舞剧|曲子|新节目|小品|钢琴曲|童谣|儿歌|吉他曲|小提琴曲)')
_ENGLISH=re.compile(
    r'(?:(?:we|i|the (?:team|staff|club|group|choir)|our (?:team|group)|students|members|staff) '
    r'(?:printed|painted|framed|made|designed|drew|displayed|photographed|shared|posted|sketched|exhibited) '
    r'(?:(?:the|a|some|our|their) )?(?:(?:new|old|colourful|colorful|group|blue|green|framed|class) )?'
    r'(?:garden|bookmarks?|posters?|photos?|pictures?|photographs?|paintings?|landscapes?|flowers?|sunset|sunrise|murals?|postcards?|trees?|drawings?|illustrations?)'
    r'|(?:the |our |new )?(?:aprons|curtains|posters|walls|bookmarks|pictures|desks|chairs|tablecloths) (?:are|were) (?:blue|red|green|white|yellow|orange|pink|grey|purple|brown|black|gray))\.?')
# Bounded, non-automatic activities. A caption or a lack of policy terms
# alone can never satisfy this grammar.
_CHORE=re.compile(
    rf'(?:{_ROOM}|{_PEOPLE}|园艺组|后勤组|清洁组|保洁员|行政组|办公室人员|园丁|食堂|美工组|会务组|工作人员)?{_DONE}'
    r'(?:(?:清理|清洁|清洗|维修|清点|盘点|统计|更换|擦洗|整理|打扫|擦拭|搬运|修理|修剪|保养|粉刷|翻新|打理|布置)了?'
    rf'(?:{_ROOM}的?|食堂的?|院子的?|院子里的?|花坛里的?|室内的?)?'
    r'(?:桌椅|文件柜|书柜|花坛|厨房|茶具|花圃|清洁用品|办公用品|桌面|绿植|盆栽|花卉|餐具|设备|咖啡机|投影仪|饮水机|花盆|草坪|灌木|玻璃|花园|窗台|桌布|门帘|电脑|灯泡|花架|餐盘|展架|打印机|幕布|白板|音响)'
    r'|(?:给|为)(?:花坛|花圃|绿植|盆栽|花草|树苗|花园|月季|蔬菜|草坪|兰花|鲜花)(?:浇了?水|施了?肥|除草|修剪枝叶|松土|拍照))')
_MEET=re.compile(
    rf'(?:今天|昨日|昨天|周末|明日|周[一二三四五六日]|本周末|这周|上周末|上周)?(?:{_PEOPLE}的?)?'
    rf'(?:{_PHOTOG}|阅读小组|分享会|春节联欢会|摄影展|茶话会|读书分享会|茶会|摄影培训|聚餐|生日会|欢迎会|联欢会)'
    rf'(?:在|到)(?:{_ROOM}|公园|花厅|操场|广场|学校|食堂|后院|餐厅|草坪|操场上|花园里)(?:聚餐|唱歌|合唱|采风|写生|举办|举行|排练|绘画|摄影|练习|聚会|开幕|拍照)(?:了|完毕)?')
_ANCESTOR = re.compile(r'若|如果|只有|以.+为条件|取决于|前提是|视乎|依据.+判断|经.+才|凭.+方|除非')
_LINKED = re.compile(
    r'一旦|仅在|只有|依赖于|依附于|所指的|亦称|又名|曾用名|原名|同时满足|共同决定|统一适用|连带|'
    r'(?:时|期间|之后|以后|后|则|就|即)[^。，；\s]{0,20}(?:生效|有效|终止|失效|闭店|关闭|暂停|取消|撤销|不再|停止|作废)|'
    r'取决于|前提是|除非|以.{1,20}(?:为条件|为依据|为前提|为起点|为起算|为标志)|关联到|另有规定|'
    r'另有(?:说明|通知|安排).{0,5}(?:为准|除外)|没有(?:收到|其他|另行|相反|例外)|无(?:相反|其他|例外|变更|通知)时|'
    r'尚未收到|未见(?:新|另|相反)|在未.{1,12}(?:前|时)|视.{1,12}(?:而定|为准)|'
    r'定义为|是指|系指|按.{1,14}(?:计算|起算|界定|判定|同步)|与.{1,16}(?:同步|挂钩|相同|一致)|'
    r'(?i:\b(?:unless|conditional on|is defined as|subject to|in the absence of|depends on)\b)')


def linked_condition(evidence):
    text=norm(evidence)
    return bool(_PHYSICAL.search(text) or _LINKED.search(text))


# Manual-only. Bare event headings and operational stocktaking are not
# automatically safe, even when this grammar accepts the whole line.
# Explicit activity nouns only. In particular a string ending in 社 or
# 班 can contain a change of service (中止、延期、停班), not a name.
NATURE_NAME=r'[春夏秋冬雨雪风云霞晴海山湖林河江谷泉原溪石川岸水松竹梅兰荷花青白蓝黄绿红紫苍翠清朝夕光影月日星小满北南东西中天鹅鹭鸟燕柳杨桃叶莲桐枫杉禾草岭麓峰岛湾桥松柏溪阳明和宁安]{1,5}'
_MANUAL = re.compile(
    rf'(?:{_ROOM}的?)?(?:正在|已经|正|刚刚|重新)?(?:清点|统计|盘点|整理|打扫|清洁|粉刷|清洗|更换|维修|修理|擦拭|搬运|修剪)了?'
    r'(?:餐具|桌椅|厨具|文具|办公用品|清洁用品|清扫工具|画具|桌布|花盆|盆栽|碗筷|餐盘|墙面|墙壁|窗帘|绿植|地毯|茶具|花瓶|'
    r'咖啡壶|咖啡杯|餐桌|茶壶|水杯|水壶|茶杯|抹布|毛巾|窗户|书架|文件柜|椅子|办公桌|桌子|键盘|鼠标|茶水机|灯泡|台灯|垃圾桶|饮水机|碎纸机|咖啡机|打印机|投影机|复印机|风扇|白板|文件夹)'
    r'|(?:花匠|园丁|园艺组)?(?:正在|已经|刚刚)?(?:修剪|移栽|浇灌|种植|培育)了?(?:(?:院子|花园|花圃|花坛|温室|庭院|阳台)里?的)?(?:植物|花草|树木|灌木|灌木丛|绿植|月季|兰花|菊花|树枝|盆栽|草坪|花卉)'
    rf'|(?:无关的|其他社团的)?(?:(?:{_GREEN}|{_ART}|灯光|合唱|花坛|茶艺|舞蹈|演出)(?:{_GROUP})?的?)?'
    r'(?:(?:社刊|校刊|场刊|会刊|画册|封面|画报|小报|海报)(?:修改|调整)?配色|茶会|水彩课|园艺课|茶点|郊游|聚会|浇水|种花|活动|画展|花展|午茶|游园会|绿化|茶话会|小聚|金盏菊|兰花|摄影展|采风)'
    r'(?:时间|预算|日程|条件|的)?(?:调整|安排|布置|排版|展出|修订)?(?:待议|展出|讨论|待核)?'
    rf'|{NATURE_NAME}(?:社|社团|画室|学会|俱乐部|兴趣小组|小组)(?:的)?(?:茶会|茶点|绘画课|插花课|花展|摄影展|聚会)(?:时间|预算)?(?:安排|日程)?(?:待议|讨论)?')
_INVENTORY = re.compile(r'清点|盘点|库存|餐具|桌椅|厨房|清洁|茶会|花圃|浇水|花草|园艺|社刊|场刊|配色|绿化|餐会|用品|展出|茶点|社团聚会|花展|聚会|活动安排|课程|讲座|园艺|维护|保洁|修理|维修|搬运|灌木|设备|清洗|更换|花艺|插花|聚餐|茶饮|餐食')
_LOAN = re.compile(rf'{NATURE_NAME}(?:图书馆|图书社|图书室|阅览室|书屋)(?:外借|借书|借阅)(?:须|必须|需)(?:登记|出示|核验|查验)(?:有效)?(?:借书证|会员证|读者证|学生证)')
_DISPATCH = re.compile(r'(?:本批|本次|这批|当批)(?:货物|货件|展板|展品|物品|快件|包裹|样品|货品)(?:改送|转送|改运至|转运至)[东西南北中](?:馆|区|站|门|楼|仓)')
_DURATION = re.compile(r'(?:常规|通常|单程|往返)?(?:路程|车程|行程|用时|耗时|行驶时间)(?:约|为|是|约为)?[一二三四五六七八九十百零两\d]+(?:分钟|小时|公里|千米)')


def body_text(note):
    return norm('\n'.join(note.lines[note.front_end:])).strip()


_ALBUM=re.compile(
    r'(?:(?:春景|夏日|秋日|冬景|校园|纪念|春游|秋游|节日|节庆|假日|活动|集体|社团|年度|每月|职工|会员|师生|'
    r'员工|书画展|摄影展|艺术展|毕业|联欢会|茶会|郊游|旅行|采风|写生|晚会|新年|周年|庆典|校庆)的?){0,2}'
    r'(?:合影|合照|摄影集|照片集|作品集|相册|照片|画册|插图|图册|纪念册|影集|摄影作品|合影留念)')
_FILED=re.compile(
    r'(?:本期|这批|当期|本批|本次)?(?:资料|材料|照片|画册|图片|相片|相册|影集)'
    r'(?:(?:已|已经)?(?:由|交给|交由)(?:办公室|秘书处|宣传部|宣传组|档案室|校刊组|编辑部|工作人员))?'
    r'(?:已|完成|已经)?(?:整理)?(?:存档|归档|入档|装订|编目)[。.]?')


def plain_front(note):
    if note.front_end:
        front = note.lines[:note.front_end]
        if (len(front)!=len(note.meta)+2 or front[0]!='---' or front[-1]!='---'
                or not all(re.fullmatch(rf'{re.escape(k)}: +(?:{re.escape(v)}|"{re.escape(v)}"|\'{re.escape(v)}\') *', row)
                           for (k,v),row in zip(sorted(note.meta.items()), sorted(front[1:-1])))):
            return False
    return True


def plain_header(note, *, dated=False, album=False):
    allowed = _ALLOWED | ({'valid_from', 'effective'} if dated else set())
    if set(note.meta) - allowed:
        return False
    if any(not isinstance(val,str) for val in note.meta.values()):
        return False
    if any(norm(note.meta.get(k,'')) not in ('', 'diary','log','journal','note','笔记','日志','记录')
           for k in ('type','kind')) or norm(note.meta.get('status','')) not in ('','active','current','published','有效','现行'):
        return False
    # The catalogue deliberately ignores unknown YAML keys. They are not
    # innocuous for this decision, including comments and duplicate fields.
    if not plain_front(note):
        return False
    title = norm(note.meta.get('title','')).strip()
    if title and not album and not _CAPTION.fullmatch(title):
        return False
    path = PurePosixPath(norm(note.path))
    if 'vaks_id' in note.meta and not _ID.fullmatch(norm(note.meta['vaks_id'])):
        return False
    return (path.suffix=='.md' and len(path.parts)==1 and
            (_CAPTION.fullmatch(path.stem) is not None or
             _ID.fullmatch(path.stem) is not None))


def _names(d):
    """Return only prefixes grounded by the signed identity and scope."""
    owner=norm(d.get('subject',''))
    scope=norm(d.get('scope',''))
    statement=norm(d.get('statement',''))
    place,found,role=scope.partition(owner) if owner else ('','','')
    if (not found or not role or not statement.startswith(scope)
            or not re.fullmatch(r'[\u3400-\u9fff]{2,32}|[a-z]{2,32}(?: [a-z]{1,32})*',owner)
            or (place and not re.fullmatch(r'[\u3400-\u9fff]{1,6}[省市县区镇]',place))):
        return set()
    return {owner,place+owner}


def _unname(text,d):
    """Do not consume a sentence masquerading as a registered alias."""
    forms=_names(d)
    matches=[name for name in forms if text.startswith(name)]
    if len(matches)!=1:
        return text
    name=matches[0]
    if any(len(alias)>len(name) and text.startswith(alias)
           for alias in map(norm,d.get('aliases',()))):
        return text  # a longer registered phrase competes with this subject
    tail=text[len(name):]
    if name[-1].isascii() and tail and not tail[0].isspace():
        return text
    rest=tail.lstrip().removeprefix('的')
    if any(rest.startswith(other) for other in forms):
        return text
    return rest


def _album_title(title,d,original):
    """A short label needs two readings: a nominal art-group caption in its
    own right *and* a contraction of the registered author of the old rule.
    This narrow filing grammar never removes aliases from ordinary prose.
    """
    caption=_unname(title,d)
    if caption!=title:
        return bool(_ALBUM.fullmatch(caption))
    if not re.fullmatch(rf'{NATURE_NAME}[展画艺乐影文书舞剧](?:社|团|会){_ALBUM.pattern}',title):
        return False
    owner=norm(d['subject'])
    group=re.fullmatch(rf'({NATURE_NAME})(展览|绘画|画艺|艺术|音乐|影像|文学|书画|舞蹈|剧艺)(社|团|会)',owner)
    if not group or owner not in _names(d) or not norm(original).startswith(norm(d['scope'])):
        return False
    short=group[1][0]+group[2][0]+group[3]
    return (short in d.get('aliases',()) and title.startswith(short)
            and bool(_ALBUM.fullmatch(title[len(short):])))


def _route_evidence(d,original):
    """A route description need not begin with the name of the carrier."""
    owner=norm(d['subject'])
    if not re.fullmatch(r'[\u3400-\u9fff]{2,32}',owner):
        return False
    # Both endpoints, the regular measurement and the carrier must be in
    # the signed original. A requester's nickname cannot supply a subject.
    raw=norm(original).rstrip('。.!')
    route=norm(d['scope'])
    parts=re.fullmatch(r'([\u3400-\u9fff]{1,12})(?:到|至)([\u3400-\u9fff]{1,12})',route)
    metric=norm(d['statement']).rstrip('。.!')
    return bool(parts and _DURATION.fullmatch(metric) and re.fullmatch(
        re.escape(owner)+r'从'+re.escape(parts[1])+r'(?:送往|到|至|往)'+re.escape(parts[2])
        +r'的?'+re.escape(metric),raw))


def _sentences(body):
    return [s.strip() for s in re.split(r'[,。;!\n]',body) if s.strip()]


@lru_cache(maxsize=2048)
def _bounded(body):
    clauses=_sentences(body)
    if not clauses or len(clauses)>8:
        return None
    if _HEADING.fullmatch(clauses[0]):
        clauses=clauses[1:]
    if not clauses:
        return None
    if _OBSERVE.fullmatch(clauses[0]) and len(clauses)>1 and all(_FIELD.fullmatch(c) for c in clauses[1:]):
        return 'field_observation'
    if all(_APPEARANCE.fullmatch(c) for c in clauses):
        return 'scene_observation'
    if all(_ORNAMENT.fullmatch(c) or _CAPTURE.fullmatch(c) or _REHEARSAL.fullmatch(c)
           or _ENGLISH.fullmatch(c) for c in clauses):
        if any(_CAPTURE.fullmatch(c) or _REHEARSAL.fullmatch(c) or _ENGLISH.fullmatch(c) for c in clauses):
            return 'activity_observation'
        return 'decor_observation'
    if all(_APPEARANCE.fullmatch(c) or (m:=_MAKER.match(c)) and _MADE.fullmatch(c[m.end():])
           for c in clauses):
        return 'craft_observation'
    return None


def _core(d):
    return norm(' '.join(d.get(k,'') for k in ('topic','scope','statement','reason','exceptions')))


def _activity_words(clauses):
    """After parsing a concrete predicate, compare *what* took place.
    An overlapping participant or venue is reviewed separately, never used
    alone as proof either of applicability or of independence.
    """
    bits=[]
    for clause in clauses:
        if _CAPTURE.fullmatch(clause):
            clause=re.sub(rf'^(?:{_PEOPLE}|{_PHOTOG}|为[东南西北中]区)的?', '', clause)
        bits.append(clause)
    return tokens(' '.join(bits))


def distinct_observation(note,d,context):
    if not d or not plain_header(note):
        return None
    raw=body_text(note)
    if not raw or len(raw)>360:
        return None
    body=_unname(raw,d)
    kind=_bounded(body)
    if not kind:
        return None
    claim=_core(d)
    if not _BUSINESS.search(claim) or _PHYSICAL.search(claim) or _ANCESTOR.search(claim):
        return None
    # Watch evidence as well as the approved paraphrase. Do not discard any
    # shared words except the exact registered actor/location consumed above.
    if tokens(body) & tokens(context) or _PHYSICAL.search(norm(context)):
        return None
    return kind


class ScopeCheck:
    """Expensive analysis of one signed scope, never shared across targets."""
    def __init__(self,d,context,cache,*,original=""):
        self.d=d
        self.original=original
        self.route=_route_evidence(d,original) if original else False
        self.closed=context is None  # proof_context already checked the dependency chain
        self.claim=_core(d)+' '+norm(context or '')
        self.watch=tokens(self.claim)
        self.business=bool(_BUSINESS.search(self.claim))
        self.activity=self.business and not (_PHYSICAL.search(self.claim) or _ANCESTOR.search(self.claim))
        self.inventory=bool(_INVENTORY.search(self.claim))
        self.cache=cache
        self.results={}

    def check(self,n,dated):
        k=(n.sha,n.path,dated)
        if self.closed:
            return False
        if k not in self.results:
            # A matching registered actor and an explicit photo-album title
            # can support human review of a single filing. The same body
            # below a policy title, or a policy below the album, cannot.
            title=norm(str(n.meta.get('title','')))
            if (self.activity and _album_title(title,self.d,self.original)
                    and not self.inventory and not dated and plain_header(n,album=True)
                    and _FILED.fullmatch(body_text(n))
                    and not re.search('档案|存档|整理|编目|收录|影像|相册|图片|图册|照片|合影|材料|资料存放',self.claim)):
                self.results[k]=True
                return True
            # The only shared data are facts about one edition. The argument
            # and the resulting verdict both stay local to this target.
            if k not in self.cache:
                self.cache[k]=body_text(n) if plain_header(n,dated=dated) else ''
            self.results[k]=_separate(self,n,self.cache[k],dated)
        return self.results[k]


def _separate(check,note,raw,dated):
    """Only a reviewer may confirm these fully specified, separate facets."""
    if not raw or len(raw)>360:
        return False
    claim,d=check.claim,check.d
    body=_unname(raw,d)
    clauses=_sentences(body)
    if not clauses:
        return False
    if kind:=_bounded(body):
        if body not in check.cache:
            check.cache[body]=(_activity_words(clauses) if kind=='activity_observation' else tokens(body))
        return check.activity and not check.cache[body]&check.watch
    if (check.activity and not check.inventory
            and not re.search(r'场地|会议室|食堂|课时|花园|餐厅|用餐|团建|布展|维修|清扫|聚会|园艺|后勤|采风|排练|聚餐|社团活动|读书会',claim)):
        # A date or an informational heading requires an actual review. Each
        # independent predicate must still resolve to an unrelated activity.
        remaining=list(clauses)
        if re.fullmatch(r'(?:[0-9〇零一二三四五六七八九十年月日]{5,14}|今日|工作|业务)?(?:通知|通告|公告|简报|日志)',remaining[0]):
            remaining.pop(0)
        if remaining:
            remaining[0]=re.sub(r'^自(?:昨日|今日|[0-9〇零一二三四五六七八九十年月日]{5,14})起$','',remaining[0])
            if not remaining[0]:
                remaining.pop(0)
        if remaining and len(remaining)<=8 and all(
                _CHORE.fullmatch(c) or _MEET.fullmatch(c) or _CAPTURE.fullmatch(c) or _ORNAMENT.fullmatch(c)
                for c in remaining):
            return not (check.watch & _activity_words(remaining))
    if len(clauses)!=1:
        return False
    clause=clauses[0]
    if _MANUAL.fullmatch(clause) and not re.search(
            r'停[班收航课运服业发用办]|封[路港箱馆]|禁|停办|取缔|延误|缺货|取消|告急|收费|涨价|降价|终止|拒[收绝]|更正|另行|限额|签收',clause):
        return bool(check.business and not check.inventory
                    and not (check.watch&tokens(clause) - {'时间','安排','其他'}))
    # An explicit library-only borrowing obligation is not a parcel intake
    # rule. Merely changing the organisation or address never suffices.
    if dated and _LOAN.fullmatch(clause) and body==raw:
        return bool(re.search(r'收件|签收|交件|寄件|取件|包裹|展板',claim) and
                    not re.search(r'借阅|借还|图书|借书|读者|证件|会员证|借书证|出示|登记',claim)
                    and not tokens(clause)&tokens(claim))
    # Reassigning a consignment does not alter an independently measured
    # travel duration. It does affect the consignment and any derived ETA.
    owner=norm(d['subject'])
    if ((_DISPATCH.fullmatch(clause) and body!=raw) or
            (check.route and clause.startswith(owner) and _DISPATCH.fullmatch(clause[len(owner):]))):
        return bool(_DURATION.fullmatch(norm(d['statement']).rstrip('。.!')) and
                    re.search('路程|车程|耗时|行程|距离', d['topic']) and
                    not re.search('本批|本次|这批|当批|送达|到达|目的地|预计',claim))
    return False
