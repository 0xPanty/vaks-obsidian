"""Question planning. It may change the search strategy, never the status of a claim."""
from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import PurePosixPath
import re

from .blocks import inferred_role
from .language import norm, numbers, course_keys, date_keys, query_terms
from .policy import domains
from .vault import Note

MODES = {"quote":"查原话","requirements":"查要求","explain":"理解概念",
         "current":"查进度","history":"看沿革"}
NOTICES = {
    "history":"按当时能看到的版本核对，区分生效日期和获知日期。",
    "quote":"返回归档原文。机器转录只用来定位回听，仍需核对原始录音。",
    "requirements":"核对适用对象、版本、截止时间和例外。归档资料无法证明今天的安排。",
    "explain":"原文、整理和解释分开看，未说明的数字或条件须保留为缺口。",
    "current":"档案只代表记录时点。本人自述和操作说明都不能代替实际回执。",
}
# Hints only. Soft routing cannot establish that a source is authoritative.
ROUTER = [
    ("history",r"曾经|以前|为什么改|后来.{0,8}(改|决定)|当时|历次|旧[版稿本规的]|修订前|更改前|一开始|起初|最初|原先|原本|原定|上一版|首批|之前.{0,6}(改|用的|选)|历史|沿革|来龙去脉|改[了过]几|新旧|前后|从.+到.+(变化|几次|过程|改了)|变过|版本|[去前]年.{0,7}时"),
    ("quote",r"原来怎么说|哪[一两]?(句|段|页|分钟|行)|原[句文话词]|照抄|逐字|一字不|怎么写的|原样|录音|回放|转录|录像|听到|回听|时间(点|码|戳)|几分几秒|进度条|怎么说的|发言人|原封不动|准确措辞"),
    ("explain",r"为什么|差在哪|区别|什么意思|怎么理解|原理|有何不同|什么道理|概念|举个例子"),
    ("current",r"卡在哪|送达|到账|单号|回单|现在|目前|接着|进度|做到|做完|确认过|核验过|过了没|了[么吗没]|最新|回执|收到|还有没|尚未|还(没|差|缺|剩)|下一步|上次|状态|完成|手头|进行到|最后一次|上次停|定稿|有没.{0,10}(交|收|办|签|补|上传|提交|审|批|发|回复|确认|完成)"),
    ("requirements",r"几时交|几时要交|点交|几时截止|交咩|要交咩|几时要|要喺|要求|允许|期限|最[晚迟少多]|必须|规定|规则|能带|要[带交备附]什么|哪[些几].{0,7}(证明|材料|资料|文件|审批|环节)|截止|日期|到期|几[天点号份日]|哪天|字数|篇幅|评分|迟交|迟到|占几|占多少|比例|谁.{0,4}签|权重|条款|交[到给]|扣分|出勤|上限|下限|要不要|可不可以|需要|格式|程序|审批"),
]
ROUTER = [(k,re.compile(pattern)) for k,pattern in ROUTER]
# A small, explicit local profile grounded in the four course directory names.
# Callers can opt out or supply their own. No dates, numeric answers or citations.
PPRG_NAMES = {
    "6101": ("公共政策分析","公共政策课","public policy analysis"),
    "6102": ("风险治理","风险管治","governing risk"),
    "6103": ("研究方法","研究法","research methods"),
    "6204": ("智慧安老","安老课","智慧养老","乐龄","安老导论","smart ageing","smart aging"),
}
ROLE_RULES = (
    ("transcript", r"机器稿|原声|原话|逐字|回听|录音|转录|钉钉|几分几秒|粤语|说过|时间戳",
     r"逐字|听记|转录|转写|原声|录音|transcript|asr|钉钉|主段"),
    ("slides", r"课件|幻灯片|讲义|slide|ppt|哪页|课上",
     r"课件|讲义|lecture|slide|ppt|\.pdf|教材"),
    ("outline",r"大纲|课程表|纲要|syllabus|outline|教学计划",r"大纲|课程表|纲要|syllabus|outline|教学计划"),
    ("notice",r"通知|原表|邮件|电邮|通告|学校信|官网|校历|考试期",r"通知|邮件|电邮|通告|官网|校历|calendar"),
    ("record",r"核对|核验|核实|最后一次|进度|回执|实际|到场|复核|校正|对比|后来",
     r"核对|核验|核实|校正|实测|复核|记录|变更|回执|证据"),
    ("study",r"温习|笔记|复习|预习|手册|整理",r"温习|笔记|复习|预习|手册|整理"),
    ("source",r"原文|课本|资料原件|完整提取|原件|英文|正文|原表|哪一页",r"原文|课本|guideline|brief|outline|完整提取|原件|正文|提取|全文"),
    ("index",r"时间索引|清单|索引里|索引中|入口",r"索引|清单|入口"),
    ("rule",r"评分|要求|评核|作业|字数|格式|截止|考核|规则|指引|guideline|assessment",r"评分|评核|规则|指引|guideline|assessment|考试|要求|brief|rubric|syllabus|outline"),
)
ROLE_RULES = [(k,re.compile(q),re.compile(title)) for k,q,title in ROLE_RULES]
ROLE_WEIGHTS = {
    "current":{"work":1.34,"review":1.19,"decision":1.12,"draft":.74,"archive":.62,"transcript":.73},
    "requirements":{"notice":1.25,"original":1.16,"review":1.09,"draft":.72,"archive":.67,"transcript":.79},
    "quote":{"original":1.13,"transcript":1.16,"notice":1.08,"draft":.84},
    "history":{"archive":1.15,"review":1.14,"decision":1.15,"work":1.05},
    "explain":{"summary":1.12,"original":1.11,"draft":.84,"archive":.78},
}


def classify(question, mode="auto"):
    if mode=="auto":
        q=norm(question)
        return next((k for k,rx in ROUTER if rx.search(q)),"explain")
    if mode not in MODES:
        raise ValueError("unsupported mode")
    return mode


def derive_facets(question: str) -> tuple[str,...]:
    # Original wording is always retained. A clause can supplement it,
    # never silently replace the rest of the request.
    chunks=re.split(r"[？?。！!；;\n]|(?:另外|再帮我|还想知道|又是|同时还要)",question)
    candidates=[s.strip(" ,，") for s in chunks if len(s.strip())>=5]
    if len(candidates)<2:
        candidates=[c.strip() for c in re.split(r"[，,]|以及|还有|另外|并且", question) if len(c.strip())>=7]
    return tuple(dict.fromkeys(candidates[:5])) if len(candidates)>=2 else ()


@dataclass(frozen=True)
class Request:
    question: str
    mode: str="auto"
    domain: str=""
    terms: str=""
    facets: tuple[str,...]=()
    restrict_to: tuple[str,...]=()
    use_memory: bool=True
    automatic_terms: str=""

    def __post_init__(self):
        if not isinstance(self.question,str) or not self.question.strip() or len(self.question)>2000:
            raise ValueError("please provide a question of 1–2000 characters")
        if not isinstance(self.mode,str) or self.mode not in {*MODES,"auto"}:
            raise ValueError("invalid retrieval mode")
        if not isinstance(self.domain,str) or len(self.domain)>120:
            raise ValueError("invalid domain")
        if not isinstance(self.terms,str) or len(self.terms)>1000:
            raise ValueError("terms must be a string, up to 1000 characters")
        for items,n in ((self.facets,8),(self.restrict_to,256)):
            if (not isinstance(items,(list,tuple)) or len(items)>n or
                    any(not isinstance(t,str) or not t.strip() or len(t)>500 for t in items)):
                raise ValueError("invalid query list")
        if type(self.use_memory) is not bool:
            raise ValueError("use_memory must be Boolean")


def query_key(req):
    """Do not transfer votes across user-supplied qualifiers, facets or restrictions."""
    from .common import canonical, digest
    if not (req.terms.strip() or req.facets or req.restrict_to):
        return ""
    return digest(canonical([req.terms.strip(),list(req.facets),sorted(set(req.restrict_to))]))


@dataclass(frozen=True)
class Plan:
    request: Request
    domain: str
    mode: str
    facets: tuple[str,...]
    tokens: dict
    dates: set[str]
    courses: set[str]
    explicit_courses: set[str]
    roles: set[str]
    norm: str
    warnings: tuple[str,...]

    def public(self):
        return {"domain":self.domain,"mode":self.mode,"mode_label":MODES[self.mode],
                "explicit":self.request.mode!="auto","dates":sorted(self.dates),
                "courses":sorted(self.courses),"source_hints":sorted(self.roles),
                "checklist":list(self.facets) or [self.request.question],"warnings":list(self.warnings)}


def make_plan(request: Request,space:str,*,expand=True,profile:dict|None=None):
    mode=classify(request.question,request.mode)
    text=norm(request.question)
    explicit=course_keys(text)
    courses=explicit or {k for k,v in (profile or {}).items() if any(x in text for x in v)}
    roles={k for k,rx,_ in ROLE_RULES if rx.search(text)}
    warns=[NOTICES[mode]]
    if len(date_keys(text))>=2 or "history"==mode:
        warns.append("按每个时点分别列证据。核对日期、文件日期和生效日期可以不同。")
    if len(courses)>1:
        warns.append("本题涉及多个对象，分别核对每个对象。")
    return Plan(request,request.domain or space,mode,tuple(request.facets) or derive_facets(request.question),
                query_terms(request.question,request.terms.strip() or request.automatic_terms,expand=expand),date_keys(text),
                courses,explicit,roles,text,tuple(warns))


@dataclass(frozen=True)
class DocSignals:
    name: str
    role: str
    courses: set[str]
    dates: set[str]
    hints: set[str]
    domains: frozenset[str]

    @classmethod
    def from_note(cls,note:Note,space:str):
        name=norm(PurePosixPath(note.path).stem)
        path=norm(note.path)
        return cls(name,inferred_role(note),course_keys(path),date_keys(name),
                   {k for k,_,rx in ROLE_RULES if rx.search(name)},
                   domains(note,space))

    def eligible(self,plan):
        return plan.domain in self.domains

    def gain(self,p:Plan):
        out=ROLE_WEIGHTS[p.mode].get(self.role,1.)
        if p.courses:
            explicit=bool(p.explicit_courses)
            if p.courses & self.courses:
                out *= 1.34 if explicit else 1.16
            elif self.courses:
                out *= .58 if explicit else .83
        if p.dates:
            out *= 1.32 if p.dates & self.dates else .9 if self.dates else .99
        if p.roles & self.hints:
            out *= 1.22+.075*min(2,len(p.roles & self.hints)-1)
        if self.role=="index" and "index" not in p.roles:
            out*=.86
        if ("transcript" in p.roles and "transcript" in self.hints and
                self.role not in {"summary","index","review"}):
            out*=1.15
        if "source" in p.roles and self.role in {"original","notice"}:
            out*=1.12
        return out

