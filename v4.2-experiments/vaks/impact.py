"""Conservative impact screening, separate from similarity and retrieval ranking.

The fast exit requires a positive description of another activity, absence
of policy signals and disjointness from the entire registered proof context.
It is not a general semantic classifier. Unknown changes need review.
"""
from __future__ import annotations
from functools import lru_cache
from pathlib import Path
import re
import zlib
from .common import digest,IntegrityError
from .language import norm
from .transfer import tokens
from .schedule42 import _TIME as _EXACT_TIME, _ACTION as _END_ACTION
from .neutrality import NATURE_NAME, distinct_observation, plain_header, linked_condition

_DIRECTIVE = re.compile(
    r'修|改|取消|通知|规则|规定|决定|资格|许可|禁止|除|例外|仅|限|须|需|应当|要求|条件|适用|照常|恢复|更换|'
    r'凭|收回|收紧|放宽|暂停|作废|生效|延[期长]|截止|不|免|未|撤|失效|终止|无效|旧版|期限|只[准有能]|'
    r'者|安排|负责|统一|指引|办理|条款|政策|实施|执行|审查|核准|批准|告知|通行|准则|名单|证明|资格|凡|准许|方[可能]|请|告示|公告|通告|声明|布告|规定|就能|才能|一概|改用|依照|持有|务必|申报|凭证|放行|执行|'
    r'所有|全体|任何|一律|一概|另行|一切|全员|允许|取代|调整|新增|准入|开放|关闭|出入|转发|转载|'
    r'[:：|=<>%~#\[\]{}]|\d|'
    r'\b(?:all|only|until|effective|replace\w*|shall|not|must|change\w*|except\w*|forbid\w*|update\w*|no|none)\b')
# A descriptive activity report, not an arbitrary document that lacked keywords.
_ACTOR = re.compile(r'^[\u3400-\u9fffA-Za-z]{2,20}?(?:兴趣小组|小组|学会|工作室|社团|协会|俱乐部|研究会|同好会|乐团|艺术团|剧团|画室|工坊|画坊|社|队|班|组|club|team)')
_REPORT = re.compile(r'创作|练习|观察|欣赏|分享了|讨论了|记录了|参观了|展出了|举办了|学习了|拍摄|采集了|收集了|制作|完成了|读了|练了|举办过|研究了|练习了|练球|排练|绘制|绘画|画了|种植|写了')
_META = {'vaks_id','domain','domains','title','type','kind','status'}
_RELATIVE = re.compile(
    r'(?:本|这|当|下|上|次|前|后|同|今|明|去|隔|来|另|翌|过|往|近|最近|接下来|随后的?|未来|上一|下一)'
    r'(?:一|几|个|两个|[一二三四五六七八九十\d]+|一個|個|个自然|一自然|旬|个[多半]){0,3}(?:月份?|年|周|星期|季度|季|学期|年度|期|届|天|日|礼拜)'
    r'|(?:月|年|周)(?:初|底|末|后|前)|下旬|上旬|中旬|之后|过完|往后|稍后|将来|届时|到时|今[早晚]|明[早晚]|现在|如今|近期|目前|当下'
    r'|\b(?:today|tomorrow|yesterday|now|current\w*|next|last|this|following|january|february|march|april|may|june|july|august|september|october|november|december)\b')
def question_risk(d,question):
    from .questions import uncovered,numeral
    q=numeral(question)
    src=numeral(d['statement']+' '+d['scope'])
    # An interval tied to an already-reviewed event need not be recomputed
    # relative to today. Keep an explicit event anchor and the exact duration.
    def duration(match):
        before=q[max(0,match.start()-4):match.start()]
        if (len(before)>=2 and before[-2:] in src and match[1] in src
                and not re.search('现在|今天|当前|从今|此刻',before)):
            return ' '
        return match[0]
    q=re.sub(r'(?:之?后|起算?|之?前)([0-9]+(?:个)?(?:工作日|天|日|周|个月|月|小时))',duration,q)
    if _RELATIVE.search(q):
        return 'relative_period'
    return uncovered(d,question)


# An additional positive route for captions, first-person stories and
# multi-sentence craft notes. Every clause needs affirmative narrative
# evidence. Do not whitelist an entire document by its opening or folder.
_CREATIVE=re.compile(
    r'美术|手工|油画|插画|版画|国画|剪纸|诗歌|诗集|小说|散文|摄影|摄像|照片|相册|镜头|剪辑|'
    r'书法|练字|素描|速写|写生|画布|画面|画笔|画册|绘本|水彩|水墨|颜料|配色|调色|色调|构图|墨迹|线条|'
    r'插花|拼贴|泥塑|陶艺|陶瓷|黏土|木雕|针织|刺绣|折纸|手绘|胶片|粉彩|蜡笔|光影|底片|风景照|'
    r'乐曲|音乐|歌曲|编曲|旋律|吉他|钢琴|合唱|和声|舞步|乐谱|练琴|舞蹈|绘画|图案|彩铅|画稿|纸雕|涂鸦|雕塑|版式|花纹')
_CREATION=re.compile(
    r'拍了|拍下|拍摄|拍到|拍完|画了|画出|画上|画完|勾勒|涂了|调出|调了|拼了|弹了|弹奏|排练|编排|创作|'
    r'写完|写了|临摹|缝了|剪了|织了|折了|做了|捏了|制作|练了|完成了|练习|描绘|上色|晕染|绘制|绘了|'
    r'创作了|做完|打磨|混合|调配|拼成|分享了|刻了|欣赏|录了|记录了|印了|描了|拍成|染成|画成|表现|尝试了|捕捉|写生|素描')
_RISKY=re.compile(
    r'告示|通告|补充|重申|入[馆场园内校门]|进[场馆门校]|登记|报名|访客|证件|卡片|证书|携带|提交|名单|'
    r'执行|生效|时间表|资格|票|材料|要求|持[有证]|带[上着]|学生|居民|会员|成员|来宾|志愿|义工|'
    r'改为|另行|更正|优先|前往|须知|一视同仁|授权|此后|从今|全程|人员|办理|按规定|作为|许可|有效|政策|'
    r'包括|包含|自即日起|作准|交易|支付|金额|费用|付款|收费|退款|延期|预约|通行|凭据|发证|考核|入选|免|'
    r'规则|必须|办法|手续|取消|暂缓|开放|适用|只可|例外|暂停|严禁|禁止|遵守|需|应该|方能|一经|统一|准入|同意')
_VISUAL=re.compile(r'(?:画面|画里|画中|画上|画布|线条|笔触|边缘|背景|影子|远景|近景|风景|轮廓|构图|色彩|颜色|色调|光影|色块|底色|留白|光线|纹理|细节|画稿|照片|湖面|天空|云层|水面|倒影|墨色)'
                   r'(?:都|也|看上去|显得|变得|有点|是|更加|更|十分|很|比较|看起来|呈现出|呈现|渐渐|慢慢|特别|一片){0,3}'
                   r'(?:亮|暗|柔|明亮|暗淡|清晰|模糊|柔和|暖色|冷色|蓝色|绿色|红色|淡|浓|明暗交错|更深|深|浅|生动|自然|漂亮|丰富|鲜明)(?:了|些|一点)?')

# Common obligations, changes of access or new prerequisites take precedence
# over every description route, including actor logs and single sentences.
# Generic identifiers in the title matter as well. No dependence on old links.
_CONSTRAINT=re.compile(
    r'(?<!显)(?<!变)得(?!意|到)|(?<!纪)(?<!摘)要|应[当由在向依按到持出提携带交于先自随佩在前后]|才[能可准行算有]|一概|只[得许限收接供能要为可]|'
    r'先[行交付办出到领挂拿验取凭做持穿佩带签用送看报向到]|都[得应要凭带交持出戴拿签]|均[需须要得凭持应带可]|务[必须]|'
    r'人[人均手各]|每[位名人个]|无论|例外|仅凭|缺[一少]|凭|[入进]会场|到[场会]|离场|参加[者人]|[与参]会|嘉宾|贵宾|'
    r'原件|复印件|护照|身份证|证照|执照|行程|有效期|签证|检票|刷卡|通关|海关|进站|出站|上[船车机]|下[船车机]|乘[船车机]|'
    r'入境|出境|登[船车机]|过关|凭据|执勤|免费|限时|开放日|迟到|签到|出席|入学|入职|准时|时限|选拔|筛选|'
    r'同行|新政|调整|证明|门牌|挂牌|着装|制服|正装|轮候|等候|放行|起效|额满|满额|卡号|核实|实名|'
    r'线上|线下|预订|预约|预留|陪同|口令|通道|收费|进出|出入|限制|作为|流程|报名|资格|凭条|规则|'
    r'名额|优待|待遇|准证|席位|代表|特邀|义务|补贴|嘉宾|入[驻席]|全[部员]|凭单|证章|人群|年满|成年|小孩|'
    r'小童|儿童|成人|长者|青年|陪伴|随同|未满|本地|外地|居民|市民|凭票|名单|腕带|胸牌|名牌|门卡|'
    r'领[取用]|收取|领[表单]|配额|凭卡|协议|最低|最高|早于|迟于|逾期|限[制期量定]|告知|改组|参赛|门槛|年龄|禁用|'
    r'休馆|到期|延期|闭馆|时段|优先|逢|例外|[男女]生|折扣|到场|要求|正[式常]|仅供|通告|通行|出示|核验|'
    r'查验|穿戴|佩[戴带]|配[带戴]|随身|签[到署名]|缴[费纳]|戴上|带齐|[限禁]制|[门出]禁|准[许予备]|'
    r'先决|若|如[果需有遇为]|否则|随[附带]|加[收交带]|'
    r'方[得能可]|取消|可[以凭在从于由自带进领享]|证[件明书]|'
    r'(?<![a-z])(?:require\w*|should|must|need\w*|mandatory|may|access|admission|all|wear|bring)\b')


# A finite grammar for automatic retention. Matching a leading activity
# verb, a colour or a piece of the object is insufficient. Ambiguous text
# must be resubmitted through recheck, even if no policy word matched.
_TIME=re.compile(r'(?:昨[天晚]|今[天晚早]|清晨|早上|上午|中午|下午|傍晚|晚上|周末|夜里|最近|上周|这周|本周|今天早上|今晨|昨日)')
_CAPTION=re.compile(r'(?:活动|创作|采风|写生|摄影|绘画|绘制|手工|练习|旅行|参观|排练|观察)?(?:纪要|游记|随笔|日记|札记|手记|小记|日志|见闻|记录|相册|作品集)')
# Only phrases describing the work or its setting. The scanner below has
# no wildcard suffix, and no generic verb or arbitrary object fallback.
_SCENE=re.compile(
    r'天空|云层|白云|云朵|晚霞|朝霞|夕阳|落日|余晖|黄昏|日落|日出|晚风|晨光|清晨|午后|春天|夏天|秋天|冬天|春日|夏日|秋日|冬日|春色|秋色|雪景|夜景|街景|远山|山景|江景|湖景|美景|'
    r'景色|景物|山水|田野|森林|树林|小树林|湖畔|河畔|海边|河边|湖边|江边|溪边|公园|花园|校园|户外|室外|郊外|街道|街角|巷子|小巷|街头|山间|路边|河岸|河面|湖面|水面|'
    r'荷花|花朵|花卉|花草|花瓣|野花|鲜花|樱花|梅花|向日葵|花瓶|花束|树影|树木|树叶|树枝|落叶|绿叶|叶子|红叶|枫叶|柳树|小树|小鸟|飞鸟|海鸥|树梢|猫咪|小猫|小狗|蝴蝶|动物|植物|果实|水果|苹果|梨子|茶壶|茶杯|陶罐|陶器|'
    r'远景|近景|倒影|光线|影子|明暗|光斑|背景|底色|前景|纹理|轮廓|留白|色块|色彩|颜色|层次|细节|氛围|静物|人物|肖像|草图|画作|图画|风景|自然|作品|习作|小景|小桥|石桥|拱桥|桥梁|长桥|建筑|房子|小屋|老街|灯光|路灯|'
    r'红色|蓝色|绿色|黄色|白色|紫色|黑色|橙色|金色|粉色|深色|浅色|暖色调|冷色调|暖色|冷色|淡蓝|深蓝|浅蓝|一幅|几幅|一张|几张|一组|一首|几首|一段|几个|几件|一件|'
    r'钢笔|铅笔|彩笔|油彩|水粉|粉笔|素描纸|水彩纸|手工纸|技法|练习曲|曲子|新歌|民谣|新作|小品|随笔|明信片|书签|手账|贺卡|小诗|短诗|海报|插图|作业|主题|展览|写意|写实|'
    r'[山水湖海桥云树花草鸟鱼猫狗船光影雨雪月日星空]')
_JOIN=re.compile(r'的|和|与|及|还有|以及|里的|下的|边的|上的|中的|为主|为背景|为主题|为底色|练习|练了|为题|了|完成|上色|搭配|混合|画了|画|描绘|点缀|映出|倒映着|飘着|盛开|浮现|洒落|笼着|挂着')
_PLACES=re.compile(r'(?:在|去|到)(?:校园|公园|河边|海边|路边|湖边|江边|山里|花园|户外|室外|郊外|教室|画室|教室里|画室里|树下|山间|溪边|街角|广场|湖畔|桥下|家里|工作室)(?:里|边|旁)?')
_EXTRA=re.compile(r'使用了?|选用|采用|保留了|用了|选择了|选了|展示了|描画了|练习了|绘画|欣赏了|观察了|去写生|参加了|去采风|画的是|画下了|拍的是|分享了|画|写生|写了|描了|在画|在练习|用')

@lru_cache(1)
def _nominals():
    # Offline subset of jieba 0.42.1, see lab/nominals41.py. A noun tag
    # alone is insufficient: only accept short modifiers in a closed clause.
    raw=Path(__file__).with_name('jieba-nominal.zlib').read_bytes()
    if digest(raw)!='b4956cd2ef6568c51a0bc7fbc10d593a1aa245220d90d9d7b8f5185881d7b383':
        raise IntegrityError('活动词表校验失败')
    return frozenset(zlib.decompress(raw).decode().splitlines())

_COMPOSE=re.compile(
    r'今天|昨天|周末|傍晚|黄昏|下午|我们|同学们|大家|一起|新的|旧的|最后|原来|门口|窗外|旁边|草地|树下|河边|路旁|路上|海面|水中|'
    r'[幅张件只束间枚座匹条棵朵把种片段场首支页面个曲群台盏对套卷盆株杯角]|[一两几半]|[春夏秋冬东西南北上下里外边旁中前后间]|'
    r'[老小大新旧远近高矮长短深浅明暗红绿蓝黄白紫橙黑灰金银粉淡冷暖]|[雨雪泥土石木纸竹布线手灯光夜晨暮朝草叶柳风河江溪港湾路窗门楼钟船塔亭岸田园霞村川岭林坡岸谷雾顶墙苔屋椅台果茶]|[稿图画照曲歌诗字帖展印笔本谱版色景样纹影像]')

def _object(text,*,art=False):
    if not text or len(text)>36:
        return False
    # Finite segmentation rather than greedy matching of a single prefix.
    # Whole-object coverage is mandatory even when a word has multiple tags.
    @lru_cache(None)
    def match(i,main,extra):
        if i==len(text):
            return main or (art and extra==1)
        for pat in (_CREATIVE,_SCENE,_JOIN,_COMPOSE):
            m=pat.match(text,i)
            if m and match(m.end(),main or pat in (_CREATIVE,_SCENE),extra):
                return True
        if extra<2:
            for j in range(min(len(text),i+4),i+1,-1):
                if text[i:j] in _nominals() and match(j,main,extra+1):
                    return True
        return False
    return match(0,False,0)

_NATURAL_GROUP=re.compile(
    r'(?:丛|簇|株|盆|束|排|片|棵|朵|枝|团|群|对|只|条)'
    r'(?:淡|深|浅)?(?:紫|青|红|绿|黄|白|蓝|金|粉|山|野|老|嫩|小|大)(?:色的?)?'
    r'(?:藤|草|花|叶|树|竹|苔|松|柳|梅|菊|兰|荷|枫|桃|杏|莲|云|鸟|鹤|燕|雀|蝶|鱼|鸭|鹅)')

# A suffix such as 班 (class / transport service) does not make an
# arbitrary predicate a group name. Unresolved headings are significant.
_ARTIST = re.compile(
    rf'(?:(?:{NATURE_NAME})?(?:画社|画室|画坊|画院|剧团|乐团|艺术团|文社)|'
    rf'(?:{NATURE_NAME})?(?:摄影|美术|绘画|水彩|水墨|艺术|文学|书画|书法|音乐|陶艺|插花|剪纸|手工|'
    r'园艺|自然|舞蹈|写生|读书|民乐|版画|朗诵|诗歌|观察|合唱|素描|油画|钢琴|插画|国画|折纸|绘本|花艺)'
    r'(?:兴趣小组|小组|组|社|社团|队|班|学会|工作室|工坊|协会|俱乐部|研究会|团))')
_ACTOR_RISK=re.compile(
    r'停|取缔|关闭|取消|涨价|降价|供[应给]|售[罄价出]|限|终止|缺货|休[业学课息]|退[课费货]|封[路港箱门馆]|禁|'
    r'收[件取]|[免收]费|[借交领还退带送取]件|借[书阅]|凭|[一二两三四五六七八九十]+[件册本次时点元]|[满持验核]证|[早午晚]班|押金|上限|下限')


def _record(clause,first):
    if _VISUAL.fullmatch(clause):
        return 'image'
    if _TIME.fullmatch(clause):
        return 'caption'
    body=_TIME.sub('',clause,count=1) if _TIME.match(clause) else clause
    actor=_ACTOR.match(body)
    if actor:
        if not _ARTIST.fullmatch(actor[0]) or _ACTOR_RISK.search(actor[0]):
            return 'unknown'
        body=body[actor.end():]
        if first and _CAPTION.fullmatch(body):
            return 'caption'
        if not body:
            return 'unknown'
    else:
        body=re.sub(r'^(?:同学们|我们|大家一起|大家|我|同伴们)','',body)
    body=re.sub(r'^(?:一起去|一起|又|还|刚刚|刚才|刚|也|继续|正在|已经|主要|共同|分别|合作|都|这次|这回|集体)','',body)
    if _TIME.match(body):
        body=_TIME.sub('',body,count=1)
    where=_PLACES.match(body)
    if where:
        body=body[where.end():]
    if first and (_CAPTION.fullmatch(body) or
                  (actor and _CREATIVE.search(clause) and _object(body,art=True)
                   and not _CREATION.match(body) and not _REPORT.match(body)
                   and re.search(r'(?:展览|写生|摄影|活动|练习|画展|习作|作品|相册|手记|小记|纪要|游记|记录|日记)$',body))):
        return 'caption'
    # Take the longest matching action, accounting for 了 as a suffix.
    matches=[m.end() for p in (_CREATION,_REPORT,_EXTRA) if (m:=p.match(body))]
    if matches:
        end=max(matches)
        rest=body[end:].removeprefix('了')
        if body[:end] in {'用','用了','使用','使用了','采用','选用'} and not _CREATIVE.search(rest):
            return 'unknown'
        if _object(rest,art=bool(_CREATIVE.search(clause))) or (not rest and body[:end] in {'写生','素描','排练','去写生','去采风'}):
            return 'action'
    if actor and _CREATIVE.search(clause):
        # Some names contain a group suffix. Try a later suffix only when
        # the intervening part is itself a recognised medium or group.
        other=re.match(r'^(?:摄影|绘画|书画|美术|文学|绘本|书法|音乐|艺术|手工)?(?:兴趣小组|小组|工作室|爱好者|社团|协会|社|组|班|团)',body)
        if other and other.end()<len(body):
            alternate=_record(body[other.end():],False)
            if alternate=='action':
                return alternate
    if _object(body) and _CREATIVE.search(body):
        return 'image'
    if re.fullmatch(r'[\u3400-\u9fff]{1,7}(?:有一|映出|飘过|盛开|浮现|洒落|笼着|飘着|挂着)[\u3400-\u9fff]{1,10}',body):
        parts=re.split(r'有一|映出|飘过|盛开|浮现|洒落|笼着|飘着|挂着',body,maxsplit=1)
        if ('有一' in body and _object(parts[0],art=True)
                and _NATURAL_GROUP.fullmatch(parts[1])):
            return 'image'
        if not all(_object(v,art=True) for v in parts):
            return 'unknown'
        return 'image'
    if not first:
        # Short, purely descriptive continuation with an explicit appearance
        # or physical scene verb. Neither side may contain another predicate.
        visual=re.fullmatch(r'(.{1,9}?)(映着|映在|映出|照在|洒在|挂在|浮在|留在|印在|落在|挂着|有一|呈现|泛着|透出|铺满|开满|点缀|变得|显得|看起来|变成|更|很|特别|比较|呈)(.{1,10})',body)
        if visual and _object(visual[1]) and _object(visual[3],art=True):
            return 'image'
    return 'unknown'

def _description(body):
    clauses=[s.strip() for s in re.split(r'[,，。!?！？;；\n]',body) if s.strip()]
    if not clauses:
        return 'unclassified'
    kinds=[_record(c,i==0) for i,c in enumerate(clauses)]
    if 'unknown' in kinds or ('action' not in kinds and not (
            kinds[0]=='caption' and 'image' in kinds and _ACTOR.match(clauses[0]))):
        return 'unclassified'
    if _CREATIVE.search(body):
        return 'creative_report'
    if _ACTOR.match(clauses[0]):
        return 'activity_log' if kinds[0]=='caption' else 'separate_activity'
    return 'unclassified'


def profile(note):
    body=norm('\n'.join(note.lines[note.front_end:])).strip()
    everything=norm(note.path+' '+str(note.meta.get('title',''))+' '+body)
    if set(note.meta)-_META or len(body)>360 or not plain_header(note):
        return 'possible_constraint'
    if any(norm(str(note.meta.get(k,''))) not in ('','diary','log','journal','note','笔记','日志','记录')
           for k in ('type','kind')):
        return 'unclassified'
    if _DIRECTIVE.search(everything) or _CONSTRAINT.search(everything) or _RISKY.search(everything):
        return 'possible_constraint'
    return _description(body)


# An extra operative predicate can be an event-triggered exception even
# without a conventional "if". Do not try to enumerate all conjunctions
# or assume that the same activity must be described with identical words.
_BOUNDARY=re.compile(
    r'停[止收办发运航课工服用业驶销]|暂停|作废|失效|撤回|无效|终止|废止|关闭|闭店|闭馆|闭场|'
    r'不再|失去|取消|改为|恢复|顺延|延长|提前|推迟|暂缓|改至|改到|拒绝|须先|生效|才可|'
    r'(?:权益|优惠|资格|许可|特许|待遇|例外|活动|服务|受理|申请|开放|时段|期限|预约|登记|提交)(?:期|时间)?(?:开始|截止|结束|到期)|'
    r'\b(?:end[sd]?|expir(?:es?|ed)|cancel(?:led)?|suspend(?:ed)?|revok(?:ed|e))\b',re.I)


def _extra_boundary(value,statements):
    return any(segment and segment not in statements and _BOUNDARY.search(segment)
               for segment in map(str.strip,re.split(r'[。.!?;\n]',norm(value))))


def _stated_conjunction(d,snap,refs):
    """Distinguish an explicit conjunction of signed premises from a new condition.

    Only the reviewer's connective may be structural. Keep both operands,
    source clauses and every other condition in the screening context. This
    never validates the underlying claim, nor exempts a change to a premise.
    """
    reason=norm(d.get('reason',''))
    join='同时满足'
    if (join not in reason or len(refs)<3 or len(refs)>12 or len(d.get('branches',()))!=1
            or set(d['branches'][0])!={'S'+str(i+1) for i in range(len(refs))}
            or len({r['doc_id'] for r in refs})!=len(refs)):
        return False
    # Require two operands in one rule and separate supporting leaves.
    pair=re.compile(r'同时满足([\u3400-\u9fff]{2,24}?)(?:和|以及|与)([\u3400-\u9fff]{2,24}?)两项条件')
    matches=list(pair.finditer(reason))
    if len(matches)!=1 or join in pair.sub('',reason).replace(join+'两项条件',''):
        return False
    x,y=matches[0].groups()
    if x in y or y in x or join in x+y:
        return False
    pieces=[]
    for ref in refs:
        n=snap.notes.get(ref['doc_id'])
        if (not n or ref['start']!=ref['end'] or n.sha!=ref['source_sha256']
                or not 0<ref['start']<=len(n.lines)):
            return False
        pieces.append(norm(n.lines[ref['start']-1]))
    def covered(t,v):
        return t in v or any(t[:j] in v and t[j:] in v for j in range(2,len(t)-1))
    # Two overlapping fragments in the same rule cannot count as the
    # attestations. Exact text for the two terms remains available below.
    for j,v in enumerate(pieces):
        if not (covered(x,v) and covered(y,v) and re.search(r'且|并且|同时|以及',v)):
            continue
        left={i for i,t in enumerate(pieces) if i!=j and covered(x,t)}
        right={i for i,t in enumerate(pieces) if i!=j and covered(y,t)}
        if left and right and len(left|right)>=2:
            return True
    return False


def proof_context(snap,event,refs,nodes=None):
    """Follow *signed* dependencies. A shortcut cannot ignore how a parent
    defined a term, an exception or a negative premise in the original text.
    This material is transient and must never be included in a public view.
    """
    evidence=[]
    reviewed=[]
    statements=set()
    scopes=set()
    todo=[event]
    seen=set()
    while todo:
        node=todo.pop()
        d=node.get('decision',{})
        statement=norm(d.get('statement','')).strip().rstrip('。.')
        if statement:
            statements.add(statement)
        if d.get('scope'):
            scopes.add(norm(d['scope']))
        if (_BOUNDARY.search(norm(d.get('exceptions',''))) or
                _extra_boundary(d.get('reason',''),{statement})):
            return None
        evidence.extend(str(d.get(k,'')) for k in
                        ('subject','scope','topic','exceptions','aliases'))
        reason=str(d.get('reason',''))
        if node is event and not node.get('dependencies') and _stated_conjunction(d,snap,refs):
            # Only these two already witnessed connectives may be structural.
            # Check the actual rule and full source text independently below.
            inspected=re.sub(r'(两项[\u3400-\u9fff]{0,6}确认)同时有效',r'\1有效',statement)
            if linked_condition(inspected) or linked_condition(reason.replace('同时满足','满足')):
                return None
            reviewed.extend((statement,reason))
        else:
            evidence.extend((statement,reason))
        for key in node.get('dependencies',{}):
            if not nodes or key not in nodes:
                return None
            if key not in seen:
                todo.append(nodes[key])
                seen.add(key)
    docs=set()
    for ref in refs:
        n=snap.notes.get(ref['doc_id'])
        if not n or n.sha!=ref['source_sha256']:
            return None
        if n.doc_id not in docs:
            docs.add(n.doc_id)
            # A definition may occur before or after the selected line.
            # Very large or incomplete proofs require human review instead.
            if len(n.lines)>600 or sum(map(len,n.lines))>24000:
                return None
            if (_extra_boundary(n.title,statements) or _extra_boundary(n.path,statements)):
                return None
            for raw in n.lines[n.front_end:]:
                if _extra_boundary(raw,statements):
                    # A pure cutoff already stated for the exact signed
                    # audience can also underlie a shorter paraphrase.
                    value=norm(raw).strip().rstrip('。.')
                    if not any(value.startswith(scope) and re.fullmatch(
                            rf'(?:在|于){_EXACT_TIME}停止(?:{_END_ACTION})',value[len(scope):])
                               for scope in scopes):
                        return None
            # The schema label "vaks_id" is common to unrelated documents.
            # Keep the value (and any comment), not the literal field name.
            evidence.extend((n.path,n.title))
            evidence.extend(line.removeprefix('vaks_id:') for line in n.lines[:n.front_end])
            evidence.extend(n.lines[n.front_end:])
    if linked_condition(' '.join(evidence)):
        return None
    # Keep every actual signed term for overlap and exception checks.
    return ' '.join(evidence+reviewed)


def compare_change(snap,event,refs,changed,previous,classes,cleared,*,nodes=None):
    d=event.get('decision',{})
    names=[norm(v) for v in [d.get('subject',''),*d.get('aliases',[])] if v]
    docs={r['doc_id'] for r in refs}
    evidence=proof_context(snap,event,refs,nodes)
    dependent=evidence is None
    evidence=evidence or ''
    watch=tokens(evidence) - {'md'}
    verdict={}
    for doc in changed:
        note=snap.notes[doc]
        material=norm(note.path+'\n'+'\n'.join(note.lines))
        if doc in docs:
            reason='direct_source'
        elif dependent:
            reason='proof_condition'
        elif ((doc not in previous or doc in cleared)
              and (observation:=distinct_observation(note,d,evidence))):
            reason=observation
        elif any(name in material for name in names):
            reason='named_subject'
        elif classes[doc] not in DISJOINT:
            reason=classes[doc]
        elif doc in previous and doc not in cleared:
            reason='previous_version_unchecked'
        elif watch & tokens(material):
            reason='shared_context'
        else:
            reason=classes[doc]
        verdict[doc]=reason
    return verdict


DISJOINT={'different_partition','creative_report','separate_activity','activity_log','local_invitation',
          'activity_observation','craft_observation','field_observation','scene_observation','decor_observation'}

def affected_by(messages):
    # A scheduled announcement is never carried as a disjoint file. Edits
    # and removals must be evaluated immediately, even before the start.
    return any(x not in DISJOINT and x!='future_notice' for x in messages.values())
