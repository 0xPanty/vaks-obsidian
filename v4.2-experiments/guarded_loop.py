"""Pilot 3.1. Subject, version and scope checks on top of the sealed 3.0 pilot."""
from __future__ import annotations
import argparse
from pathlib import Path
import json
import re
import sqlite3
import sys

from vaks.common import DEFAULT_RUN,canonical
from vaks.learning import Journal as BaseJournal, sources, require, usable, live_index, text_of
from vaks.language import norm
from vaks.intake import _CUES
from vaks.loop import Loop as BaseLoop
from vaks.workspace import Workspace
from vaks.cellproof import markup_risks

# Compatibility only for old tests. V4 uses Session.
from vaks.attribution import qualify, safe


class Journal(BaseJournal):
    def learn(self,a):
        refs=sources(self.snap,a['domain'],a['sources'])
        why=qualify(self.ws,a['domain'],a['subject'],refs)
        if not safe(why):
            a={**a,'outcome':'candidate'}
        r=super().learn(a)
        r['association']=why
        return r

    def status(self,c,version,scope):
        st=super().status(c,version,scope)
        if st=='active' and not safe(qualify(self.ws,c['domain'],c['subject'],c['sources'])):
            return 'needs_review'
        return st


class Loop(BaseLoop):
    def __init__(self,ws,bank='pilot',write=False):
        self.ws=ws
        self.journal=Journal(ws,'gate-'+bank,write)
        self.packets={}

    def ask(self,a):
        r=super().ask(a)
        r['engine']='3.1-pilot'
        m=r['memory']
        if m['state']=='applied':
            used=[h for h in r['hits'] if h['origin'] in ('path','method')]
            why=qualify(self.ws,a['domain'],a['subject'],used)
            if not safe(why):
                r=super().ask({**a,'strategy':'off'})
                r.update(engine='3.1-pilot',memory={'state':'needs_review','association':why})
                r['warnings'].append('不能确认所有引文的对象或版本，未采用经验。')
            else:
                r['memory']['association']=why
        return r


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--run',type=Path,default=DEFAULT_RUN)
    p.add_argument('--bank',default='pilot')
    p.add_argument('--write',action='store_true')
    p.add_argument('--semantic',default='off',choices=('off','auto','required'))
    args=p.parse_args()
    with Workspace.open(args.run,semantic=args.semantic,read_only=True) as ws:
        app=Loop(ws,args.bank,args.write)
        try:
            for line in sys.stdin:
                try:
                    require(len(line.encode())<=1048576,'请求过长')
                    r=app.invoke(json.loads(line))
                except (KeyError,TypeError,AttributeError,ValueError,sqlite3.Error,OSError,RecursionError) as e:
                    r=dict(ok=False,error=str(e))
                print(canonical(r),flush=True)
        finally:
            app.close()


if __name__=='__main__':
    main()
