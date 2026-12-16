"""On-demand UI for one preselected local index. No public listener, file picker or remote assets."""
from __future__ import annotations
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json
import os
import secrets
import threading
import time
import webbrowser

from .common import ROOT,DEFAULT_RUN,canonical,IntegrityError

STATIC={"/":("index.html","text/html"),"/ui.js":("ui.js","text/javascript"),"/style.css":("style.css","text/css")}
OPS=frozenset({"health","search","check","expand","timeline","entries","impact","marks","mark","revoke",
               "preview","record","card","suggestion","repair_preview","repair_mark","quit"})
MAX_BODY=240000


class LocalServer(ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=False

    def __init__(self,ws,idle,lesson=None):
        self.lesson=lesson
        if not 5<=idle<=86400:
            raise ValueError("闲置时长应在 5 秒到 24 小时内。")
        self.ws=ws
        self.idle=idle
        self.last=time.monotonic()
        self.stopped=threading.Event()
        self.key=secrets.token_urlsafe(32)
        self.files={path:((ROOT/"web"/f).read_bytes(),mime) for path,(f,mime) in STATIC.items()}
        super().__init__(("127.0.0.1",0),Handler)
        self.timeout=.5
        self.host="127.0.0.1:"+str(self.server_port)
        self.origin="http://"+self.host

    def watch(self):
        while not self.stopped.is_set() and time.monotonic()-self.last < self.idle:
            self.handle_request()

    def handle_error(self,*args):
        # Closed browser tabs and untrusted request data must not end up in a log.
        pass


class Handler(BaseHTTPRequestHandler):
    server_version="VAKS"
    sys_version=""
    timeout=12

    def log_message(self,*args):
        pass

    def send_error(self,code,*args):
        self.respond(int(code),{"error":"不支持此请求。"})

    def respond(self,code,data,mime="application/json"):
        payload=data if isinstance(data,bytes) else canonical(data).encode()
        self.send_response(code)
        self.send_header("Content-Type",mime+"; charset=utf-8")
        self.send_header("Content-Length",str(len(payload)))
        self.send_header("Cache-Control","no-store")
        self.send_header("Content-Security-Policy","default-src 'none'; style-src 'self'; script-src 'self'; "
                         "connect-src 'self'; img-src 'self' data:; base-uri 'none'; form-action 'none'; "
                         "frame-ancestors 'none'; object-src 'none'")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Cross-Origin-Resource-Policy","same-origin")
        self.send_header("Cross-Origin-Opener-Policy","same-origin")
        self.send_header("Connection","close")
        self.end_headers()
        self.wfile.write(payload)
        self.close_connection=True

    def allowed(self):
        return self.headers.get_all("Host")==[self.server.host]

    def do_GET(self):
        if not self.allowed() or self.path not in self.server.files:
            return self.respond(404,{"error":"没有这个页面。"})
        return self.respond(200,*self.server.files[self.path])

    def do_POST(self):
        host=self.server
        op=self.path.removeprefix("/api/")
        if not self.allowed() or not self.path.startswith("/api/") or op not in OPS:
            return self.respond(404,{"error":"没有这个操作。"})
        if (self.headers.get_all("Origin")!=[host.origin] or
            not secrets.compare_digest(self.headers.get("X-Vaks-Key","").encode(),host.key.encode())):
            return self.respond(403,{"error":"本机凭据不匹配，请从启动窗口重新打开。"})
        if self.headers.get_content_type()!="application/json" or self.headers.get("Transfer-Encoding"):
            return self.respond(415,{"error":"需要 JSON。"})
        try:
            lengths=self.headers.get_all("Content-Length",[])
            if len(lengths)!=1 or not 2<=int(lengths[0])<=MAX_BODY:
                return self.respond(413,{"error":"请求长度超限。"})
            args=json.loads(self.rfile.read(int(lengths[0])).decode())
            if not isinstance(args,dict):
                raise ValueError("请选择有效操作。")
            host.last=time.monotonic()
            if op=="quit":
                self.respond(200,{"closed":True})
                self.wfile.flush()
                host.stopped.set()
                return
            value=host.ws.invoke(op,args)
            if op=="health":
                # The collection companion also serves health, without a search mode.
                value["auto_cross"]=getattr(host.ws,"auto_cross",False)
            if op=="health" and host.lesson:
                value["lesson"]=host.lesson
            host.last=time.monotonic()
            return self.respond(200,value)
        except (IntegrityError,ValueError) as exc:
            return self.respond(400,{"error":str(exc)[:380]})
        except (KeyError,TypeError,RecursionError,OverflowError):
            return self.respond(400,{"error":"输入格式不正确，请检查所选原文与填写的字段。"})
        except OSError:
            return self.respond(409,{"error":"文件不可用。请核对资料和索引后重新打开。"})
        except Exception:
            return self.respond(500,{"error":"本次操作未能完成，请刷新并核对记录。"})


def serve(run=DEFAULT_RUN,open_browser=True,idle=1800,*,lesson=None,auto_cross=False):
    from .workspace import Workspace
    os.umask(0o077)
    print("VAKS · 读取本机索引…",flush=True)
    with Workspace.open(run,read_only=False) as ws, LocalServer(ws,idle,lesson) as server:
        if auto_cross:
            ws.auto_cross=True
        url=server.origin+"/#"+server.key
        print("本机入口仅供当前会话使用，请勿分享。关闭服务可按 Control + C。",flush=True)
        if not open_browser or not webbrowser.open_new_tab(url):
            print(url,flush=True)
        try:
            server.watch()
        except KeyboardInterrupt:
            pass
    print("VAKS 已退出。")

