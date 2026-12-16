"""Read-only audit of trial-v1. Python 3.9+, stdlib. See --help for item-level evidence."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import random
import re

if not __debug__:
    raise RuntimeError("Use python3 without -O to enable integrity checks")

ROOT = Path(__file__).resolve().parents[1]
T = ROOT / "results/trial-v1"
B = T / "blind"
U = ROOT / "study/unseen"
ARMS = ("bm25", "pilot", "vaks", "bm25_words", "vaks_words", "vaks_plan")
FLAGS = ("complete", "supported", "overclaim", "abstained")
LABELS = "ABCDEF"
ENGINE = re.compile(r"\b(?:bm25|pilot|vaks)(?:_words|_plan)?\b", re.I)


def load(path):
    return json.loads(path.read_bytes())


def index(rows, *cols):
    keys = (lambda r: tuple(r[c] for c in cols)) if cols else (lambda r: r["id"])
    result = {keys(r): r for r in rows}
    assert len(result) == len(rows), "duplicate identity"
    return result


def check_hashes(manifest, paths):
    # Never open paths provided by packet data.
    assert manifest == {str(p.relative_to(ROOT)): sha256(p.read_bytes()).hexdigest() for p in paths}


def lines(h):
    values = h["text"].split("\n")
    assert len(values) == h["end"] - h["start"] + 1
    return {(h["doc_id"], n, v) for n, v in enumerate(values, h["start"]) if v.strip()}


def visible(hits):
    return set().union(*(lines(h) for h in hits))


def check_sources():
    queries = index(load(U / "queries.json"))
    gold = index(load(U / "gold.json"))
    plan = index(load(U / "assisted.json"))
    words = index(load(U / "terms.json"))
    assert len(queries) == 48 and queries.keys() == gold.keys() == plan.keys() == words.keys()
    assert sum(g["score_retrieval"] for g in gold.values()) == 40
    for i, row in queries.items():
        assert set(row) == {"id", "question"}
        assert words[i] == dict(row, terms=plan[i]["terms"]) and plan[i]["question"] == row["question"]
    results, metrics = {}, {}
    for arm in ARMS:
        path = T / (arm + ".json")
        data = load(T / (arm + ".score.json"))
        check_hashes(data["hashes"], [path, U / "gold.json"])
        results[arm] = index(load(path))
        metrics[arm] = index(data["per_query"])
        assert results[arm].keys() == metrics[arm].keys() == queries.keys()
    return queries, gold, results, metrics


def read_packets(queries, results):
    key = load(B / "key/readers.json")
    rng = random.Random(145078)
    order, arms = list(queries), list(ARMS)
    rng.shuffle(order)
    assert order == key["order"]
    assignments = key["assignments"]
    assert set(assignments) == {f"R{n:02d}" for n in range(1, 25)}
    check_hashes(key["sha256"], [B / "read" / (r + ".json") for r in assignments])
    rows = {}
    for block in range(4):
        ids = order[block * 12:block * 12 + 12]
        offsets = list(range(6)) * 2
        rng.shuffle(offsets)
        rng.shuffle(arms)
        for j in range(6):
            rid = f"R{block * 6 + j + 1:02d}"
            schedule = {i: arms[(j + off) % 6] for i, off in zip(ids, offsets)}
            assert assignments[rid] == schedule
            sent = load(B / "read" / (rid + ".json"))
            replies = index(load(B / "answers" / (rid + ".json")))
            assert set(replies) == set(ids)
            expected = []
            for i, arm in schedule.items():
                answer = replies[i]
                assert set(answer) == {"id", "answer", "refs"}
                hits = results[arm][i]["hits"]
                docs = {f"S{n}": h for n, h in enumerate(hits, 1)}
                display = {s: dict(ref=s, title=h["title"], start=h["start"], end=h["end"], text=h["text"])
                           for s, h in docs.items()}
                expected.append(dict(queries[i], sources=list(display.values())))
                refs = list(dict.fromkeys(answer["refs"] + re.findall(r"\[(S\d+)\]", answer["answer"])))
                response = dict(answer=answer["answer"], refs=refs, unavailable=[s for s in refs if s not in docs],
                                cited=[display[s] for s in refs if s in docs])
                assert (i, arm) not in rows
                rows[i, arm] = dict(reader=rid, response=response, grades={}, hits=hits,
                                    cited=[docs[s] for s in refs if s in docs])
            rng.shuffle(expected)
            assert sent == expected and not ENGINE.search(json.dumps(sent, ensure_ascii=False)), rid
    assert len(rows) == 288
    return order, assignments, rows


def check_judges(order, queries, gold, rows):
    targets = {}
    for batch in range(1, 9):
        ids = order[(batch - 1) * 6:batch * 6]
        for j, side in enumerate("ab"):
            name = f"J{batch:02d}{side}"
            key = load(B / "key" / (name + ".json"))
            path = B / "judge" / (name + ".json")
            readers = {rows[i, m]["reader"] for i in ids for m in ARMS}
            check_hashes(key["sha256"], [path, *(B / "answers" / (r + ".json") for r in readers)])
            grades = index(load(B / "grades" / (name + ".json")), "id", "label")
            assert set(grades) == {(i, l) for i in ids for l in LABELS}
            rng = random.Random(31700 + batch * 13 + j)
            perm = list(ids)
            rng.shuffle(perm)
            packet = load(path)
            assert [p["id"] for p in packet] == perm and set(key["assignments"]) == set(perm)
            for p in packet:
                i = p["id"]
                g = gold[i]
                assert p["question"] == queries[i]["question"]
                assert p["expected"] == g["expected"] and p["constraints"] == g["constraints"]
                assert set(p) == {"id", "question", "expected", "constraints", "reference_groups", "responses"}
                # In this trial each required group contains exactly one acceptable span.
                wanted = []
                assert len(p["reference_groups"]) == len(g["evidence_groups"])
                for (ref,), (span,) in zip(p["reference_groups"], g["evidence_groups"]):
                    assert set(ref) == {"title", "start", "end", "text"}
                    assert (ref["start"], ref["end"]) == (span["start"], span["end"])
                    assert sha256(ref["text"].encode()).hexdigest() == span["span_sha256"]
                    wanted.append(lines(dict(ref, doc_id=span["doc_id"])))
                assert targets.setdefault(i, wanted) == wanted
                arms = list(ARMS)
                rng.shuffle(arms)
                assert len(p["responses"]) == 6 and set(key["assignments"][i]) == set(LABELS)
                for response, label, arm in zip(p["responses"], LABELS, arms):
                    row = rows[i, arm]
                    assert key["assignments"][i][label] == dict(reader=row["reader"], arm=arm)
                    assert response == dict(row["response"], label=label)
                    grade = grades[i, label]
                    assert all(type(grade[f]) is bool for f in FLAGS) and grade["reason"].strip()
                    assert side not in row["grades"]
                    row["grades"][side] = dict(grade, judge=name)
    return targets


def tally(rows, targets, gold, metrics, assignments, queries):
    stored = load(T / "answers.json")
    paths = [B / "answers" / (r + ".json") for r in assignments]
    paths += [B / "grades" / f"J{n:02d}{s}.json" for n in range(1, 9) for s in "ab"]
    check_hashes(stored["hashes"], paths)
    items = index(stored["items"], "id", "arm")
    assert items.keys() == rows.keys()
    contingency = defaultdict(Counter)
    decisions = {}
    invalid, disputes, unmatched = [], [], []
    for key, row in rows.items():
        i, arm = key
        answer, grades = row["response"], row["grades"]
        both = grades["a"], grades["b"]
        if any(both[0][f] != both[1][f] for f in FLAGS):
            disputes.append(key)
        valid = bool(answer["refs"]) and not answer["unavailable"]
        if not valid:
            invalid.append(key)
        for f in FLAGS:
            contingency[f][tuple(g[f] for g in both)] += 1
        free = tuple(g["complete"] and g["supported"] and not g["overclaim"] and not g["abstained"] for g in both)
        pair = tuple(v and valid for v in free)
        contingency["before"][free] += 1
        contingency["after"][pair] += 1
        decisions[key] = all(pair)
        assert pair == tuple(g["complete"] for g in both) and pair == free
        check = dict(id=i, arm=arm, reader=row["reader"], answer=answer["answer"], refs=answer["refs"],
                     unavailable=answer["unavailable"], grades=grades, passed=all(pair), panel_a=pair[0],
                     panel_b=pair[1], split=pair[0] != pair[1], invalid=not valid, category=gold[i]["category"],
                     scored=gold[i]["score_retrieval"], complete=all(g["complete"] for g in both),
                     supported=valid and all(g["supported"] for g in both),
                     either_overclaim=any(g["overclaim"] for g in both),
                     both_overclaim=all(g["overclaim"] for g in both),
                     any_abstain=any(g["abstained"] for g in both),
                     both_abstain=all(g["abstained"] for g in both))
        assert check == items[key], key
        row["shown"] = visible(row["hits"])
        shown_groups = [span <= row["shown"] for span in targets[i]]
        cited = visible(row["cited"])
        row["full"] = all(span <= cited for span in targets[i])
        score = metrics[arm][i]
        assert sum(shown_groups) == score["evidence_groups"] and all(shown_groups) == score["evidence_complete"]
        if decisions[key] and not row["full"]:
            unmatched.append(key)
    print("n, hits, anchors, dated questions:", len(rows), sum(len(r["hits"]) for r in rows.values()),
          sum(map(len, targets.values())), sum(bool(re.search(r"\d+\s*月\s*\d+\s*日", q["question"])) for q in queries.values()))
    for f, data in contingency.items():
        n = sum(data.values())
        agree = data[True, True] + data[False, False]
        a, b = data[True, True] + data[True, False], data[True, True] + data[False, True]
        pe = (a * b + (n - a) * (n - b)) / n ** 2
        k = (agree / n - pe) / (1 - pe)
        print(f, "TT FF TF FT", [data[True, True], data[False, False], data[True, False], data[False, True]],
              "kappa", round(k, 5))
        if f == "after":
            assert stored["agreement"] == dict(n=n, agreements=agree, rate=round(agree / n, 5), kappa=round(k, 5))
    print("disputed items", len(disputes), "invalid", invalid,
          "missing IDs", sum(len(r["response"]["unavailable"]) for r in rows.values()))
    print("accepted without full reference lines", len(unmatched), sorted(unmatched))
    for arm in ARMS:
        total = sum(decisions[i, arm] for i in queries)
        assert total == stored["summary"][arm]["all"]["passed"]
        print(arm, total, "including gaps", sum(decisions[i, arm] for i in queries if not gold[i]["score_retrieval"]))
    for lhs, rhs in [("bm25", "vaks"), ("bm25_words", "vaks_words")]:
        saved = stored["comparisons"][lhs + "__" + rhs]["all"]
        for side, own, other in [("left_only", lhs, rhs), ("right_only", rhs, lhs)]:
            wins = sorted(i for i in queries if decisions[i, own] and not decisions[i, other])
            assert sorted(saved[side]) == wins
            print(own, "only", wins, "all cited:", [i for i in wins if rows[i, own]["full"]])
    for rid, assignment in assignments.items():
        for i, m in assignment.items():
            missing = set.union(*targets[i]) - rows[i, m]["shown"]
            for j, n in assignment.items():
                overlap = missing & rows[j, n]["shown"]
                if overlap:
                    print("same packet, newly visible", rid, i, m, "from", j, n, "lines", sorted(x[1] for x in overlap))


def main():
    parser = argparse.ArgumentParser(description="Verify trial-v1 mappings, masked inputs, citations and final decisions.")
    parser.add_argument("--case", help="Show this item's citations and answer locally, e.g. U03")
    parser.add_argument("--arm", choices=ARMS, help="Restrict --case to one arm")
    args = parser.parse_args()
    queries, gold, results, metrics = check_sources()
    order, assignments, rows = read_packets(queries, results)
    targets = check_judges(order, queries, gold, rows)
    tally(rows, targets, gold, metrics, assignments, queries)
    if args.case:
        i = args.case
        if i not in queries:
            parser.error("unknown item")
        print(queries[i]["question"], gold[i]["expected"], gold[i]["constraints"], sep="\n")
        for arm in ([args.arm] if args.arm else ARMS):
            row = rows[i, arm]
            print(i, arm, row["reader"], row["response"]["answer"], row["grades"], sep="\n")
            for h in row["response"]["cited"]:
                print(h["ref"], h["title"], h["start"], h["end"], h["text"])


if __name__ == "__main__":
    main()
