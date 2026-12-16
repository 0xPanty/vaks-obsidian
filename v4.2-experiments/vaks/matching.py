"""Language-aware query assistance. Supplementary words never appear as evidence."""
from __future__ import annotations
from collections import defaultdict
from math import log,sqrt
import re
import numpy as np

from .language import STOP_EN,terms,norm

LANGUAGE=re.compile(r"英语|英文|原句|原文|英译|课件|投影片|讲义|逐字|转录|回听|录音|钉钉|听写|原话|"
                    r"\b(?:ppt|pdf|slides?|lecture|module|syllabus|rubric|guidelines?|transcript|tutorial|outline|asr)\b")
FILLER=frozenset(terms("english chinese sentence original text find exact lecture teacher help copy read version "
    "look question ask tell date example list file slide quote group project report ppt guideline course "
    "outline minute second time hour document data see need first paper source school class information"))
WORD=re.compile(r"[a-z]{3,}")


def english_terms(translated):
    words=WORD.findall(translated.lower())
    return " ".join(dict.fromkeys(w for w in words if w not in STOP_EN))[:900]


def eligible(question):
    q=norm(question)
    return bool(LANGUAGE.search(q)) and len(re.findall(r"[\u3400-\u9fff]",q))>=4


def focus(idx,plan,idf,scores,strength):
    """Promote coverage of rare content near the same line, once per distinct stem.

    A transcript or slide title frequently matches *what to open*. Its course name,
    file type and date tell little about *which part* contains the answer.
    """
    if not strength:
        return scores
    n=len(scores)
    keys={k for k in plan.tokens if len(k)>2 and k.isascii() and k.isalpha() and k not in FILLER}
    worth={k:(.25 if k in idx.name else 1.)*(.65+idf(k))**1.15
           *(.6+log((n+2)/(len(idx.post[k])+1)))**.62
           for k in sorted(keys) if k in idx.post}
    if not worth:
        return scores
    peaks=np.zeros(n,dtype=np.float64)
    local=np.zeros(n,dtype=np.float64)
    for key,w in worth.items():
        seen=set()
        for i,count in idx.post[key]:
            peaks[i]+=w
            for j in range(max(0,i-2),min(n,i+3)):
                if j not in seen and abs(idx.center[i]-idx.center[j])<230:
                    local[j]+=w
                    seen.add(j)
    if not np.any(peaks):
        return scores
    bonus=peaks**1.05*(1+.45*local/peaks.max())+.08*local
    peak=max(1.,float(scores.max(initial=0)))
    return scores + strength*peak*bonus/bonus.max()


def phrase_prior(idx,plan,scores,weight):
    """Contiguous user wording only. Ignore names that simply repeat the title."""
    if weight<=0:
        return scores
    pieces=re.findall(r"[a-z]+(?:[- '’]+[a-z]+){1,8}",norm(plan.request.question))
    phrases=[v for v in pieces if len(v)>5 and not set(terms(v))<=idx.name]
    if not phrases:
        return scores
    raw=np.zeros(len(scores),dtype=np.float64)
    for i,t in enumerate(idx.clean):
        raw[i]=max((len(p)**.5 for p in phrases if p in t),default=0)
    return scores+weight*max(1.,scores.max(initial=0))*raw/max(1.,raw.max(initial=0))

