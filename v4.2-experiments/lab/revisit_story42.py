"""Fictional continuation. First writer only saw the one line in scene 18."""
from lab.discovery_cases42 import SOLO, load, sandbox
from vaks.discovery42 import discover
from vaks.notebook import Book
from vaks.revisit42 import revisit
from vaks.workspace import Workspace

STEPS = (
    ('garden', '园艺社本周六在河边练习种植，另备两把小铲子。'),
    ('supply', '纸艺课任课老师发出课前清单，全班每位学员自备两张方纸，每张边长二十厘米。'),
    ('exception', '纸艺课老师另行说明，体验组用教室提供的纸，不用自行准备，其他学员仍按清单。'),
)


def follow(writer, read):
    """Run the real staged workflow. The same question is revisited each time."""
    with sandbox(domain='见闻') as s:
        rev = load(s, SOLO['18'])
        with Workspace.open(s.run, semantic='off') as ws:
            previous = discover(Book(ws,s.domain), rev, writer)
        results = []
        for name,text in STEPS:
            s.put(name,text)
            s.sync()
            with Workspace.open(s.run, semantic='off') as ws:
                results.append(revisit(Book(ws,s.domain), previous, 0, read))
        s.remove('supply')
        s.sync()
        with Workspace.open(s.run, semantic='off') as ws:
            results.append(revisit(Book(ws,s.domain), previous, 0, read))
        return results
