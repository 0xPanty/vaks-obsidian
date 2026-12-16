"""Offline regression fixtures. Never open a user's working vault."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from vaks.common import IntegrityError, digest, open_db
from vaks.links import LinkGraph
from vaks.vault import Catalog


class LinksTest(unittest.TestCase):
    def fixture(self, files):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "notes"
        for name, text in files.items():
            dest = self.root / name
            dest.parent.mkdir(exist_ok=True, parents=True)
            dest.write_text(text, encoding="utf-8")
        conn = open_db(":memory:")
        self.addCleanup(conn.close)
        self.catalog = Catalog(conn)
        self.catalog.sync(self.root, space="links-test")
        self.snap = self.catalog.load()
        self.ids = {note.path: key for key, note in self.snap.notes.items()}
        self.g = LinkGraph(self.snap)

    def check(self, source, target, status, doc=None):
        with self.subTest(source=source, target=target):
            result = self.g.resolve(self.ids[source], target)
            self.assertEqual(result["status"], status, result)
            if doc:
                self.assertEqual(result["doc_id"], self.ids[doc])
                if result["anchor"]:
                    self.snap.verify(result["anchor"])
            if status != "resolved":
                self.assertNotIn("doc_id", result)
                self.assertNotIn("anchor", result)
            return result

    def test_alias_id_and_display_text(self):
        self.fixture({
            "Short.md": "---\nvaks_id: short\n---\n# Local\n",
            "B/原名.md": "---\nvaks_id: d9\naliases: [Demo, 示例, Demo]\n"
                       "siyuan_doc_id: 20241212112233-n123456\n"
                       "siyuan_block_id: 20240101-oldid\nsource_id: legacy01\n---\n# 标题\n文字 ^p-2\n",
        })
        for link in ("[[原名|Short]]", "![[原名#标题|Short]]", "[Short](B/原名.md)",
                     "[[demo]]", "示例", "legacy01", "d9", "20241212112233-n123456",
                     "siyuan://blocks/20240101-oldid", "[跳转](siyuan://blocks/20241212112233-n123456)"):
            self.check("Short.md", link, "resolved", "B/原名.md")
        self.check("Short.md", "[[示例.md]]", "broken")
        self.check("Short.md", "siyuan://blocks/missing", "external")
        self.check("Short.md", "siyuan://blocks/legacy01", "external")
        loc = self.g.location("d9", 9)
        self.assertEqual(loc["heading_line"], 8)
        self.assertEqual(loc["block_id"], "p-2")
        self.assertEqual(loc["source_ids"]["siyuan_block_id"], "20240101-oldid")
        self.assertEqual(loc["aliases"], ["Demo", "示例"])
        self.assertEqual(loc["wikilink"], "[[B/原名.md#^p-2]]")

    def test_repeated_heading_requires_ancestor_and_block_ids_must_be_unique(self):
        self.fixture({"X.md": "# A\n## 小节  ##\n段 ^same\n# B\n## 小节\n段 ^same\n## C#\n"})
        self.check("X.md", "[[#小节]]", "ambiguous")
        self.check("X.md", "#^same", "ambiguous")
        self.check("X.md", "#不存在", "broken")
        self.check("X.md", "#^no", "broken")
        self.check("X.md", "#^bad_id", "invalid")
        self.check("X.md", "[[##search]]", "invalid")
        hit = self.check("X.md", "[[X#A#小节|复核]]", "resolved", "X.md")
        self.assertEqual((hit["start"], hit["end"]), (2, 2))
        hit = self.check("X.md", "[本节](#B#%E5%B0%8F%E8%8A%82)", "resolved", "X.md")
        self.assertEqual(hit["start"], 5)
        loc = self.g.location(self.ids["X.md"], 5)
        self.assertEqual(loc["heading"], "B › 小节")
        self.assertEqual(loc["wikilink"], "[[X.md#B#小节]]")
        self.assertIsNone(self.g.location(self.ids["X.md"], 6)["wikilink"])

    def test_blocks_and_lists(self):
        self.fixture({"n.md": "# 清单\n- 第一项\n- 第二项\n\n^full\n\n- 第三项 ^item-3\n\n> 引用 ^no\n"})
        whole = self.check("n.md", "#^full", "resolved", "n.md")
        self.assertEqual((whole["start"], whole["end"]), (2, 5))
        hit = self.check("n.md", "[item](#%5Eitem-3)", "resolved", "n.md")
        self.assertEqual((hit["start"], hit["end"]), (7, 7))
        self.assertEqual(self.g.location(self.ids["n.md"], 2)["block_id"], "full")
        self.check("n.md", "#^no", "broken")

    def test_code_comments_escaping_and_frontmatter(self):
        self.fixture({
            "A.md": "---\nsource: '[[Ignore]]'\n---\n" + r"""# Visible
\[[Ignore]] \[ref](Ignore.md) %% [[Ignore]] %% <!-- [[Ignore]] -->
`[[Ignore]]` and ``a` [[Ignore]] `` [[B]]
    [[Ignore]]
````md
```
# Fake Heading
[[Ignore]] ^fake
````
~~~
[[Ignore]]
~~~
> ```md
> [[Ignore]]
> ```
%%
[[Ignore]]
%% [ref](B.md)
<!--
[[Ignore]]
--> ![[B]]
| me | [[B\|Ignore]] |
\\[[B]] [[#Visible]]
""",
            "B.md": "real", "Ignore.md": "should not match"
        })
        a = self.g.audit()
        self.assertEqual(a["total"], 6)
        self.assertEqual(a["counts"]["resolved"], 6)
        self.assertEqual(a["edges"], 1)
        self.assertEqual(sum(k["embed"] for k in a["links"]), 1)
        self.assertEqual(self.g.neighbors(self.ids["A.md"]), [self.ids["B.md"]])
        self.assertEqual(self.g.neighbors(self.ids["B.md"]), [self.ids["A.md"]])
        self.assertEqual(self.g.neighbors(self.ids["Ignore.md"]), [])
        self.check("A.md", "#Fake Heading", "broken")
        self.check("A.md", "#^fake", "broken")

    def test_ambiguity_even_in_current_folder(self):
        self.fixture({
            "A/Source.md": "[[Name]] [[Same]] [test](Name.md) [[Legacy]]",
            "A/Name.md": "---\naliases: [Same]\nsource_id: Legacy\n---\n1",
            "B/Name.md": "---\naliases: [Same]\nsource_id: Legacy\n---\n2",
            "Same.md": "3",
        })
        for target in ("[[Name]]", "Same", "[test](Name.md)", "Legacy"):
            self.check("A/Source.md", target, "ambiguous")
        self.assertEqual(self.g.neighbors(self.ids["A/Source.md"]), [])
        self.assertEqual(self.g.audit()["counts"]["ambiguous"], 4)
        self.check("A/Source.md", "[[A/Name]]", "resolved", "A/Name.md")
        self.check("A/Source.md", "[x](./Name.md)", "resolved", "A/Name.md")
        self.check("A/Source.md", "[x](../B/Name.md)", "resolved", "B/Name.md")
        self.check("A/Source.md", "[[Same.md]]", "resolved", "Same.md")

    def test_relative_root_suffix_and_percent_encoding(self):
        self.fixture({
            "A/Source.md": "plain",
            "A/C/N.md": "one",
            "C/N.md": "two",
            "A/Fold/Résumé (x).md": "# one two\n中 ^a1",
            "A/Fold/One%20Two.md": "one",
        })
        self.check("A/Source.md", "[test](C/N.md)", "ambiguous")
        self.check("A/Source.md", "[[C/N]]", "resolved", "C/N.md")
        self.check("A/Source.md", "[test](./C/N.md)", "resolved", "A/C/N.md")
        for link in ("[[Fold/Résumé (x)]]", "[x](Fold/Re%CC%81sume%CC%81%20(x).md#one%20two)",
                     r'[x](./Fold/Résumé%20\(x\).md#^a1 "Title")',
                     '[go [1]](<Fold/Résumé (x).md#one two> "title")',
                     "[[A/Fold/Résumé (x)#^a1]]"):
            self.check("A/Source.md", link, "resolved", "A/Fold/Résumé (x).md")
        self.check("A/Source.md", "[x](Fold/One%2520Two.md)", "resolved", "A/Fold/One%20Two.md")
        self.check("A/Source.md", "[x](Fold/One%20Two.md)", "broken")

    def test_outside_paths_urls_attachments_read_nothing(self):
        self.fixture({
            "Source.md": "[website](https://example.invalid/token?secret=abc) "
                         "[test](/Users/someone/private/A.md) ![[private.png|401]] "
                         "[pdf](unknown.pdf#page=1) [missing](ghost.md) "
                         "[x](%2E%2E/out.md) [[ghost#^abc]]",
            "A.md": "local",
        })
        with patch("os.open", side_effect=AssertionError("unexpected read")), \
             patch("builtins.open", side_effect=AssertionError("unexpected read")):
            self.g = LinkGraph(self.snap)
            for target in ("../A.md", "/Users/private/A.md", "file:///A.md",
                           "https://example.invalid/x", "//example.invalid", "javascript:value",
                           "%2f%2fexample.invalid/A.md", "![](file:///A.md)"):
                self.check("Source.md", target, "external")
            for target in ("![[A.pdf#page=4]]", "assets/photo.png", "file.canvas"):
                self.check("Source.md", target, "attachment")
            a = self.g.audit()
            self.assertEqual(a["counts"]["attachment"], 2)
            self.assertEqual(a["counts"]["external"], 3)
            self.assertEqual(a["counts"]["broken"], 2)
            self.assertEqual(a["edges"], 0)
            self.assertNotRegex(json.dumps(a), r"someone|secret|private|example\.invalid")

    def test_origins_and_targets_have_independent_line_anchors(self):
        self.fixture({"A.md": "\ufeff前 [[B#one]]\n", "B.md": "# one\nbody\n"})
        row = self.g.audit()["links"][0]
        self.assertEqual((row["line"], row["column"]), (1, 4))
        self.assertEqual(self.snap.verify(row["origin_anchor"]).path, "A.md")
        self.assertEqual(self.snap.verify(row["anchor"]).path, "B.md")
        row["anchor"]["start"] = 2
        with self.assertRaises(IntegrityError):
            self.snap.verify(row["anchor"])
        original = self.g.audit()["links"][0]
        self.snap.verify(original["anchor"])
        (self.root / "B.md").write_text("changed", encoding="utf-8")
        with self.assertRaises(IntegrityError):
            self.snap.verify(original["anchor"])
        self.catalog.sync(self.root, space="links-test")
        fresh = LinkGraph(self.catalog.load())
        self.assertEqual(fresh.audit()["counts"]["broken"], 1)
        self.assertEqual(fresh.neighbors(self.ids["A.md"]), [])

    def test_empty_and_bad_inputs(self):
        self.fixture({"A.md": "x", "B.md": "", "C.md": "---\naliases: [Empty]\n---\n"})
        for target in ("[[B]]", "Empty"):
            result = self.g.resolve(self.ids["A.md"], target)
            self.assertEqual(result["status"], "resolved")
            self.assertIsNone(result["anchor"])
        for target in ("", "[[", "[]()", "[[\n]]", "X#", "%00", "%FF", "#", None):
            self.check("A.md", target, "invalid")
        self.assertEqual(self.g.resolve("unknown", "A")["status"], "invalid")
        for line in (0, 2, True, -1):
            with self.assertRaises(IntegrityError):
                self.g.location(self.ids["A.md"], line)

    def test_attachment_and_id_collisions_do_not_create_neighbors(self):
        self.fixture({"Doc.md": "[x](#legacy) ![[figure.pdf]]\n",
                      "Other.md": "---\nsource_id: legacy\n---\nBody",
                      "figure.pdf.md": "body"})
        suspect, attachment = self.g.audit()["links"]
        self.assertEqual(suspect["status"], "broken")
        self.assertTrue(suspect["legacy_id_match"])
        self.assertEqual(attachment["status"], "attachment")
        self.assertEqual(self.g.neighbors(self.ids["Doc.md"]), [])
        self.check("Doc.md", "[[figure.pdf.md]]", "resolved", "figure.pdf.md")

    def test_path_aliases_and_repeated_section_names(self):
        self.fixture({"Top/A/S.md": "# Part\n## Same\n# Part\n## Same\n",
                      "Left/Sub/File.md": "abc\n",
                      "Right/Sub/File.md": "abc\n"})
        self.check("Top/A/S.md", "[[Sub/File]]", "ambiguous")
        self.check("Top/A/S.md", "[[Left/Sub/File]]", "resolved", "Left/Sub/File.md")
        self.check("Top/A/S.md", "[[./Sub/File]]", "broken")
        self.check("Top/A/S.md", "[[#Part#Same]]", "ambiguous")
        self.assertIsNone(self.g.location(self.ids["Top/A/S.md"], 4)["wikilink"])

    def test_references_point_to_matching_original_characters(self):
        self.fixture({"A.md": "这里 `示例 [[bad]]` 还有 [[B]]，以及 [`另一个`](B.md)。\n"
                             + "> " * 100 + "[[B]]",
                      "B.md": "正文"})
        refs = self.g.audit()["links"]
        self.assertEqual(len(refs), 3)
        for item, expected in zip(refs, ("[[B]]", "[`另一个`](B.md)", "[[B]]")):
            note = self.snap.verify(item["origin_anchor"])
            line = note.lines[item["line"] - 1]
            self.assertTrue(line.startswith(expected, item["column"] - 1))

    def test_frozen_manifest_keeps_original_id_and_alternate_frontmatter_ids(self):
        self.fixture({"Source.md": "[本地](siyuan://blocks/original-a) [[alternate]]",
                      "A.md": "---\nvaks_id: alternate\nsiyuan_id: old-sy\n---\n正文"})
        manifest = [{"relative_path": name, "doc_id": "original-" + name[:-3].lower(),
                     "source_sha256": digest((self.root / name).read_bytes()), "title": name}
                    for name in ("Source.md", "A.md")]
        (self.root / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        conn = open_db(":memory:")
        self.addCleanup(conn.close)
        frozen = Catalog(conn)
        frozen.sync(self.root, space="export", frozen=True)
        graph = LinkGraph(frozen.load())
        self.assertEqual(graph.neighbors("original-source"), ["original-a"])
        self.assertEqual(graph.audit()["counts"]["resolved"], 2)
        loc = graph.location("original-a", 5)
        self.assertEqual(loc["identity"], "manifest")
        self.assertEqual(loc["source_ids"], {"vaks_id": "alternate", "siyuan_id": "old-sy"})


if __name__ == "__main__":
    unittest.main()
