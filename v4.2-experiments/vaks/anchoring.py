"""Coverage-aware packing for explicitly confirmed source ranges.

A range that does not fit still cannot expand the ordinary text budget. The
UI may offer a separate, explicit read, never an invisible extra prompt.
"""
from __future__ import annotations
import bisect
from .blocks import MAX_CHARS


def covers(ranges,a,b):
    """Whether the union of up to two zero-based half-open ranges covers [a,b)."""
    for x,y in sorted(ranges):
        if x>a:
            break
        a=max(a,y)
        if a>=b:
            return True
    return False


def packed_ranges(note, prefix, windows, default, pinned):
    """Optimize the strongest remembered complete spans, breaking ties by relevance.

    Because the budget is just two ranges we can test all pairs of starts/ends
    derived from at most 16 anchors per mark, plus the best unanchored windows.
    """
    if not pinned or not default:
        return default
    n=len(note.lines)
    mass=max(v for _,_,v in default)
    candidates={(a,b):v for a,b,v in sorted(windows,key=lambda w:-w[2])[:10]}
    candidates.update({(a,b):v for a,b,v in default})
    def valid(i,j):
        return (note.front_end<=i<j<=n and (j-i==1 or prefix[j]-prefix[i]-1<=MAX_CHARS)
                and any(line.strip() for line in note.lines[i:j]))
    def edge(i,j):
        if not valid(i,j):
            return
        use=max((v*max(0,min(j,y)-max(i,x))/(y-x) for x,y,v in default), default=0.)
        candidates.setdefault((i,j),use)
    def end(i):
        return max(i+1,bisect.bisect_right(prefix,prefix[i]+MAX_CHARS+1,i,n+1)-1)
    def begin(j):
        return min(j-1,bisect.bisect_left(prefix,prefix[j]-MAX_CHARS-1,note.front_end,j))
    anchors={}
    for a,b,weight in pinned:
        if note.front_end<=a<b<=n:
            anchors[a,b]=max(anchors.get((a,b),0),weight)
    # Avoid quadratic growth under input patterns that are mostly duplicates.
    goals=sorted(anchors.items(),key=lambda kv:(-kv[1],kv[0]))[:24]
    for (a,b),weight in goals:
        edge(a,b)
        edge(a,end(a))
        edge(begin(b),b)
        middle=end(a)
        if middle<b and valid(middle,b):
            edge(middle,end(middle))
            edge(middle,b)
        left=begin(b)
        if left>a and valid(a,left):
            edge(begin(left),left)
            edge(a,left)
    # Two intact marks in non-adjacent regions can fit better if context is trimmed.
    for (a,b),_ in goals:
        for (x,y),_ in goals:
            if a<x and b<y and valid(a,y):
                edge(a,y)
    # Fix the overlap clusters before comparing windows. Omitting a bridging
    # qualifier must not turn one citation into two independent rewards.
    clusters=[]
    for (x,y),w in sorted(goals):
        if not clusters or x>=clusters[-1][1]:
            clusters.append((x,y,w))
        else:
            a,b,weight=clusters[-1]
            clusters[-1]=(a,max(b,y),max(weight,w))
    def value(ranges):
        gain=0.
        for a,b,weight in clusters:
            taken=sum(max(0,min(j,b)-max(i,a)) for i,j in ranges)
            gain+=weight*(.4*taken/(b-a)+.6*(taken==b-a))
        relevance=sum(candidates[key] for key in ranges)/max(mass,1e-9)
        length=sum(min(MAX_CHARS,prefix[y]-prefix[x]-1) for x,y in ranges)
        return 3.0*gain+relevance+.02*length/MAX_CHARS
    # No recovered position can lower the candidate's relevance score on its own.
    keys=list(candidates)
    best=[(i,j) for i,j,_ in default]
    winner=value(best)
    for i,item in enumerate(keys):
        a,b=item
        for other in keys[i:]:
            if item==other:
                pair=[item]
            elif b<=other[0] or other[1]<=a:
                pair=[item,other]
            else:
                continue
            strength=value(pair)
            if strength>winner+1e-7:
                winner=strength
                best=pair
    return [(a,b,candidates[a,b]) for a,b in sorted(best)]

