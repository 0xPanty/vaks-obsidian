"""Synthetic vaults only. No downloads, external notes or existing indexes."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

from vaks import portable
from vaks.common import IntegrityError, canonical, digest, read_json, write_json
from vaks.indexing import index
from vaks.portable import backup, restore
from vaks.planning import Request
from vaks.search import Tuning
from vaks.workspace import Workspace, state


@contextmanager
def timezone(zone):
    try:
        with patch.dict(os.environ, TZ=zone):
            time.tzset()
            yield
    finally:
        time.tzset()


def inventory(path):
    return {p.relative_to(path): (digest(p.read_bytes()), p.stat().st_mtime_ns)
            for p in path.rglob("*") if p.is_file()}


def seal(data):
    data.pop("sha256", None)
    data["sha256"] = digest(canonical(data))


class Portable(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.data, self.run, self.bundle, self.copy = (
            self.base / x for x in ("data", "run", "bundle", "new"))
        self.data.mkdir()
        self.first = self.data / "园艺.md"
        self.first.write_bytes("地点是甲厅。\r\n".encode())
        self.other = self.data / "会场.md"
        self.other.write_text("---\nvaks_id: place\n---\n原定甲厅。\n现改乙厅。")
        self.sync()

    def sync(self):
        index(self.data, self.run, frozen=False, space="花卉")
        with Workspace.open(self.run, semantic="off") as ws:
            self.snap = ws.snapshot

    def add_records(self):
        with state(self.run, self.snap, write=True) as (fb, history):
            mark = self.snap.notes["place"].anchor(5, 5)
            other = next(n for n in self.snap.notes.values() if n.doc_id != "place").anchor(1, 1)
            kwargs = dict(domain="花卉", confirmed=True)
            cue = "花展会场园艺地点"
            first = fb.remember(cue, [mark], **kwargs)
            fb.revoke(first["id"])
            fb.remember(cue, [mark], renew=True, **kwargs)
            second = fb.remember(cue, [other], kind="avoid", **kwargs)
            second = fb.remember(cue, [other], kind="avoid", renew=True, **kwargs)
            fb.revoke(second["id"])
            fb.clock = lambda: 123.0
            fb.remember("过期的标记", [other], ttl_days=1, **kwargs)
            row = dict(id="old", domain="花卉", subject="花展", field="地点",
                       role="original", status="confirmed", value="甲厅", valid_from="2020-02-02",
                       recorded_at="2020-02-02", anchors=[other])
            history.add([row, dict(row, id="new", value="乙厅", anchors=[mark],
                                  supersedes=["old"], recorded_at="2020-02-02T00:30:00+08:00")])
            self.expected = history.export(), fb.export()

    def test_relocated_after_rename_edit_dates_and_mark_revisions(self):
        key = next(k for k in self.snap.notes if k != "place")
        (self.data / "北区").mkdir()
        self.first = self.first.rename(self.data / "北区" / "新名字.MD")
        self.sync()
        self.first.write_bytes("园艺展曾用甲厅。\r\n".encode())
        self.sync()
        self.assertEqual(self.snap.notes[key].path, "北区/新名字.MD")
        with timezone("Asia/Shanghai"):
            self.add_records()
            before = inventory(self.base)
            saved = backup(self.run, self.bundle)
        self.assertIn("未含录音、PDF", saved["notice"])
        self.assertEqual(saved["events"], 2)
        self.assertEqual((saved["marks"], saved["revoked"]), (3, 1))
        self.assertEqual(before, {k:v for k,v in inventory(self.base).items() if k.parts[0] != "bundle"})
        archived = inventory(self.bundle)
        self.data.rename(self.base / "unavailable")
        self.run.rename(self.base / "offline")
        with timezone("UTC"):
            self.assertEqual(saved, restore(self.bundle, self.copy))
            with Workspace.open(self.copy / "run", semantic="off") as ws:
                self.assertEqual(ws.snapshot.root, (self.copy / "data").resolve())
                self.assertEqual(ws.snapshot.notes[key].path, "北区/新名字.MD")
                self.assertEqual(ws.snapshot.fingerprint, self.snap.fingerprint)
                self.assertFalse(ws.invoke("health", {})["semantic"])
                result = ws.invoke("timeline", dict(domain="花卉", subject="花展", field="地点",
                                                   effective_on="2020-02-02", known_on="2020-02-02"))
                self.assertEqual(result["value"], "乙厅")
                self.assertEqual(result["timezone"], "Asia/Shanghai")
                with state(ws.run, ws.snapshot, write=True) as (fb, history):
                    self.assertEqual((history.export(), fb.export()), self.expected)
                    info = fb.status()
                    self.assertEqual([len(info[k]) for k in ("active", "revoked", "pending")], [1, 1, 1])
                    mark = info["active"][0]
                    self.assertEqual((mark["revision"], info["revoked"][0]["revision"]), (2, 2))
                    with self.assertRaises(IntegrityError):
                        fb.revoke(mark["id"], expected_revision=1)
                response = ws.engine.search(Request("园艺展曾用甲厅"), options=Tuning(alpha=0))
                self.assertIn(key, [hit["doc_id"] for hit in response["hits"]])
            again = backup(self.copy / "run", self.base / "again")
            self.assertNotEqual(again.pop("sha256"), saved.pop("sha256"))
            self.assertEqual(saved, again)
        self.assertEqual(archived, inventory(self.bundle))

    def test_no_state_no_models_logs_or_extra_files(self):
        (self.run / "vectors.sqlite").write_text("ignore")
        (self.run / "private.txt").write_text("ignore")
        (self.data / ".private.md").write_text("ignore")
        (self.data / "photo.jpg").write_text("ignore")
        before = inventory(self.run)
        self.assertEqual(backup(self.run, self.bundle)["marks"], 0)
        self.assertEqual(inventory(self.run), before)
        self.assertEqual(set(str(p) for p in inventory(self.bundle)), {
            "portable.json", "data/manifest.json", "data/园艺.md", "data/会场.md"})
        self.assertNotIn(str(self.base.resolve()), (self.bundle / "portable.json").read_text())
        restore(self.bundle, self.copy)
        self.assertFalse((self.copy / "run" / "vectors.sqlite").exists())
        self.assertTrue((self.copy / "run" / "sparse.npz").is_file())

    def test_uncheckpointed_committed_wal(self):
        with state(self.run, self.snap, write=True) as (fb, _):
            fb.remember("园艺地点", [self.snap.notes["place"].anchor(5, 5)],
                        confirmed=True, domain="花卉")
            self.assertTrue((self.run / "personal.sqlite-wal").stat().st_size)
            before = inventory(self.run)
            self.assertEqual(backup(self.run, self.bundle)["marks"], 1)
            self.assertEqual(inventory(self.run), before)

    def failed_backup(self):
        with self.assertRaises(IntegrityError):
            backup(self.run, self.bundle)
        self.assertFalse(self.bundle.exists())

    def failed_restore(self):
        with self.assertRaises(IntegrityError):
            restore(self.bundle, self.copy)
        self.assertFalse(self.copy.exists())

    def test_unsynced_edit_add_delete_and_link(self):
        original = self.first.read_bytes()
        self.first.write_text("changed")
        self.failed_backup()
        self.first.write_bytes(original)
        extra = self.data / "新.md"
        extra.write_text("new")
        self.failed_backup()
        extra.unlink()
        self.first.unlink()
        self.failed_backup()
        unrelated = self.base / "outside.md"
        unrelated.write_bytes(original)
        self.first.symlink_to(unrelated)
        self.failed_backup()

    def test_stale_superseded_event_after_sync_rejected(self):
        self.add_records()
        self.first.write_text("已被替代的原件变化")
        self.sync()
        self.failed_backup()

    def test_stale_expired_mark_after_sync_rejected(self):
        with state(self.run, self.snap, write=True) as (fb, _):
            fb.clock = lambda: 100.
            fb.remember("活动地点", [self.snap.notes["place"].anchor(5, 5)], ttl_days=1,
                        confirmed=True, domain="花卉")
        self.other.write_text("---\nvaks_id: place\n---\n原定甲厅。\n现改丙厅。")
        self.sync()
        self.failed_backup()

    def test_no_overwrite_or_nesting(self):
        backup(self.run, self.bundle)
        existing = self.base / "existing"
        existing.mkdir()
        symlink = self.base / "linked"
        symlink.symlink_to(existing, target_is_directory=True)
        before = inventory(self.base)
        for dest in [existing, self.data, self.run, self.bundle, symlink, symlink / "x",
                     self.base / "existing" / ".." / "x"]:
            for action, src in [(backup, self.run), (restore, self.bundle)]:
                with self.subTest(dest=dest, action=action), self.assertRaises(IntegrityError):
                    action(src, dest)
        for src in (self.data, self.run):
            with self.assertRaises(IntegrityError):
                backup(self.run, src / "nested")
            with self.assertRaises(IntegrityError):
                restore(self.bundle, src / "nested")
        with self.assertRaises(IntegrityError):
            restore(self.bundle, self.bundle / "nested")
        self.assertEqual(inventory(self.base), before)
        self.assertFalse((existing / "x").exists())

    def test_linked_input_paths_rejected(self):
        backup(self.run, self.bundle)
        for path in [self.bundle / "data" / "园艺.md", self.bundle / "portable.json",
                     self.bundle / "data" / "manifest.json", self.bundle / "data", self.bundle]:
            tmp = path.rename(self.base / "other")
            path.symlink_to(tmp)
            self.failed_restore()
            path.unlink()
            tmp.rename(path)

    def test_resealed_traversal_duplicate_and_mismatched_manifest(self):
        backup(self.run, self.bundle)
        manifest = self.bundle / "data" / "manifest.json"
        meta = self.bundle / "portable.json"
        original = read_json(manifest)
        for field, value in (("relative_path", "../../escape.md"),
                             ("relative_path", str(self.base / "escape.md")),
                             ("relative_path", original[1]["relative_path"]),
                             ("doc_id", original[1]["doc_id"]), ("title", "伪造"),
                             ("space", "其他")):
            rows = [dict(original[0], **{field: value}), original[1]]
            write_json(manifest, rows)
            data = read_json(meta)
            data["manifest_sha256"] = digest(manifest.read_bytes())
            seal(data)
            write_json(meta, data)
            self.failed_restore()
            self.assertFalse((self.base / "escape.md").exists())

    def test_resealed_invalid_state_and_corruption(self):
        self.add_records()
        backup(self.run, self.bundle)
        meta = self.bundle / "portable.json"
        original = meta.read_bytes()
        for key, value in [("timezone", "UTC"), ("space", "新库"), ("snapshot", "0" * 64)]:
            data = dict(json.loads(original), **{key:value})
            seal(data)
            write_json(meta, data)
            self.failed_restore()
        for key in ("events", "feedback"):
            data = json.loads(original)
            if key == "events":
                data["events"].append(data["events"][0])
            else:
                data["feedback"]["records"].append(data["feedback"]["records"][0])
                seal(data["feedback"])
            seal(data)
            write_json(meta, data)
            self.failed_restore()
        for damaged in [original[:17], original.replace(b'"sha256":', b'"sha256":"x","sha256":', 1),
                        original.replace(b'"revision": 2', b'"revision": 1')]:
            meta.write_bytes(damaged)
            self.failed_restore()
        meta.write_bytes(original)
        (self.bundle / "data" / "会场.md").write_text("内容已改变")
        self.failed_restore()

    def test_rollback_io_and_interruption(self):
        with patch.object(portable, "_replay", side_effect=OSError("disk full")):
            self.failed_backup()
        backup(self.run, self.bundle)
        with patch.object(portable, "_replay", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                restore(self.bundle, self.copy)
        self.assertFalse(self.copy.exists())
        restore(self.bundle, self.copy)

    def test_abrupt_stop_cannot_publish_partial_backup_or_restore(self):
        code = """
import os, sys
from pathlib import Path
from vaks import portable
def stop(*args):
    os._exit(17)
portable._replay = stop
getattr(portable, sys.argv[1])(Path(sys.argv[2]), Path(sys.argv[3]))
"""
        def interrupt(action, source, dest):
            p = subprocess.run([sys.executable, "-B", "-c", code, action, str(source), str(dest)],
                               cwd=Path(portable.__file__).resolve().parents[1],
                               env={**os.environ, "TMPDIR": str(self.base)}, timeout=20)
            self.assertEqual(p.returncode, 17)
        partial = self.base / "unfinished"
        interrupt("backup", self.run, partial)
        self.assertFalse((partial / "portable.json").exists())
        with self.assertRaises(IntegrityError):
            restore(partial, self.copy)
        backup(self.run, self.bundle)
        interrupt("restore", self.bundle, self.copy)
        self.assertFalse((self.copy / "run").exists())
        with self.assertRaises(IntegrityError):
            restore(self.bundle, self.copy)

    def test_frozen_source_manifest_drift(self):
        backup(self.run, self.bundle)
        restore(self.bundle, self.copy)
        manifest = self.copy / "data" / "manifest.json"
        rows = read_json(manifest)
        rows[0]["title"] = "标题被改动"
        write_json(manifest, rows)
        with self.assertRaises(IntegrityError):
            backup(self.copy / "run", self.base / "again")
        self.assertFalse((self.base / "again").exists())

    def test_different_record_scope_cannot_disappear(self):
        self.add_records()
        with state(self.run, self.snap, write=True) as (_, history):
            history.db.execute("UPDATE timeline_events SET scope='different'")
        self.failed_backup()

    def test_concurrent_mark_or_catalog_change(self):
        real_replay = portable._replay
        def changed(*args):
            real_replay(*args)
            self.add_records()
        with patch.object(portable, "_replay", side_effect=changed):
            self.failed_backup()

    def test_concurrent_source_change(self):
        real_replay = portable._replay
        def changed(*args):
            real_replay(*args)
            self.first.write_text("同步期间改动")
        with patch.object(portable, "_replay", side_effect=changed):
            self.failed_backup()


    def test_cited_history_is_opt_in_and_not_searchable(self):
        self.add_records()
        self.other.write_text("---\nvaks_id: place\n---\n事项信息待办。")
        self.sync()
        with self.assertRaises(IntegrityError):
            backup(self.run,self.bundle)
        with self.assertRaises(IntegrityError):
            backup(self.run,self.bundle,include_history=1)
        summary=backup(self.run,self.bundle,include_history=True)
        self.assertEqual(summary["schema"],"portable.2")
        self.assertIn("已删除",summary["notice"])
        self.assertEqual(summary["prior_revisions"],1)
        self.assertEqual(restore(self.bundle,self.copy),summary)
        with Workspace.open(self.copy/"run",semantic="off") as w:
            with state(w.run,w.snapshot) as (fb,t):
                self.assertEqual((t.export(),fb.export()),self.expected)
                self.assertFalse(fb.status()["active"])
            hit=w.invoke("search",dict(question="乙厅",method="fast",mode="history"))
            self.assertFalse(any("乙厅" in h["text"] for h in hit["hits"]))
        second=backup(self.copy/"run",self.base/"transfer2",include_history=True)
        self.assertEqual(second["prior_revisions"],1)
        self.assertEqual(restore(self.base/"transfer2",self.base/"new2"),second)

    def test_broken_prior_proofs_never_published(self):
        self.add_records()
        self.other.write_text("---\nvaks_id: place\n---\n另有改动。")
        self.sync()
        backup(self.run,self.bundle,include_history=True)
        path=self.bundle/"portable.json"
        data=read_json(path)
        for change in ([],[dict(data["prior_evidence"][0],text="错误内容")],data["prior_evidence"]*2,
                       [None],[{"unrelated":True}]):
            bad={**data,"prior_evidence":change}
            seal(bad)
            write_json(path,bad)
            with self.assertRaises(IntegrityError):
                restore(self.bundle,self.copy)
            self.assertFalse(self.copy.exists())
        bad={**data,"events":[None]}
        seal(bad)
        write_json(path,bad)
        with self.assertRaises(IntegrityError):
            restore(self.bundle,self.copy)
        self.assertFalse(self.copy.exists())


if __name__ == "__main__":
    unittest.main()
