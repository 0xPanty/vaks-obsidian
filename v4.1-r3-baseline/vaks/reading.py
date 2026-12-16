"""Experimental line selection for long sources. No new facts or answer-dependent rules."""
from __future__ import annotations
import re
from math import log
import numpy as np

from .language import terms
from .blocks import FENCE,MAX_CHARS

LOW=frozenset(terms("""question answer help find class example school slides outline source please
    october september january february march april may june july august november december
    english translation teacher read say words part read learn material file first class previous example original
    speaking meaning see his minute same text want also start today week transcript time know phrase second third fourth
    course group program lecture chapter related discuss report project paper week team notes exactly say transcript
    complete point main entire whole time help content written copy point tell provide possible hear example back sentence
    老师 讲义 录音 回听 转录 机器 钉钉 原文 课件 报告 课上 时间 分钟 逐字 原话 英文 讲过 具体 分别
    说明 第一 第二 课上 文件 提到 帮忙 学期 课程 哪一 哪个 哪里 上课 第一 说的 哪段 资料 怎样 解释"""))
_LIST=re.compile(r"^(?:\(?[a-z0-9]+[.)、]\s|[•■●▪►-]\s+)")
_MARK=re.compile(r"^\s*(?:#|(?:[_*-] *){3,})")
_BREAK=re.compile(r"""[。;；!！?？.]["”’）)]?\s*$""")


def emphasis(note,idx,plan,idf,base,strength,*,noise=.15):
    """Within-source evidence is often distinct from the words used to identify a file."""
    n=len(base)
    if n<12 or not strength:
        return base
    peaks=np.zeros(n)
    timed=sum(idx.timed)>=4
    scores=base.copy()
    for k,q in plan.tokens.items():
        if k.startswith(":") or k.isdigit() or k in LOW or k not in idx.post:
            continue
        locs=idx.post[k]
        weight=((.6+idf(k))**.67*(.7+log((n+2)/(len(locs)+1)))**1.0)
        if k in idx.path:
            weight*=.11
        if len(k)>=4 and k.isascii():
            weight*=1.12
        elif len(k)==1:
            weight*=.10
        weight*=q
        for i,tf in locs:
            peaks[i]+=weight*(1+.15*(tf-1))
    if peaks.max(initial=0.)<=0:
        return base
    hot=peaks**1.55
    peak=max(1.,float(scores.max(initial=0)))
    if timed:
        first=idx.timed.index(True)
        hot[:first]*=noise
        scores[:first]*=noise
        for i,flag in enumerate(idx.timed):
            if flag and i+2<n and len(idx.clean[i])<=64 and not idx.clean[i+1]:
                hot[i]*=.5
                scores[i]*=.25
    elif n>=60:
        for i,text in enumerate(idx.clean[:min(24,n//8)]):
            if ('/' in text or '文件' in text or 'https:' in text or idx.head[i]):
                hot[i]*=.2
                scores[i]*=.2
    return scores+strength*peak*hot/max(1.,hot.max(initial=0.))


def adjust(note,idx,available,weight):
    if not weight or len(note.lines)<15:
        return available
    n=len(note.lines)
    timed=sum(idx.timed)>=4
    flags=np.zeros(n)
    tails=np.zeros(n)
    for i,t in enumerate(idx.clean):
        if not t:
            continue
        if timed:
            flags[i]=1. if idx.timed[i] else -.8
            nxt=i+1
            while nxt<n and not idx.clean[nxt]:
                nxt+=1
            tails[i]=.7 if nxt==n or idx.timed[nxt] else -.9
        else:
            before=idx.clean[i-1] if i else ""
            after=idx.clean[i+1] if i+1<n else ""
            flags[i]=.65 if not before or _LIST.search(t) or _MARK.search(t) else .20 if _BREAK.search(before) else -.15
            tails[i]=.65 if not after or _MARK.search(after) or _LIST.search(after) else .32 if _BREAK.search(t) else -.17
            if FENCE.match(t):
                flags[i]=tails[i]=.15
    return [(a,b,w*max(.15,1.+weight*(flags[a]+tails[b-1]))) for a,b,w in available]


def neighbors(idx,available,selected,weight):
    if not weight or not selected:
        return selected
    x,y,v=selected[0]
    baseline=selected[1][2] if len(selected)>1 else 0
    def score(a,b,w):
        gap=(idx.start[a]-idx.start[y]) if a>=y else (idx.start[x]-idx.start[b])
        if gap>72:
            return w
        return w + weight*(.26*v+.74*w)*max(0.,1-gap/73)
    others=[(a,b,w) for a,b,w in available if b<=x or a>=y]
    if not others:
        return selected
    best=max(others,key=lambda r:score(*r))
    return [selected[0],best] if score(*best)>baseline else selected

