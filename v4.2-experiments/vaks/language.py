"""One reproducible analysis for title, passage, line and question.

These transformations never touch stored note text. Query expansions are weak,
publicly inspectable search terms. No expansion is permitted to become a fact.
"""
from __future__ import annotations
import re
import unicodedata
from collections import Counter
from functools import lru_cache
from pathlib import Path

import opencc

from .common import digest

LANG_VERSION = "v2-lang-01"
_T2S = Path(opencc.__file__).parent / "dictionary" / "TSCharacters.txt"
CHARMAP = {ord(k): vs.split()[0] for k, vs in
           (ln.split("\t",1) for ln in _T2S.read_text().splitlines() if "\t" in ln)
           if len(k)==1}
LANG_DIGEST = digest(LANG_VERSION + digest(_T2S.read_bytes()))
CHARMAP.update({ord(x):None for x in "\u200b\u200c\u200d\ufeff"})
TOKENS = re.compile(r"[\u3400-\u9fff]+|[a-z]+(?:[0-9]+[a-z]*)?|[0-9]+(?:\.[0-9]+)?")
# Keep negations, exceptions, quoted names, and digits in both languages.
STOP_EN = frozenset(("a an the and or by of is on be at as a are in will was were from is am i s so that "
                     "to for it we their with which they he she this than you please that when where would "
                     "what how there could these those then if about can who have has had its same").split())
SKIP_QUERY = re.compile("请问|请帮我|能不能帮我|能帮我|帮我|想了解|想确认|我记得|我想|按存档|存下来的|照存|"
                        "能不能|那份|这份|这篇|那个|这个|说的|课上的|分别是|分别|资料里|到底|需要|有关的|怎么|"
                        "如何|哪一|什么|怎么回事|几时|多少|为何|为什么|怎样|有哪些|哪些|一下|那段|这个问题|"
                        "找找|帮忙|你能|看一看|是不是|之前说|可以|有没有|根据|请查|请找|请把|可否|具体|哪儿")
ZH_NUM = "〇零一二两三四五六七八九十"
CN_DIGIT = {c:v for c,v in zip(ZH_NUM,(0,0,1,2,2,3,4,5,6,7,8,9,10))}
MONTHS = "january february march april may june july august september october november december".split()
DATE = re.compile(r"(?<!\d)(?:(?:19|20)\d{2}[-./年])?([0-9]{1,2})\s*(?:月|[./-])\s*(\d{1,2})(?:[号日])?(?!\d)")
COURSE = re.compile(r"(?<![a-z\d])(?:[a-z]{2,5}\s*[-_]?)?([0-9]{4})(?![a-z\d])")


def norm(s):
    return unicodedata.normalize("NFKC",s).casefold().translate(CHARMAP)


def cn_int(value: str) -> str:
    if "十" in value:
        a,_,b=value.partition("十")
        if len(a)<=1 and len(b)<=1:
            return str(10*CN_DIGIT.get(a,1)+CN_DIGIT.get(b,0))
        return value
    return "".join(str(CN_DIGIT.get(c,c)) for c in value)


def numbers(s: str) -> str:
    return re.sub("["+ZH_NUM+"]{1,4}(?=\\s*[月日号周讲课天年章节次页段时分点项人个楼组版成])",
                  lambda m:cn_int(m[0]),s)


@lru_cache(8192)
def stem(word: str) -> str:
    if len(word) < 4:
        return word
    if word.endswith("ies") and len(word)>4:
        return word[:-3]+"y"
    if word.endswith("ing") and len(word)>=6:
        word=word[:-3]
        if word[-2:-1]==word[-1:] and word[-1] not in "ls":
            word=word[:-1]
    elif word.endswith("ed") and len(word)>5:
        word=word[:-2]
    elif word.endswith("s") and len(word)>=4 and not word.endswith(("ss","us","is","ics","sis")):
        word=word[:-1]
    if len(word)>4 and word.endswith("e"):
        word=word[:-1]
    return word


def terms(text: str, *, normalized=False):
    for term in TOKENS.findall(text if normalized else norm(text)):
        if "\u3400" <= term[0] <= "\u9fff":
            for c in term:
                yield ":"+c
            for i in range(len(term)-1):
                yield term[i:i+2]
        elif term[0].isalpha():
            if term not in STOP_EN:
                yield stem(term)
                if m:=re.fullmatch(r"[a-z]{2,5}(\d{3,})",term):
                    yield m[1]
        else:
            yield term
            if len(term)==2 and term[0]=="0":
                yield str(int(term))


def date_keys(raw: str) -> set[str]:
    keys=set()
    for m in DATE.finditer(numbers(norm(raw))):
        month,day=map(int,m.groups())
        if month in range(1,13) and day in range(1,32):
            keys.add(f"{month:02}-{day:02}")
    return keys


def course_keys(raw: str) -> set[str]:
    """Explicit alphanumeric course codes only, independent of a particular course list."""
    return {m[1] for m in COURSE.finditer(norm(raw)) if not m[1].startswith(("19","20"))}


# General academic, business and office vocabulary. All terms are optional and weak.
GLOSSARY = (
    ("截止|限期|最迟|到期|期限|迟交", "deadline due date late penalty"),
    ("上载|提交|交卷|上传|缴交|递交", "upload submit submission"),
    ("分数|成绩|评分|比重|占多少|占几|占比|百分之|占总分", "marks weight weighting assessment score percentage"),
    ("评核|考核|考评", "assessment evaluation grading"),
    ("声明|申报|披露", "declaration acknowledgement disclosure"),
    ("参考|引文|引用|文献", "reference citation literature"),
    ("脚注|注释", "footnote notes"), ("附录|附表", "appendix annex"),
    ("期限|多久|多长|时长", "period duration"),
    ("篇幅|字数|字以内|多少字|多少词", "length word words count"),
    ("证据|凭据|凭证", "record evidence proof"),
    ("原始|原件|原文", "original"), ("核对|核实|核验", "confirm verified check"),
    ("指南|指引", "guideline guide"), ("大纲|纲要", "outline syllabus module"),
    ("安排|时间表|校历|课表|周次", "calendar timetable schedule week"),
    ("分组|小组|团队", "group team"), ("报告|论文|书面", "report paper essay written project"),
    ("演讲|汇报|展示|主讲", "presentation present"),
    ("个案|案例", "case"), ("要求|规则|规定", "required requirements rules"),
    ("通知|函件|电邮|邮件", "email notice"), ("报名|注册", "registration enroll"),
    ("课堂|授课|讲座|讲义|课件|幻灯|第.讲", "lecture slides class"),
    ("考试|期末试|测验|期中", "test examination exam midterm"), ("作业", "assignment homework"),
    ("时间|几时", "time"), ("周|星期", "week"), ("日期|几号|哪天", "date"),
    ("个人|独立", "individual"), ("项目|专题|计划书", "project proposal"),
    ("数量|人数|多少人", "number participants"), ("表单|表格", "table form"),
    ("统计", "statistics"), ("测量", "measurement measure"), ("研究", "research study"),
    ("样本|抽样", "sample sampling"), ("数据|资料", "data"),
    ("理论|原理", "theory"), ("概念|定义", "concept definition"),
    ("变量", "variable"), ("问卷", "survey questionnaire"),
    ("影响|效果", "effects impact"), ("结果", "outcome results"),
    ("关系|相关", "relation association correlation"),
    ("风险", "risk"), ("政策", "policy"), ("行动|计划", "action plan"),
    ("录音|录制|转录", "audio record transcript"),
    ("文件", "file document"), ("问题|题目", "question topic"),
    ("合同|合约|条款", "agreement provision terms contract"),
    ("保险|保单", "insurance policy"), ("保障", "benefit cover"), ("保费", "premium"),
    ("费用|收费|金额", "fee cost amount"), ("生效", "effective"),
    ("产品", "product"), ("版本", "version"), ("例外|不包括|除外", "exception exclude"),
    ("住户|家庭", "household family"), ("讨论", "discussion"),
    ("迟到|迟到早退|出席|出勤|缺席|缺勤", "late attendance absence absent"),
)
GLOSS_PAIRS = [(re.compile(rx),set(terms(english))) for rx,english in GLOSSARY]


def query_terms(question: str, extra: str="", *, expand=True) -> dict[str,float]:
    clean=numbers(norm(question))
    core=set(terms(SKIP_QUERY.sub(" ",clean),normalized=True))
    if not core:
        core=set(terms(clean,normalized=True))
    words={k:1.0 for k in core}
    for k in terms(extra):
        words.setdefault(k,.85)
    if expand:
        for rx,keys in GLOSS_PAIRS:
            if rx.search(clean):
                for k in keys:
                    words.setdefault(k,.42)
        for key in date_keys(clean):
            month, day = map(int,key.split("-"))
            for k in terms(MONTHS[month-1]+" "+str(day)):
                words.setdefault(k,.35)
    singles=len([k for k in words if not k.startswith(":")])==0
    for k in words:
        if k.startswith(":"):
            words[k] *= .14 if not singles else 1.0
        if k.isdigit() and len(k)<=2:
            words[k]*=.65
    return dict(sorted(words.items()))

