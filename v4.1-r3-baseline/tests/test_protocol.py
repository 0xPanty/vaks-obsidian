"""Exercise the randomization and double scoring on generated toy answers only."""
import unittest
from pathlib import Path
from unittest.mock import patch
import tempfile
from study import blind
from study.score import score,paired
from vaks.common import read_json,write_json,digest


class Protocol(unittest.TestCase):
    def test_balanced_double_blind_and_checks(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        dest=root/"q"
        out=root/"o"
        home=out/"blind"
        questions=[dict(id=f"X{i:02d}",question="这是虚构问题 "+str(i)) for i in range(48)]
        gold=[dict(expected="甲",constraints="甲",category="test",score_retrieval=i<40,
                   id=q["id"],evidence_groups=[[dict(doc_id="x",start=1,end=1,span_sha256=digest("甲"))]])
                   for i,q in enumerate(questions)]
        docs={"x":({"title":"假文件"},["甲"])}
        write_json(dest/"queries.json",questions)
        write_json(dest/"gold.json",gold)
        for system in blind.READERS:
            write_json(out/(system+".json"),[dict(id=q["id"],hits=[dict(title="假文件",start=1,end=1,text="甲")]) for q in questions])
        with patch.multiple(blind,ROOT=root,HOME=home,DEST=dest,OUT=out,
                            source_lines=lambda:docs,
                            checksums=lambda files:{str(f.relative_to(root)):digest(f.read_bytes()) for f in files},
                            paired=lambda x,y:{"delta":sum(y.values())-sum(x.values())}):
            blind.distribute()
            for file in (home/"read").glob("*.json"):
                rows=read_json(file)
                self.assertEqual(len(rows),12)
                self.assertTrue(all(set(q)=={"id","question","sources"} for q in rows))
                write_json(home/"answers"/file.name,[dict(id=q["id"],answer="甲[S1]",refs=["S1"]) for q in rows])
                self.assertEqual(blind.validate(file.stem)["n"],12)
            for i in range(1,9):
                blind.build_review(i)
            for file in (home/"judge").glob("*.json"):
                grades=[]
                for q in read_json(file):
                    self.assertEqual(len(q["responses"]),6)
                    for ans in q["responses"]:
                        self.assertNotIn("arm",ans)
                        self.assertNotIn("reader",ans)
                        self.assertEqual(ans["cited"][0]["text"],"甲")
                        grades.append(dict(id=q["id"],label=ans["label"],supported=True,
                              complete=file.stem[-1]=="a",abstained=False,overclaim=False,reason="模拟"))
                write_json(home/"grades"/file.name,grades)
            blind.combine()
            r=read_json(out/"answers.json")
            self.assertEqual(len(r["items"]),288)
            self.assertEqual(r["agreement"]["rate"],0)
            self.assertTrue(all(x["all"]["passed"]==0 and x["all"]["split"]==48 for x in r["summary"].values()))
            write_json(home/"answers/R01.json",[])
            with self.assertRaises(ValueError):
                blind.validate("J01a")

    def test_no_missing_middle_escapes(self):
        docs={"x":({"title":"测试"},["甲","除外","乙"])}
        g=[dict(id="q",score_retrieval=True,category="test",
                 evidence_groups=[[dict(doc_id="x",start=1,end=3,span_sha256=digest("甲\n除外\n乙"))]])]
        out=[dict(id="q",hits=[dict(doc_id="x",start=1,end=1,text="甲"),dict(doc_id="x",start=3,end=3,text="乙")])]
        self.assertFalse(score(g,out,docs)["summary"]["evidence_complete"])
        out[0]["hits"][1].update(start=2,text="除外\n乙")
        self.assertTrue(score(g,out,docs)["summary"]["evidence_complete"])
        out[0]["hits"][1].update(text="伪造")
        with self.assertRaises(ValueError):
            score(g,out,docs)

