"""Exercise the local interface with an isolated corpus and no interactive browser."""
import http.client
from pathlib import Path
import threading
import tempfile
import json
import unittest

from vaks.webapp import LocalServer,MAX_BODY
from vaks.indexing import index
from vaks.workspace import Workspace


class LocalInterface(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name)
        data=self.base/"data"
        data.mkdir()
        self.file=data/"garden.md"
        self.body='花展地点是西厅。\n<img src="不执行">\n'
        self.file.write_text(self.body)
        self.run=self.base/"run"
        index(data,self.run,frozen=False,space="园艺")
        ws=Workspace.open(self.run,read_only=False,semantic="off")
        self.addCleanup(ws.close)
        self.server=LocalServer(ws,60)
        self.thread=threading.Thread(target=self.server.watch,daemon=True)
        self.thread.start()
        self.addCleanup(self.close)

    def close(self):
        self.server.stopped.set()
        self.thread.join(timeout=4)
        self.server.server_close()
        self.assertFalse(self.thread.is_alive())
        self.assertEqual(self.file.read_text(),self.body)

    def call(self,target,body=b"{}",*,method="POST",**extra):
        s=self.server
        c=http.client.HTTPConnection(s.host,timeout=4)
        self.addCleanup(c.close)
        headers={"Origin":s.origin,"Content-Type":"application/json","X-Vaks-Key":s.key,**extra}
        c.request(method,target,body,headers)
        r=c.getresponse()
        return r.status,r.headers,r.read()

    def test_companion_health_does_not_require_search_settings(self):
        class Companion:
            def invoke(self,op,args):
                return {"companion":True}
        self.server.ws=Companion()
        status,_,body=self.call("/api/health")
        self.assertEqual(status,200)
        self.assertEqual(json.loads(body),{"companion":True,"auto_cross":False})

    def test_session_and_request_checks(self):
        s=self.server
        self.assertEqual(s.server_address[0],"127.0.0.1")
        route="/api/health"
        self.assertEqual(self.call(route)[0],200)
        for fields in ({"Origin":"null"},{"X-Vaks-Key":""},{"Origin":"https://example.org"}):
            self.assertEqual(self.call(route,**fields)[0],403)
        self.assertEqual(self.call(route,Host="example.org")[0],404)
        self.assertEqual(self.call(route,**{"Content-Type":"text/plain"})[0],415)
        for path in ("/api/index","/api/read_file","/api/backup","/api/restore"):
            self.assertEqual(self.call(path)[0],404)
        for route in ("/","/ui.js","/style.css"):
            code,h,body=self.call(route,method="GET")
            self.assertEqual(code,200)
            self.assertIn("frame-ancestors 'none'",h["Content-Security-Policy"])
            self.assertNotIn(s.key.encode(),body)
            self.assertEqual(h["Cache-Control"],"no-store")
        self.assertFalse((self.run/"personal.sqlite").exists())

    def test_real_query_to_mark_and_shutdown(self):
        def post(op,**args):
            code,h,b=self.call("/api/"+op,json.dumps(args).encode())
            self.assertEqual(code,200,b)
            return json.loads(b)
        q=dict(question="花展地点在哪里？",method="fast",use_memory=True)
        r=post("search",**q)
        self.assertIn("西厅",r["hits"][0]["text"])
        self.assertFalse((self.run/"personal.sqlite").exists())
        self.assertNotIn("OperationalError",str(r["warnings"]))
        m=post("mark",packet_id=r["packet_id"],sources=[{"ref":"S1"}],confirmed=True,kind="prefer")
        self.assertEqual(post("search",**q)["diagnostics"]["memory_state"],"applied")
        post("revoke",id=m["id"],revision=m["revision"],confirmed=True)
        self.assertEqual(post("search",**q)["diagnostics"]["memory_state"],"unmatched")
        self.assertTrue(post("quit")["closed"])
        self.thread.join(timeout=3)
        self.assertFalse(self.thread.is_alive())
