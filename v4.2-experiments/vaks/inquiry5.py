"""Opt-in, read-only judgement on a verified frozen project.

This never publishes into the fact store. The caller supplies the reader;
no model or background work is configured in the product. A packet has to
survive revalidation against the same Book, grant and current original.
"""
from dataclasses import dataclass

from .ai5 import _enabled
from .folio42 import catalogue
from .ideas42 import view_epoch
from .initiative42 import _line, NO_AUTHORITY
from .learning import hash_text, require
from .lens42 import Budget, fingerprint, judge, locate
from .revision42 import heads
from .session42 import events


@dataclass(frozen=True)
class Context:
    grant: object
    stamp: list
    signature: str
    epoch: int
    pages: tuple
    hints: tuple


@dataclass(frozen=True)
class Packet:
    context: Context
    question: str
    pages: tuple
    route: dict
    seal: str


def snapshot(b,grant,*,experimental=False):
    _enabled(experimental,grant)
    require(grant.purpose=='research','方法授权不能直接用于事实判断。')
    with b._access():
        b._project()
        cat = catalogue(b,grant)
        require(not cat.blocked,'项目仍有不可核条目，暂不作整体验证。')
        pages = tuple(s.page for s in cat.sheets if s.eligible)
        notes = heads(b,grant,events(b,grant))
        hints = tuple(h.row['proposal'] for h in notes.values() if h.readable and h.row['proposal']
                      and h.mark['inventory']==cat.token)
        return Context(grant,cat.stamp,cat.token,view_epoch(b),pages,hints)


def _check(b,ctx):
    require(snapshot(b,ctx.grant,experimental=True)==ctx,'来源、授权、父版或批次已变化。')


def search(b,ctx,question,read,*,guide='',budget=Budget(),allow_echo=False):
    require(type(ctx) is Context,'必须使用已授权的原件范围。')
    _check(b,ctx)
    pages,route = locate(read,ctx.pages,question,navigation=guide,budget=budget,
                         check=lambda:_check(b,ctx),allow_echo=allow_echo)
    require(all(p in ctx.pages for p in pages),'检索返回了目录外的原件。')
    return Packet(ctx,question,pages,route,
                  hash_text([ctx.signature,question,fingerprint(pages),route]))


def hint_text(notes):
    """Copy only fallible thoughts, preserving all conditions and disconfirmers."""
    chunks = []
    for n in notes:
        chunks.append('，'.join(_line(n[k],480) for k in ('topic','idea','scope','risk','check')))
    return _line('。'.join(chunks),2400) if chunks else ''


def decide(b,packet,read,*,history=False):
    require(type(packet) is Packet and type(history) is bool,'需要可核的原件包。')
    ctx = packet.context
    _check(b,ctx)
    require(packet.seal==hash_text([ctx.signature,packet.question,fingerprint(packet.pages),
                                    packet.route]) and all(p in ctx.pages for p in packet.pages)
            and packet.route['packet']==fingerprint(packet.pages),'原件包不一致。')
    result = judge(read,packet.pages,packet.question,history=hint_text(ctx.hints) if history else '',
                   check=lambda:_check(b,ctx))
    _check(b,ctx)
    return dict(**result,**NO_AUTHORITY)
