"""Exercise the actual stdio process against disposable, synthetic indexes only."""
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
from select import select
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from vaks.indexing import index
from vaks.workspace import Workspace, state


ROOT = Path(__file__).resolve().parents[1]
MODERN, LEGACY = "2026-07-28", "2025-11-25"
QUESTION = "苗圃温室几点关闭？"
RULE = "苗圃温室每天 20:00 关闭。"
EXCEPTION = "但周三检修，温室 16:00 就关闭。"
ITEM = dict(domain="garden", subject="苗圃温室", field="关门时间")


def fingerprint(path):
    return (sha256(path.read_bytes()).hexdigest(), path.stat().st_mtime_ns)


class StdioClient:
    def __init__(self, test, process, version):
        self.test = test
        self.process = process
        self.version = version
        self.seq = 0

    def rpc(self, method, *, notification=False, **params):
        if self.version == MODERN:
            params["_meta"] = {"io.modelcontextprotocol/protocolVersion": self.version,
                               "io.modelcontextprotocol/clientCapabilities": {}}
        msg = dict(jsonrpc="2.0", method=method, params=params)
        if not notification:
            self.seq += 1
            msg["id"] = self.seq
        self.process.stdin.write((json.dumps(msg, ensure_ascii=False) + "\n").encode("utf-8"))
        self.process.stdin.flush()
        if notification:
            return
        self.test.assertTrue(select([self.process.stdout], [], [], 20)[0], f"stdio timeout on {method}")
        raw = self.process.stdout.readline()
        self.test.assertTrue(raw.endswith(b"\n"), f"unexpected EOF on {method}")
        response = json.loads(raw.decode("utf-8"))
        self.test.assertEqual(response["jsonrpc"], "2.0")
        self.test.assertEqual(response["id"], self.seq)
        if self.version == MODERN and "result" in response:
            self.test.assertEqual(response["result"]["resultType"], "complete")
        return response

    def connect(self):
        if self.version == MODERN:
            info = self.rpc("server/discover")["result"]
            self.test.assertIn(self.version, info["supportedVersions"])
        else:
            info = self.rpc("initialize", protocolVersion=self.version, capabilities={},
                            clientInfo=dict(name="garden-test", version="1"))["result"]
            self.test.assertEqual(info["protocolVersion"], self.version)
            self.rpc("notifications/initialized", notification=True)
        self.test.assertEqual(info["capabilities"], {"tools": {}})
        listing = self.rpc("tools/list")["result"]["tools"]
        self.test.assertEqual({t["name"] for t in listing}, {"search", "expand", "check", "timeline", "health"})
        self.test.assertTrue(all(t["annotations"]["readOnlyHint"] for t in listing))

    def call(self, name, **arguments):
        reply = self.rpc("tools/call", name=name, arguments=arguments)
        self.test.assertNotIn("error", reply)
        result = reply["result"]
        self.test.assertFalse(result["isError"], result["content"])
        self.test.assertEqual(json.loads(result["content"][0]["text"]), result["structuredContent"])
        return result["structuredContent"]

    def reject(self, name, **arguments):
        result = self.rpc("tools/call", name=name, arguments=arguments)["result"]
        self.test.assertTrue(result["isError"])
        self.test.assertNotIn("structuredContent", result)
        return result["content"][0]["text"]


class MCPIntegration(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix="vaks-mcp-garden-")
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.notes, self.index_dir = self.base / "notes", self.base / "index"
        self.notes.mkdir()
        self.source = self.notes / "温室通知.md"
        # Enough material for expand to add lines beyond the original excerpt.
        tail = "".join(f"分区{c}的园艺须知。" + "枝叶须定时修剪。" * 15 + "\n" for c in "甲乙丙丁戊己庚辛壬癸")
        self.source.write_text("---\nvaks_id: greenhouse\ndomain: garden\n---\n# 苗圃温室\n"
                               + RULE + "\n" + EXCEPTION + "\n" + tail, encoding="utf-8")
        (self.notes / "雨棚通知.md").write_text(
            "---\nvaks_id: shade\ndomain: garden\n---\n# 露台\n雨棚开放到 12:00。\n", encoding="utf-8")
        (self.notes / "果园通知.md").write_text(
            "---\nvaks_id: other\ndomain: orchard\n---\n# 苗圃温室\n苗圃温室每天 21:00 关闭。\n", encoding="utf-8")
        index(self.notes, self.index_dir, space="garden", frozen=False)
        self.personal = self.index_dir / "personal.sqlite"
        self.assertFalse(self.personal.exists())

    @contextmanager
    def client(self, version=MODERN, run=None):
        command = [sys.executable, "-B", "-m", "vaks.mcp", "--run", str(run or self.index_dir)]
        with subprocess.Popen(command, cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as process:
            try:
                session = StdioClient(self, process, version)
                session.connect()
                yield session
            finally:
                try:
                    extra, error = process.communicate(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.communicate()
                    raise
                self.assertEqual(process.returncode, 0)
                self.assertEqual(error, b"")
                self.assertEqual(extra, b"")

    def no_personal_files(self):
        self.assertEqual(list(self.index_dir.glob("personal.sqlite*")), [])

    @staticmethod
    def claims(ref, quote=RULE):
        return [dict(item=1, status="supported", text="温室 20:00 关闭，周三 16:00 关闭。",
                     sources=[dict(ref=ref, start=6, end=7, quote=quote)])]

    def exercise(self, version):
        originals = {p: fingerprint(p) for p in [*self.notes.iterdir(), self.index_dir / "catalog.sqlite"]}
        with self.client(version) as cli:
            health = cli.call("health")
            self.assertTrue(health["read_only"])
            self.assertEqual(health["space"], "garden")
            self.assertEqual(health["documents"], 3)
            search = cli.call("search", question=QUESTION)
            self.assertEqual({h["doc_id"] for h in search["hits"]}, {"greenhouse"})
            self.assertEqual(search["snapshot"], health["snapshot"])
            hit = next(h for h in search["hits"] if RULE in h["text"])
            self.assertIn(hit["ref"], search["checklist"][0]["candidate_refs"])
            self.assertEqual(hit["relative_path"], self.source.name)
            self.assertNotIn("vaks_id:", hit["text"])
            self.assertNotIn("21:00", str(search))
            initial = search["packet_id"]
            expanded = cli.call("expand", packet_id=initial, ref=hit["ref"], before=40, after=40)
            self.assertNotEqual(initial, expanded["packet_id"])
            self.assertEqual((expanded["parent_packet_id"], expanded["parent_ref"]), (initial, hit["ref"]))
            added = expanded["hit"]
            self.assertGreater(added["end"], hit["end"])
            self.assertEqual(added["start"], 5)
            self.assertIn(EXCEPTION, added["text"])
            self.assertNotIn("vaks_id:", added["text"])
            report = cli.call("check", packet_id=expanded["packet_id"], claims=self.claims(added["ref"]))
            self.assertEqual(report["citation_status"], "positions_checked")
            self.assertFalse(report["semantic_verified"])
            self.assertEqual(report["items"][0]["sources"][0]["doc_id"], "greenhouse")
            # Same ref spelling in two packets cannot authorize new lines on the old one.
            extra_line = hit["end"] + 1
            claim = [dict(item=1, status="lead", text="分区须知", limit="仅为线索",
                          sources=[dict(ref=hit["ref"], start=extra_line, end=extra_line)])]
            cli.reject("check", packet_id=initial, claims=claim)
            claim[0]["sources"][0]["ref"] = added["ref"]
            report = cli.call("check", packet_id=expanded["packet_id"], claims=claim)
            self.assertEqual(report["items"][0]["sources"][0]["start"], extra_line)
            self.assertEqual(cli.call("timeline", **ITEM)["status"], "unknown")
            self.no_personal_files()
        self.no_personal_files()
        self.assertEqual({p: fingerprint(p) for p in originals}, originals)

    def test_2026_discovery_and_five_tools(self):
        self.exercise(MODERN)

    def test_2025_handshake_and_five_tools(self):
        self.exercise(LEGACY)

    def test_unknown_ref_domain_scope_and_changed_source(self):
        with self.client() as cli:
            result = cli.call("search", question=QUESTION, domain="garden")
            packet = result["packet_id"]
            hit = next(h for h in result["hits"] if RULE in h["text"])
            cli.reject("expand", packet_id=packet, ref="S999")
            cli.reject("check", packet_id=packet, claims=self.claims("S999"))
            denied = cli.call("search", question=QUESTION, domain="garden", restrict_to=["other"])
            self.assertEqual(denied["hits"], [])
            other = cli.call("search", question=QUESTION, domain="orchard")
            self.assertEqual({h["doc_id"] for h in other["hits"]}, {"other"})
            self.assertIn("21:00", other["hits"][0]["text"])
            cli.reject("check", packet_id=packet, claims=self.claims(hit["ref"], quote="21:00"))
            # Even an edit outside the cited passage invalidates it.
            original = self.source.read_bytes()
            with self.source.open("a", encoding="utf-8") as stream:
                stream.write("另行补录的园艺资料。\n")
            for text in (cli.reject("expand", packet_id=packet, ref=hit["ref"]),
                         cli.reject("check", packet_id=packet, claims=self.claims(hit["ref"]))):
                for private in (str(self.base), self.source.name, RULE, packet, "Traceback"):
                    self.assertNotIn(private, text)
            changed = cli.call("search", question=QUESTION, domain="garden")
            self.assertNotIn("greenhouse", {h["doc_id"] for h in changed["hits"]})
            self.assertIn("greenhouse", changed["diagnostics"]["changed_files"])
            self.assertTrue(cli.call("health")["read_only"])
        self.no_personal_files()
        # Isolate process-local receipt lifetime from the changed-source condition.
        self.source.write_bytes(original)
        with self.client(LEGACY) as restarted:
            restarted.reject("expand", packet_id=packet, ref=hit["ref"])
            fresh = restarted.call("search", question=QUESTION, domain="garden")
            self.assertNotEqual(packet, fresh["packet_id"])
            self.assertIn("greenhouse", {h["doc_id"] for h in fresh["hits"]})

    def test_existing_user_marks_are_opt_in_and_timeline_is_read_only(self):
        # Seed via the local Python API only. No writes are exposed to the MCP client.
        with Workspace.open(run=self.index_dir, read_only=False) as ws:
            search = ws.invoke("search", dict(question=QUESTION))
            hit = next(h for h in search["hits"] if RULE in h["text"])
            mark = ws.invoke("mark", dict(packet_id=search["packet_id"], kind="prefer", confirmed=True,
                                          sources=[dict(ref=hit["ref"], start=6, end=7)]))
            with state(self.index_dir, ws.snapshot, write=True) as (_, timeline):
                timeline.add([dict(**ITEM, id="garden-1", role="original", status="confirmed",
                                   value="20:00，周三 16:00", valid_from="2022-01-01", recorded_at="2022-02-01",
                                   anchors=[ws.snapshot.notes["greenhouse"].anchor(6, 7)])])
        before = fingerprint(self.personal)
        for version in [MODERN, LEGACY]:
            with self.subTest(version=version), self.client(version) as cli:
                for opt_in in [False, True, False]:
                    args = {"use_memory": True} if opt_in else {}
                    result = cli.call("search", question=QUESTION, **args)
                    self.assertEqual(result["diagnostics"]["memory_state"], "applied" if opt_in else "off")
                    ids = {key for h in result["hits"] for key in h["memory_ids"]}
                    self.assertEqual(ids, {mark["id"]} if opt_in else set())
                early = cli.call("timeline", **ITEM, effective_on="2022-01-15", known_on="2022-01-15")
                self.assertEqual(early["status"], "unknown")
                later = cli.call("timeline", **ITEM, effective_on="2022-01-15", known_on="2022-02-02")
                self.assertEqual((later["status"], later["value"]), ("confirmed", "20:00，周三 16:00"))
                self.assertEqual(later["late_ids"], ["garden-1"])
                self.assertIn(EXCEPTION, later["hits"][0]["text"])
                self.assertEqual(cli.call("timeline", **dict(ITEM, domain="orchard"))["status"], "unknown")
                for name in ("mark", "record", "revoke"):
                    response = cli.rpc("tools/call", name=name, arguments={"confirmed": True})
                    self.assertEqual(response["error"]["code"], -32602)
            # SQLite may create -shm/-wal files on read. Check the main file and logical state.
            self.assertEqual(fingerprint(self.personal), before)
            wal = self.index_dir / "personal.sqlite-wal"
            if wal.exists():
                self.assertEqual(wal.stat().st_size, 0)

        with self.client() as cli:
            self.source.write_text("该通知正在核查。", encoding="utf-8")
            stale = cli.call("timeline", **ITEM, effective_on="2022-01-15", known_on="2022-02-02")
            self.assertEqual(stale["status"], "pending")
            self.assertIsNone(stale["value"])
            self.assertEqual(stale["stale_ids"], ["garden-1"])
            self.assertEqual(stale["hits"], [])
        self.assertEqual(fingerprint(self.personal), before)

    def test_invalid_index_does_not_disclose_path_or_create_it(self):
        missing = self.base / "private-index-name"
        with self.client(run=missing) as cli:
            message = cli.reject("health")
            for secret in (str(self.base), missing.name, "FileNotFoundError", "Traceback"):
                self.assertNotIn(secret, message)
        self.assertFalse(missing.exists())


if __name__ == "__main__":
    unittest.main()
