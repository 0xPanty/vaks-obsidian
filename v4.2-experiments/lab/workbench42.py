"""Self-contained evidence replay and an optional short-lived loopback exercise."""
from __future__ import annotations

import argparse
import json
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import secrets
import sys
import time
import webbrowser

from .experience42 import snapshot, experiment
from vaks.common import atomic_write, canonical

ROOT=Path(__file__).resolve().parents[1]
REPORT=ROOT/'打开验收.html'
TEMPLATE=Path(__file__).with_suffix('.html')


def approval_times():
    """Rebuild the published medians from the same 224 observations offline."""
    from statistics import median
    from math import isfinite
    from .verify_precision42 import ENGINES
    report=(ROOT/'docs/第五轮复核计时.md').read_text()
    raw={}
    for line in report.splitlines():
        if not line.startswith(('| 同批，整句 |','| 有前一批，简写 |')):
            continue
        name,count,batch,release,times=map(str.strip,line.strip('|').split('|'))
        key=(name,int(count))
        if release not in ('R4','R5'):
            if key in raw:
                raise ValueError('计时汇总重复')
            raw[key]=dict(summary=[float(batch),float(release),float(times)],batches={})
            continue
        series=raw[key]['batches']
        k=(int(batch),release)
        sample=list(map(float,times.split('、')))
        if k in series or len(sample)!=7 or not all(isfinite(x) and x>0 for x in sample):
            raise ValueError('单批预览计时重复或缺项')
        series[k]=sample
    expected=[(name,n) for name in ('同批，整句','有前一批，简写') for n in (0,100,336,1000)]
    if list(raw)!=expected or any(ENGINES[n][0] not in report for n in ('R4','R5')):
        raise ValueError('预览时延实验来源不符')
    output=[]
    for (label,count),record in raw.items():
        series=record['batches']
        old,new=[round(median(series[1,tag]+series[2,tag]),3) for tag in ('R4','R5')]
        if len(series)!=4 or record['summary']!=[old,new,round(new-old,3)]:
            raise ValueError('预览时延汇总与原始记录不符')
        output.append(dict(label=label,count=count,old=old,new=new))
    return output


def measurements():
    """Separate observed risks, usability and cost from the interactive demo."""
    from .evidence42 import engine_hash,query_hash,harness
    raw=json.loads((ROOT/'lab/evidence42.json').read_text())
    from .extra42 import verify
    from .paired42 import paired
    extra=json.loads((ROOT/'lab/extra42.json').read_text())
    verify(extra)
    def supplemental(label):
        v=extra['series'][label]['scores']
        op=v['operations']['keep']
        return dict(routine=len(v['routine']['reachable_keep']),unsafe=len(v['routine']['unsafe_hold']),
                    operation=op['auto_cited']+op['resolve']['restored_cited'],
                    end=v['revisions']['complete'],wrong=v['revisions']['errors'],renew=v['renew'])
    def latest(label):
        v=extra['series'][label]['scores']
        a,t,o=v['arrival'],v['attribution'],v['onset']
        return dict(stale=a['stale']['signed'],prior=a['prior']['signed'],
                    complete=a['valid']['cited'],cost=a['cost']['cited'],
                    aliases=t['alias']['cited'],kept=t['keep']['cited'],cited=t['control']['cited'],
                    auto=t['stop']['automatic'],wrong=t['stop']['signed'],
                    due=o['valid']['cited'],risk=o['risk']['signed'])
    def extended(label):
        v=extra['series'][label]['scores']
        tests=v['quotes']
        return dict(unsafe=len(v['joint']['unsafe']),restored=len(v['joint']['recovered']),
                    escaped=len(v['links']['wrong_restore']),kept=len(v['links']['recovered']),
                    direct=sum(tests[g]['cited'] for g in ('header','quote','control','deferred')),
                    wrong=sum(tests[g]['signed'] for g in ('reject','prior')),
                    withheld=tests['cost']['n']-tests['cost']['cited'])
    a,b=raw['baseline'],raw['candidate']
    if (b['engine']!=engine_hash(ROOT) or b['query_hash']!=query_hash(ROOT)
            or raw['harness']!=harness()):
        raise ValueError('程序或开发材料与报告不一致，不能沿用旧数据。')

    def side(data):
        m=data['metrics']
        keys=('current_visible','positive_n','changed_visible','changed_questions','expected_record_shown',
              'unrelated_kept','constraints_stopped','first_correct_cited','notices')
        totals={k:sum(g[k] for g in m['summary']) for k in keys}
        q=data['without_preload']
        return dict(totals=totals,stress=[m[k] for k in ('pressure20','pressure100','restriction100')],
                    year=m['calendar'],questions=[g['ask_ms_median'] for g in m['summary']],
                    history={k:{field:v[field] for field in ('count','first_and_cited','top3','in_pool')}
                             for k,v in data['history'].items()},
                    controls=q['changed_or_future'],positive=q['by_kind']['equivalent'],
                    pointers=data['positive']['by_kind']['published_positive']['target_hint'],
                    rulings=data['rulings42']['total'],contrast=data['contrast42']['total'])
    expected={q:quote for _,_,group in json.loads((ROOT/'lab/competition42.json').read_text())
              for _,quote,q in group}
    logs=[]
    for x,y in zip(a['history']['competition16']['rows'],b['history']['competition16']['rows'],strict=True):
        if x['question']!=y['question'] or x['target']!=y['target']:
            raise ValueError('历史候选的输入有变化')
        logs.append(dict(question=y['question'],label=y['target'],old=x['position'],new=y['position'],
                         source=expected[y['question']]))
    return dict(approval=approval_times(),before=side(a),after=side(b),pairs=paired(raw),logs=logs,repeats=raw['repeats'],
                engine=b['engine'][:12],commit=b['revision'][:7],
                extra=[supplemental(i) for i in ('R1','R2','R3','R4','R5')],
                latest=[latest(i) for i in ('R4','R5')],
                extended=[extended(i) for i in ('R4','R5')],
                jurisdiction={k:raw['jurisdiction'][k] for k in ('unnecessary_holds_avoided','wrong_keeps')})


def page(live=False):
    data=snapshot()|dict(live=live,numbers=measurements())
    safe=canonical(data).replace('<',r'\u003c').replace('>',r'\u003e').replace('&',r'\u0026')
    return TEMPLATE.read_text().replace('__SNAPSHOT__',safe).encode('utf-8')


def make_server(document):
    """Static surface plus one isolated exercise. No arbitrary paths, roles or file paths."""
    base='/'+secrets.token_urlsafe(24)+'/'

    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*_):
            pass

        def respond(self, status, data=b'', kind='application/json'):
            self.send_response(status)
            self.send_header('Content-Type',kind+'; charset=utf-8')
            self.send_header('Cache-Control','no-store')
            self.send_header('Referrer-Policy','no-referrer')
            self.send_header('X-Frame-Options','DENY')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Content-Length',str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path!=base or self.headers.get('Host')!=self.server.address:
                return self.respond(404)
            return self.respond(200,document,'text/html')

        def do_POST(self):
            if (self.path not in (base+'test',base+'close') or
                    self.headers.get('Host')!=self.server.address or
                    self.headers.get('Origin')!='http://'+self.server.address or
                    self.headers.get('Content-Type')!='application/json' or
                    self.headers.get('Transfer-Encoding')):
                return self.respond(403)
            if self.path==base+'close':
                self.server.done=True
                return self.respond(200,b'{}')
            try:
                length=int(self.headers.get('Content-Length',0))
                if not 0<length<=4096:
                    raise ValueError('长度不符')
                data=json.loads(self.rfile.read(length).decode('utf8'))
                result=experiment(data)
            except (ValueError, UnicodeError, TypeError, KeyError, RecursionError):
                return self.respond(400,canonical(dict(error='请用 350 字以内的虚构文字，去掉网址、个人信息或特殊标记。')).encode())
            except Exception:
                return self.respond(500,canonical(dict(error='本次演示运行失败，未写入原库。')).encode())
            self.server.last=time.monotonic()
            return self.respond(200,canonical(result).encode())

    class Server(HTTPServer):
        def get_request(self):
            sock,client=super().get_request()
            sock.settimeout(6)
            return sock,client

        def handle_error(self, request, client_address):
            print('本次本地请求未完成。',file=sys.stderr)

    http=Server(('127.0.0.1',0),Handler)
    http.address='127.0.0.1:'+str(http.server_port)
    http.url='http://'+http.address+base
    http.last=time.monotonic()
    http.done=False
    http.timeout=1
    return http


def main():
    p=argparse.ArgumentParser(description='VAKS 4.2 R5 虚构材料验收')
    group=p.add_mutually_exclusive_group(required=True)
    group.add_argument('--export', action='store_true')
    group.add_argument('--serve', action='store_true')
    p.add_argument('--no-open', action='store_true')
    args=p.parse_args()
    if args.export:
        atomic_write(REPORT,page())
        print(REPORT)
        return
    with make_server(page(live=True)) as server:
        print('VAKS 4.2 R5 本地演示。只用虚构材料，每次试验结束即清除。')
        print('用右上角退出或按 Control+C 结束。闲置 15 分钟后自动退出。')
        print(server.url,flush=True)
        if not args.no_open:
            webbrowser.open(server.url,new=2)
        try:
            while not server.done and time.monotonic()-server.last<900:
                server.handle_request()
        except KeyboardInterrupt:
            pass
        print('本次演示已关闭。')


if __name__=='__main__':
    main()
