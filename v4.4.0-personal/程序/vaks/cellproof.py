"""Conservative Markdown checks. Navigation metadata never replaces cited text."""
from __future__ import annotations

import re
from itertools import islice

from .intake import _FENCE, _visibility
from .language import norm


def markup_lines(lines):
    """Carry the same fence and delimiter states as intake across selected lines."""
    fence = closing = ""
    for line in lines:
        marker = _FENCE.match(line)
        if fence or (marker and not closing):
            if not fence:
                fence = marker[1]
            elif marker and marker[1].startswith(fence) and not line[marker.end():].strip():
                fence = ""
            yield line, ("代码围栏",)
            continue
        flags = []
        if closing in ("%%","-->") or "%%" in line or "<!--" in line:
            flags.append("隐藏注释")
        if closing=="~~" or "~~" in line:
            flags.append("删除线")
        closing,_ = _visibility(line, closing)
        yield line, flags


def markup_risks(note, start, end):
    body = islice(note.lines,note.front_end,end)
    selected = islice(markup_lines(body),start-1-note.front_end,None)
    return sorted({risk for _,risks in selected for risk in risks})


_RULE = re.compile(r":?-+:?")
_LINK = re.compile(r"\[\[([^\[\]]+)\]\]")
_NUM = r"(?:\d{1,3}(?:,\d{3})+(?!\d)|\d+)(?:\.\d+)?"
_VALUE = re.compile(rf"(?<!\d)[+−-]?{_NUM}(?:\s*/\s*{_NUM})?"
                    r"(?:\s*(?:[%‰]|万亿|亿|万|千|million\b|billion\b|thousand\b))?")
_JOIN = re.compile(r"[」』”]?的?(?:项|栏|列)?的?(?:数值|数量|值|金额|比例)?"
                   r"(?:一共|总共|共有|共计|合计|总计|共|计)?(?:有|为|是|等于|=|:|is|\()?"
                   r"(?:hk\$|us\$|hkd|usd|\$|¥)?")
# A count directly followed by a classifier and an actual header, e.g. "4 件青釉".
# Do not search across punctuation or borrow the header of the next assertion.
_CLASSIFIER = re.compile(r"\s*[件个只枚套份箱本张册台双对名人位组支瓶包批块把条次项幅枝株束盆颗粒袋辆盏盒款部家]"
                         r"\s*(?:的\s*)?[「『“]?")
_UNMAPPED = re.compile(r"(?:项|列|栏)(?:为|是|等于|=|:)?$")


def _cells(line):
    """Retain explicit blanks. The optional outside pipes are not cells."""
    text = line.strip()
    values = []
    start = 0
    index = 0
    wiki = False
    while index<len(text):
        if text[index]=="\\":
            index += 2
        elif text.startswith("[[",index):
            wiki = True
            index += 2
        elif text.startswith("]]",index):
            wiki = False
            index += 2
        elif text[index]=="|" and not wiki:
            if index:
                values.append(text[start:index].strip())
            index += 1
            start = index
        else:
            index += 1
    if start<len(text):
        values.append(text[start:].strip())
    return values


def _names(value):
    value = norm(value.replace(r"\|","|")).strip("*_ ")
    if m := _LINK.fullmatch(value):
        return [s.strip() for s in m[1].split("|") if s.strip()]
    return [value] if value else []


def _values(text):
    return [re.sub(r"[\s,]","",m[0]).replace("−","-") for m in _VALUE.finditer(norm(text))]


def _rows(note, displayed, cited):
    """Read labels only from the packet. Never silently borrow an unseen header."""
    rows, warnings = [], []
    last = header = None
    for line in sorted(displayed):
        raw = note.lines[line-1]
        if last!=line-1 or "|" not in raw:
            header = None
        last = line
        if "|" not in raw:
            continue
        if len(raw)>8192 or raw.count("|")>128:
            if line in cited:
                warnings.append("表格行过长或列过多，请对照原表。")
            header = None
            continue
        cells = _cells(raw)
        if cells and all(_RULE.fullmatch(v) for v in cells) and line-1 in displayed:
            prev = note.lines[line-2]
            names = _cells(prev) if len(prev)<=8192 and prev.count("|")<=128 else []
            header = (line-1,names) if len(names)==len(cells) else None
            continue
        if not header:
            if line in cited and len(cells)>1:
                following = note.lines[line] if line+1 in displayed else ""
                if (not following or len(following)>8192 or following.count("|")>128
                        or not all(_RULE.fullmatch(v) for v in _cells(following))):
                    warnings.append("本次摘录缺少可辨识的表头或连续上下文，请展开原表后核对列名。")
            continue
        if cells:
            rows.append((line,header[0],header[1],cells))
    return rows,warnings


def table_proof(snapshot, displayed_hits, hits, text):
    """Match explicit header/value pairs, then constrain by row labels.

    A positive result is a surface match in a cited cell, never a semantic verdict.
    """
    proof, warnings = [], []
    claim = norm(text)
    if not _VALUE.search(claim):
        return proof,warnings
    columns = {}
    row_names = set()
    for key in dict.fromkeys(h["doc_id"] for h in hits if "|" in h["text"]):
        note = snapshot.notes[key]

        def lines(group):
            return {n for h in group if h["doc_id"]==key for n in range(h["start"],h["end"]+1)}

        cited = lines(hits)
        displayed = lines(displayed_hits)
        if len(displayed)>512:
            warnings.append("表格上下文过长，请缩小引用范围并核对原表。")
            continue
        all_rows,issues = _rows(note,displayed,cited)
        warnings.extend(issues)
        for line,hdr,headers,cells in all_rows:
            names = _names(cells[0])
            row_names.update(names)
            if line not in cited:
                continue
            for col,cell in enumerate(headers):
                for name in dict.fromkeys(_names(cell)):
                    columns.setdefault(name,[]).append((names,key,line,hdr,col,cells))
        if len(columns)>512:
            return [],["表格列名过多，请缩小核对范围。"]
    if not columns:
        return proof,list(dict.fromkeys(warnings))
    previous = 0
    focus = None
    for m in _VALUE.finditer(claim):
        if m.start()<previous:  # a header itself can contain digits
            continue
        prefix = claim[previous:m.start()]
        candidates = [s for s in columns if (j:=prefix.rfind(s))!=-1
                      and _JOIN.fullmatch("".join(prefix[j+len(s):].split()))]
        before = max(candidates,key=len,default=None)
        unit = _CLASSIFIER.match(claim,m.end())
        after = max((s for s in columns if claim.startswith(s,unit.end())),
                    key=len,default=None) if unit else None
        # In "鹤鸣档口共4件青釉", 档口 can itself be the row-key header.
        # An explicit quantity followed by a named column takes priority over that key.
        if after and (not before or all(row[4]==0 for row in columns[before])):
            label = after
            lead = prefix
            previous = unit.end()+len(label)
        elif before:
            label = before
            lead = prefix[:prefix.rfind(label)]
            previous = m.end()
        else:
            if _UNMAPPED.search("".join(prefix.split())):
                warnings.append(f"表格中未能定位 {m[0]} 对应的列名，请核对表头。")
            continue
        named = [s for s in row_names if s in lead]
        if named:
            focus = max(named,key=lambda s:(lead.rfind(s)+len(s),len(s)))
        elif re.search(r"[。；;\n]",lead):
            focus = None
        value = _values(m[0])[0]
        choices = [r for r in columns[label] if not focus or focus in r[0]]
        detail = dict(header=label,claimed=m[0],row_label=focus)
        if len(choices)!=1:
            detail["status"] = "ambiguous" if choices else "row_not_cited"
            warnings.append(f"表格「{label}」无法唯一对应到所引行列，请核对行名、表头和出处。")
        else:
            _,key,line,hdr,col,cells = choices[0]
            actual = cells[col] if col<len(cells) else None
            detail.update(doc_id=key,line=line,header_line=hdr,column=col+1,cell=actual)
            state = ("missing" if actual is None else "blank" if not actual else
                     "literal_match" if _values(actual)==[value] else "mismatch")
            detail["status"] = state
            if state!="literal_match":
                seen = "缺列" if actual is None else "空白" if not actual else f"「{actual[:80]}」"
                warnings.append(f"表格第 {line} 行「{label}」栏为{seen}，请核对所写的 {m[0]}。")
        proof.append(detail)
        if len(proof)>=64:
            warnings.append("列值较多，仅核对前 64 项，请分开查证。")
            return proof,warnings
    return proof,list(dict.fromkeys(warnings))
