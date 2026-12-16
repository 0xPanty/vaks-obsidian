"""Pick at most two independent windows in a document. Return unedited whole lines."""
from __future__ import annotations
import bisect
import math
import re
from collections import Counter, defaultdict, OrderedDict

import numpy as np

from .blocks import HEADER, MAX_CHARS, TIMECODE, search_text
from .language import terms
from .vault import Note
from .planning import Plan
from .context import second_for_gaps, structural

MARKERS = tuple((re.compile(q),re.compile(a,re.I)) for q,a in [
    (r"数[量字]|多少|哪一|具体|多久|时刻|时间|几[分天时号码成年点页章]|日期|时段|比例|占几|百分之|比重|房间|哪[间天页]|上限|期限",
     r"(?<![0-9])\d{1,4}(?:[:/.-]\d+|[%％]| ?[月日年月分钟秒点项天课人节页章次])|[A-Z]\d{3}|第.{1,5}[节页章项]"),
    (r"有没有|是否|缺|能不能|确认|没[有写]|到底|当时|最后|进度|现在|核实|不[能是]|可靠",
     r"缺少|未知|未能|未提供|不代表|没有|仍需|无法|已确认|核验|尚未|未.{0,3}确认|仅|待核|已完成|仍待|不能| supersede|pending|confirm|absent"),
    (r"分别|各自|区别|列出|解释|定义|什么|怎样|哪些|几个|哪两个",
     r"(\*\*|：|\||^[ *\-\d.]+ )"),
    (r"例外|不包括|包括|算不算|限制|除外|算吗|条件",
     r"except|exclud|includ|unless|except|exempt|only|if |但|除外|不计|包括|除非"),
])


class LineIndex:
    def __init__(self, note:Note):
        lines = note.lines
        self.clean = [search_text(t).casefold() for t in lines]
        self.head = [bool(HEADER.match(t)) for t in self.clean]
        self.timed = [bool(TIMECODE.search(t)) for t in lines]
        self.path = set(terms(note.path))
        self.name = set(terms(note.path.rsplit("/",1)[-1]))
        self.post = defaultdict(list)
        self.start = [0]
        self.weight = []
        for i,s in enumerate(self.clean):
            if i >= note.front_end:
                for token,count in Counter(terms(s)).items():
                    self.post[token].append((i,1+.38*math.log(min(count,5))))
            self.start.append(self.start[-1]+len(lines[i])+1)
            self.weight.append(max(1,min(200,len(s))))
        self.center = [(x+y)/2 for x,y in zip(self.start,self.start[1:])]

    def line_scores(self,plan:Plan,idf):
        n=len(self.clean)
        scores=np.zeros(n,dtype=np.float64)
        for key,weight in plan.tokens.items():
            hits=self.post.get(key)
            if not hits:
                continue
            if key in self.name:
                weight*=.39
            elif key in self.path:
                weight*=.80
            if re.fullmatch(r"(prg)?\d{4}",key):
                weight*=.38
            weight*=(.4+idf(key))**.65*(.7+math.log((n+5)/(len(hits)+1)))**.8
            for i,value in hits:
                scores[i]+=weight*value
        targets=[a for q,a in MARKERS if q.search(plan.norm)]
        scale=max(.001,scores.max(initial=0))
        for i,t in enumerate(self.clean):
            if self.head[i]:
                scores[i]*=.32
            elif t:
                scores[i]+=min(.47,.19*sum(bool(p.search(t)) for p in targets))*min(scale,7.5)
            if "last verified" in t and plan.mode!="current":
                scores[i]*=.74
            if t:
                scores[i]=scores[i]**1.27/(1+.0015*max(0,len(t)-140))
        return scores


def candidates(note: Note, idx: LineIndex, scores, pinned, max_chars=MAX_CHARS):
    """Linear-size set of maximal whole-line intervals plus exact pinned positions."""
    n=len(note.lines)
    z=np.zeros(1,dtype=np.float64)
    sums=np.concatenate((z,np.cumsum(scores)))
    moments=np.concatenate((z,np.cumsum(scores*idx.center)))
    prefix=idx.start
    found={}
    # Compute one maximal end per left boundary. Explicit anchors also work for narrow tables.
    def add(i,j):
        if i>=j or (j-i>1 and prefix[j]-prefix[i]-1>max_chars):
            return
        while j>i+1 and not note.lines[j-1].strip():
            j-=1
        if i<note.front_end or not note.lines[i].strip() or (i,j) in found:
            return
        value=sums[j]-sums[i]
        if value<1e-6:
            return
        mass_center=(moments[j]-moments[i])/value
        offset=abs(mass_center-(prefix[j]+prefix[i])/2)/max(1,prefix[j]-prefix[i])
        raw=value*(1-.37*offset)
        if i>0 and idx.timed[i-1] and not idx.timed[i]:
            raw*=.89
        if pinned:
            exact=max((w for a,b,w in pinned if i<=a and j>=b),default=0.)
            if exact:
                raw+=exact
        found[i,j]=raw
    for i in range(note.front_end,n):
        if not note.lines[i].strip():
            continue
        j=max(i+1,bisect.bisect_right(prefix,prefix[i]+max_chars+1,i,n+1)-1)
        add(i,j)
    for i,j,w in pinned:
        add(i,j)
    return [(i,j,v) for (i,j),v in found.items()]


def best_pair(windows, *, paired=False):
    if not windows:
        return []
    if not paired:
        first=max(windows,key=lambda v:v[2])
        second=max((v for v in windows if v[1]<=first[0] or v[0]>=first[1]),
                   key=lambda v:v[2],default=None)
        return [first]+([second] if second else [])
    # Exact weighted interval selection for a pair. Never force a weak second passage.
    order=sorted(windows,key=lambda v:v[1])
    ends=[v[1] for v in order]
    left=[]
    winner=None
    for w in order:
        if winner is None or w[2]>winner[2]:
            winner=w
        left.append(winner)
    best=[winner]
    price=winner[2]
    for right in windows:
        k=bisect.bisect_right(ends,right[0])-1
        if k<0:
            continue
        l=left[k]
        value=max(l[2],right[2])+.70*min(l[2],right[2])
        if value>price:
            price=value
            best=sorted([l,right],key=lambda w:-w[2])
    return best


class Selector:
    def __init__(self,cache_size=16):
        self._cache=OrderedDict()
        self.cache_size=cache_size

    def get(self,note):
        key=(note.doc_id,note.sha,note.path)
        row=self._cache.pop(key,None)
        if row is None:
            row=LineIndex(note)
        self._cache[key]=row
        if len(self._cache)>self.cache_size:
            self._cache.popitem(last=False)
        return row

    def choose(self,note,plan,idf,local_hits,feedback_anchors,*,context=.32,paired=False,structure=0.,complement=0.,focus=0.,phrase=0.,reading=(0.,0.,0.)):
        idx=self.get(note)
        scores=structural(idx.line_scores(plan,idf),idx,note,structure)
        # Distribute each relevant passage's mass over its exact source lines. This
        # can guide cross-language lookup even when the raw strings share no terms.
        priors=np.zeros(len(scores),dtype=np.float64)
        top=max((s for p,s in local_hits),default=0.)
        if top>0 and context>0:
            lengths=np.asarray(idx.weight,dtype=np.float64)
            for p,s in local_hits[:12]:
                if s<=0:
                    continue
                where=slice(p.start-1,p.end)
                weights=lengths[where]
                candidate=(s/top)**3*weights/max(1,weights.sum())
                priors[where]=np.maximum(priors[where],candidate)
        scale=max(1.,float(scores.max(initial=0)))
        if priors.any():
            scores+=priors*context*scale*3.0
        if focus or phrase:
            from .matching import focus as align, phrase_prior
            scores=phrase_prior(idx,plan,align(idx,plan,idf,scores,focus),phrase)
            scale=max(1.,float(scores.max(initial=0)))
        key_weight,edges,adjacent=reading
        if any(reading) and not feedback_anchors:
            from .reading import emphasis
            scores=emphasis(note,idx,plan,idf,scores,key_weight)
        pinned=[]
        if feedback_anchors:
            # One affirmative or negative signal per line. Overlapping references
            # and duplicate imports must not amplify the same feedback.
            boost=np.zeros_like(scores)
            penalty=np.zeros_like(scores)
            for a,score,kind in feedback_anchors:
                x,y=a["start"]-1,a["end"]
                if kind=="avoid":
                    penalty[x:y]=np.maximum(penalty[x:y],.34*score)
                else:
                    value=3.3*math.sqrt(max(0.,score))*scale
                    boost[x:y]=np.maximum(boost[x:y],value/max(1,y-x))
                    pinned.append((x,y,value))
            scores=(scores+boost)*(1-penalty)
        available=candidates(note,idx,scores,pinned)
        if edges and not feedback_anchors:
            from .reading import adjust
            available=adjust(note,idx,available,edges)
        chosen=best_pair(available,paired=paired)
        if adjacent and not feedback_anchors:
            from .reading import neighbors
            chosen=neighbors(idx,available,chosen,adjacent)
        chosen=second_for_gaps(plan,idx,idf,available,chosen,complement)
        # A trailing short relevant paragraph can fit in the leftover space.
        if len(chosen)==1 and chosen[0][0]>note.front_end:
            i,j,_=chosen[0]
            a=bisect.bisect_left(idx.start,idx.start[i]-MAX_CHARS-1,note.front_end,i)
            while a<i and not note.lines[a].strip():
                a+=1
            value=float(scores[a:i].sum())
            if a<i and value>.001 and idx.start[i]-idx.start[a]-1<=MAX_CHARS:
                chosen.append((a,i,value))
        if not chosen:
            for p,s in local_hits:
                if not any(p.start<=end and p.end>begin for begin,end,_ in chosen):
                    chosen.append((p.start-1,p.end,s))
                    if len(chosen)>=2:
                        break
        if pinned:
            from .anchoring import packed_ranges
            marks=[(a["start"]-1,a["end"],math.sqrt(max(0.,s))) for a,s,kind in feedback_anchors if kind=="prefer"]
            chosen=packed_ranges(note,idx.start,available,chosen,marks)
        return chosen

