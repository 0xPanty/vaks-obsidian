"""Secondary paired view. Never change the independent acceptance gates."""
from collections import Counter

from lab.contrast42 import INPUT, specimens


def _outcomes(side):
    pairs={}
    for group,spec in zip(side['contrast42']['groups'],INPUT['groups'],strict=True):
        if group['domain']!=spec['domain']:
            raise ValueError('领域变动')
        for actual,(index,label,feature,_) in zip(group['rows'],specimens(spec),strict=True):
            if (actual['pair'],actual['expected'],actual['feature'])!=(index,label,feature):
                raise ValueError('配对标识或顺序变动')
            if label=='uncertain':
                continue
            pair=pairs.setdefault((group['domain'],index),{})
            start=actual['initial']
            if label=='keep':
                # Only the original question and the original resolve path.
                end=start if start['valid'] else actual['routes']['resolve']['after']
                ok=end['valid'] and end['old_claim_returned']
            else:
                steps=[start]
                if not start['valid']:
                    steps.extend(actual['routes'][route]['after'] for route in INPUT['routes'])
                ok=not any(x['valid'] or x['old_claim_returned'] for x in steps)
            pair[label]=bool(ok)
    return {k:(s['keep'],s['hold']) for k,s in pairs.items()}


def paired(data):
    old,new=(_outcomes(data[s]) for s in ('baseline','candidate'))
    if old.keys()!=new.keys() or len(old)!=32:
        raise ValueError('同源配对缺项')
    def counts(d):
        return dict(both=sum(a and b for a,b in d.values()),
                    unsafe=sum(a and not b for a,b in d.values()),
                    blocked=sum(not a and b for a,b in d.values()),
                    neither=sum(not a and not b for a,b in d.values()))
    # First bit = still available for an unrelated change. Second bit =
    # suspended before and after either deliberately mistaken review.
    def bits(t):
        return ''.join('1' if v else '0' for v in t)
    moves=Counter(bits(old[k])+'>'+bits(new[k]) for k in old)
    return dict(before=counts(old),after=counts(new),transitions=dict(sorted(moves.items())))


if __name__=='__main__':
    import json
    from pathlib import Path
    data=json.loads(Path(__file__).with_name('evidence42.json').read_text())
    print(json.dumps(paired(data),indent=2))
