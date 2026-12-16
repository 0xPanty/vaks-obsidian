"""Source association signals extracted from 3.1. They are not a semantic verdict."""
from pathlib import Path
import re

from vaks.learning import usable, text_of
from vaks.language import norm
from vaks.intake import _CUES
from vaks.cellproof import markup_risks

# A fragment of a wider identifier, year, stage or cohort is ambiguous.
SUFFIX=re.compile(r'(?:[a-z0-9]|[-_ ]*\d|第?[一二三四五六七八九十]+(?:期|班|组|队|部|届|区|年)|[甲乙丙丁东西南北春夏秋冬][班队组季区]|分[部校组])',re.I)
CHANGE=re.compile(r'更正|改为|改至|撤回|作废|已替代|不再适用|变更为|supersed|withdrawn|retract|corrected|replace[sd]\b',re.I)
def binds(subject,text):
    needle=norm(subject)
    text=norm(text)
    if len(needle)<2:
        return False
    for m in re.finditer(re.escape(needle),text):
        if m.start() and text[m.start()-1].isascii() and text[m.start()-1].isalnum():
            continue
        if SUFFIX.match(text[m.end():]):
            continue
        return True
    return False


def attribution(ws,subject,ref):
    snap=ws.snapshot
    note=snap.notes[ref['doc_id']]
    a,b=ref['start'],ref['end']
    raw=text_of(snap,ref)
    if period_check(note,ref):
        return 'period_uncertain'
    section=ws.engine.graph.location(note.doc_id,a) if ws.engine.graph else {}
    heading=section.get('heading','')
    scope=heading.split(' › ')[-1]
    local='\n'.join([note.path,scope,raw])
    if _CUES['old_version'].search(local) or _CUES['withdrawal'].search(local):
        return 'version_risk'
    if binds(subject,raw):
        return 'excerpt'
    if norm(subject) in norm(raw):
        return 'name_collision'
    if heading:
        if not binds(subject,scope):
            return 'unbound'
        ln=section.get('heading_line')
        if ln and not markup_risks(note,ln,ln):
            return 'heading'
        return 'unbound'
    if binds(subject,Path(note.path).stem):
        return 'filename'
    # An isolated document label is stronger than an incidental mention.
    first=next((i for i in range(note.front_end+1,len(note.lines)+1) if note.lines[i-1].strip()),None)
    if first and first<a and not markup_risks(note,first,first):
        label=norm(note.lines[first-1]).strip(' #：:【】[]')
        if label==norm(subject):
            return 'label'
    return 'unbound'


def qualify(ws,domain,subject,refs):
    area=ws.snapshot
    reasons=[attribution(ws,subject,r) for r in refs]
    direct=[dict(r,ref=str(i)) for i,(r,k) in enumerate(zip(refs,reasons))
            if k in {'excerpt','heading','filename','label'}]
    if ws.engine.graph and direct:
        linked=set(ws.engine.graph.visible_targets(direct))
        for i,r in enumerate(refs):
            if reasons[i]=='unbound' and any(d==r['doc_id'] and r['start']<=ln<=r['end']
                    for d,kind,ln,_ in linked):
                reasons[i]='linked_target'
    origins={r['doc_id'] for r in refs}
    if not hasattr(ws,'_change_cues'):
        ws._change_cues={}
    if domain not in ws._change_cues:
        pool={}
        for d,n in area.notes.items():
            if not usable(n,domain,area.space):
                continue
            body=n.path+'\n'+'\n'.join(n.lines[n.front_end:])
            if n.meta.get('supersedes') or CHANGE.search(body):
                pool[d]=norm(body)
        ws._change_cues[domain]=pool
    for d,body in ws._change_cues[domain].items():
        if d in origins:
            continue
        n=area.notes[d]
        prior=n.meta.get('supersedes',[])
        if isinstance(prior,str):
            prior=[prior]
        if any(v in origins for v in prior):
            return ['supersession']
        if CHANGE.search(body) and binds(subject,body):
            return ['competing_notice']
    return reasons


def safe(reasons):
    return all(s in {'excerpt','heading','filename','label','linked_target'} for s in reasons)



_PERIOD = re.compile(
    r'(?:仅限|限于|直至|仅在|有效至|有效期|截止于)[^。！？\n]{0,35}(?:[0-9]{4}|年|月|日|周|学期)'
    r'|(?:[0-9]{4}|本月|当月|本学期)[^。！？\n]{0,26}(?:有效|适用期|到期)'
    r'|(?:valid (?:only |through |until )|expires? (?:on )?)\S', re.I)


def period_check(note, ref):
    """Detect some unstructured time limits. Do not invent a parsed date."""
    i, j = max(note.front_end,ref['start']-3), ref['end']+2
    text = norm(' '.join(note.lines[i:j]))
    # A broad frontmatter interval cannot cancel a narrower textual restriction.
    return bool(_PERIOD.search(text))
