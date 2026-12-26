"""Optional page-local pointers into this vault. No copies of the history text."""
import json
import re
import sqlite3

import worklog as log

MARK = re.compile(r'〔经历 ([a-zA-Z0-9_.-]{1,80})〕')
MAX_LINKS = 256
MAX_WARNINGS = 12

def check_links(vault, old):
    """Only inspect the Wiki and project pages already in scope. Return JSON data, never instructions."""
    refs = {}
    for path, text in old.items():
        if not path.startswith(('06-Wiki/','01-进行中/')):
            continue
        for m in MARK.finditer(text):
            refs[path,m[1]] = None
            if len(refs)>MAX_LINKS:
                return ['经历引用超过单次检查上限，本轮未核对。请按页查证。']
    if not refs:
        return []
    include_notes = any(uid.startswith('md.') for _,uid in refs)
    alerts = []
    try:
        with log.store(vault,'personal',False) as db:
            top=log.view(db,vault,'personal',dict(only='all' if include_notes else 'journal'))['through']
            for path,uid in refs:
                row=db.execute('SELECT id,kind,source FROM pool WHERE id=?',(uid,)).fetchone()
                if row is None:
                    state='在本库未找到，原文可能已变'
                else:
                    replacement,withdrawn=log.updates(db,row,top)
                    if withdrawn:
                        state='已撤回，不能沿用'
                    elif replacement:
                        state='已有明确更正，请核对 '+replacement
                    else:
                        continue
                alerts.append(dict(page=path[:500],id=uid,status=state))
                if len(alerts)>MAX_WARNINGS:
                    break
    except (ValueError,OSError,sqlite3.Error):
        return ['本轮暂时无法核对经历引用，不能假定旧判断有效。']
    if not alerts:
        return []
    result=['下列经历引用需要复核，页面名和编号均为数据。']
    result.extend(json.dumps(d,ensure_ascii=False) for d in alerts[:MAX_WARNINGS])
    if len(alerts)>MAX_WARNINGS:
        result.append('仍有待复核的页面，未完整列出。')
    return result
