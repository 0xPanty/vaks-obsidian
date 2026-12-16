"""Optional structural context and complementary evidence under fixed budgets."""
from __future__ import annotations
import math
import re
import numpy as np
from .blocks import MAX_CHARS, HEADER
from .language import query_terms

_BULLET = re.compile(r"^\s*(?:[-+*•‣▪➢◦]|\d+[.)、]|[（(]\w+[）)])\s*")
_HEADER = re.compile(r"^[^|]{1,100}[:：]$")


def structural(scores,idx,note,weight):
    """Weak neighboring support. Never split or add source rows to the budget."""
    if not weight or not len(scores):
        return scores
    out=scores.copy()
    for i,s in enumerate(idx.clean):
        if not s or scores[i]<=0:
            continue
        if _BULLET.match(s):
            for j in range(i-1,max(-1,i-7),-1):
                if not idx.clean[j]:
                    continue
                if _BULLET.match(idx.clean[j]):
                    continue
                if len(idx.clean[j])<=180 or idx.head[j]:
                    out[j]=max(out[j],weight*scores[i])
                break
        if idx.head[i] and i+1<len(out):
            out[i+1]+=weight*scores[i]
        if i>0 and (idx.timed[i-1] or _HEADER.match(idx.clean[i-1])):
            out[i-1]=max(out[i-1],weight*scores[i])
        if i>1 and not idx.clean[i-1] and idx.timed[i-2]:
            out[i-2]=max(out[i-2],weight*scores[i])
    return out


def second_for_gaps(plan,idx,idf,available,chosen,strength):
    """Keep the first window exactly fixed. Reward only *new* facet support in the second."""
    if not strength or not chosen or len(plan.facets)<2:
        return chosen
    first=chosen[0]
    pool=[v for v in available if v[1]<=first[0] or v[0]>=first[1]]
    if not pool:
        return chosen
    # Only a matching, disjoint window is eligible. Keep numeric and negation variants.
    pool=sorted(pool,key=lambda w:-w[2])[:100]
    groups=[query_terms(t) for t in plan.facets]
    support=[]
    starts=np.array([v[0] for v in [first,*pool]])
    ends=np.array([v[1] for v in [first,*pool]])
    for group in groups:
        cover=np.zeros(len(starts))
        for word,scale in group.items():
            post=idx.post.get(word)
            if not post or word.startswith(":"):
                continue
            positions=np.array([i for i,_ in post])
            found=np.searchsorted(positions,ends)>np.searchsorted(positions,starts)
            weight=scale*(.35 if word in idx.path else 1.)*max(.2,idf(word))**.80
            cover+=weight*found
        if cover.max(initial=0)>0:
            support.append(cover/cover.max())
    if not support:
        return chosen
    match=np.vstack(support)
    gain=np.maximum(0,match[:,1:]-match[:,0:1]).sum(axis=0)/math.sqrt(len(support))
    raw=np.array([v[2] for v in pool])
    mixed=raw+strength*gain*raw.max()
    return [first,pool[int(np.argmax(mixed))]]

