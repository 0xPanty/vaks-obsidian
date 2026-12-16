"""Synthetic structural tests only. No vault, index, or model involved."""
from itertools import product
import unittest

from vaks.proofs import affected, evaluate


def source(family, valid=True):
    return {"family": family, "valid": valid}


EMPTY = dict(valid=False, active_branches=[], roots=[], families=[])


class ProofTests(unittest.TestCase):
    def test_reviewed_parent_changes_only_its_branches(self):
        proofs = {
            "D": [["A", "B"], ["C"]],
            "F": [["D", "X"], ["E"], ["D"]],
            "G": [["F"], ["Y"]],
            "H": [["G"]],
            "unbound": [["D"]],
        }
        leaves = {k: source(k) for k in "ABCEXY"}
        pins = {"F": {"D": list("ABC")}, "G": {"F": list("ABCEX")}, "H": {"G": list("ABCEXY")}}
        self.assertEqual(evaluate(proofs, leaves, dependencies=pins), evaluate(proofs, leaves))
        leaves["B"]["valid"] = False
        result = evaluate(proofs, leaves, dependencies=pins)
        for node, root in (("D", "C"), ("F", "E"), ("G", "Y")):
            self.assertEqual(result[node], dict(valid=True, active_branches=[1],
                                                roots=[root], families=[root]))
        self.assertEqual(result["H"], EMPTY)
        self.assertEqual(result["unbound"]["roots"], ["C"])
        self.assertEqual(evaluate(proofs, leaves, dependencies=None)["F"]["active_branches"], [0, 1, 2])

    def test_root_identity_and_per_child_review(self):
        proofs = {"D": [["copy"]], "old": [["D"]], "new": [["D"]]}
        leaves = {"copy": source("family"), "original": source("family")}
        pins = {"old": {"D": ["original"]}, "new": {"D": ["copy"]}}
        result = evaluate(proofs, leaves, dependencies=pins)
        self.assertEqual(result["old"], EMPTY)
        self.assertEqual(result["new"]["roots"], ["copy"])

    def test_invalid_dependency_bindings(self):
        proofs = {"D": [["A", "B"]], "F": [["D"]], "other": [["A"]]}
        for pins in ([], {"missing": {}}, {"F": []}, {"F": {"other": ["A"]}},
                     {"F": {"A": ["A"]}}, {"F": {"D": []}}, {"F": {"D": ["A", "A"]}},
                     {"F": {"D": ["B", "A"]}}, {"F": {"D": ["D"]}},
                     {"F": {"D": [None]}}, {"F": {"D": "A"}}):
            with self.subTest(pins=pins), self.assertRaises(ValueError):
                evaluate(proofs, {}, dependencies=pins)

    def test_deep_re_review_preserves_independent_proofs_at_each_level(self):
        chain = {str(i): [[str(i-1)], ["A"]] for i in range(4000, 0, -1)}
        chain["0"] = [["A"], ["B"]]
        pins = {str(i): {str(i-1): ["A", "B"]} for i in range(1, 4001)}
        result = evaluate(chain, {"A": source("a")}, dependencies=pins)
        self.assertTrue(all(result[str(i)]["active_branches"] == [1] for i in range(1, 4001)))
        self.assertEqual(result["4000"]["roots"], ["A"])

    def test_independent_notice_preserves_conclusion_and_refreshes_citations(self):
        proofs = {"F": [["D", "E"]], "D": [["A", "B"], ["C"]]}
        leaves = {key: source(key) for key in "ABCE"}
        self.assertEqual(evaluate(proofs, leaves)["D"],
                         dict(valid=True, active_branches=[0, 1], roots=list("ABC"), families=list("ABC")))
        leaves["B"]["valid"] = False
        self.assertEqual(evaluate(proofs, leaves), {
            "D": dict(valid=True, active_branches=[1], roots=["C"], families=["C"]),
            "F": dict(valid=True, active_branches=[0], roots=["C", "E"], families=["C", "E"]),
        })
        leaves["C"]["valid"] = False
        self.assertEqual(evaluate(proofs, leaves), {"D": EMPTY, "F": EMPTY})

    def test_copy_shares_family_even_when_original_is_not_referenced(self):
        proofs = {"D": [["copy"], ["second", "copy"]], "F": [["D"]]}
        leaves = {key: source("original") for key in ["copy", "second", "original"]}
        self.assertEqual(evaluate(proofs, leaves)["D"],
                         dict(valid=True, active_branches=[0, 1], roots=["copy", "second"],
                              families=["original"]))
        leaves["original"]["valid"] = False
        self.assertEqual(evaluate(proofs, leaves), {"D": EMPTY, "F": EMPTY})
        self.assertEqual(affected(proofs, leaves.keys()), ["D", "F"])

    def test_unresolved_inputs_and_repeated_paths(self):
        proofs = {"F": [["D", "other"], ["D", "A"]], "D": [["A", "missing"], ["A"]]}
        expected = dict(valid=True, active_branches=[1], roots=["A"], families=["family"])
        self.assertEqual(evaluate(proofs, {"A": source("family")}), {"D": expected, "F": expected})
        self.assertEqual(evaluate(proofs, {}), {"D": EMPTY, "F": EMPTY})
        self.assertEqual(affected(proofs, ["missing"]), ["D", "F"])
        self.assertEqual(affected(proofs, ["D"]), ["F"])
        self.assertEqual(affected(proofs, ["absent"]), [])
        self.assertEqual(evaluate({}, {}), {})

    def test_invalid_data_rejected_before_any_results(self):
        for proofs in [None, [], {"": [["A"]]}, {"D": []}, {"D": [[]]}, {"D": ["A"]},
                       {"D": [["A"], []]}, {"D": [[None]]}, {"D": [[" "]]}, {"D": [["A\nB"]]},
                       {"D": [["D"]]}, {"D": [["A"], ["F"]], "F": [["D"]]},
                       {"D": [["A"]], "X": [["Y"]], "Y": [["X"]]}]:
            with self.subTest(proofs=proofs):
                with self.assertRaises(ValueError):
                    evaluate(proofs, {"A": source("a")})
                with self.assertRaises(ValueError):
                    affected(proofs, [])
        for leaves in [None, [], {"D": source("a")}, {1: source("a")}, {"A": None},
                       {"A": {}}, {"A": {"valid": True}}, {"A": source("a", 1)},
                       {"A": source("a", "false")}, {"A": source(" a")}, {"A": source("")},
                       {"A": {**source("a"), "ambiguous": True}}]:
            with self.subTest(leaves=leaves), self.assertRaises(ValueError):
                evaluate({"D": [["A"]]}, leaves)
        for changed in [None, "A", b"A", ["A", None]]:
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                affected({}, changed)

    def test_no_fanout_cap_and_stable_order(self):
        fan = {f"d{i}": [["root"]] for i in range(1100)}
        proofs = {"unrelated": [["other"]], "end": [list(fan)], **fan}
        want = sorted([*fan, "end"])
        self.assertEqual(affected(proofs, iter(["root", "root"])), want)
        self.assertEqual(affected(dict(reversed(proofs.items())), ["root"]), want)
        self.assertEqual(affected(proofs, ["d0", "root"]), want)
        self.assertTrue(evaluate(proofs, {"root": source("A")})["end"]["valid"])
        self.assertEqual(evaluate(proofs, {})["end"], EMPTY)

    def test_deeper_than_recursion_limit(self):
        chain = {str(i): [[str(i - 1)]] for i in range(4000, 0, -1)}
        self.assertEqual(evaluate(chain, {"0": source("seed")})["4000"]["roots"], ["0"])
        self.assertEqual(affected(chain, ["0"]), sorted(chain))
        chain["0"] = [["4000"]]
        with self.assertRaises(ValueError):
            evaluate(chain, {})

    def test_invalidation_against_exhaustive_rebuild(self):
        # Independently expand all alternatives into complete sets of source IDs.
        proofs = {"Y": [["X", "E"], ["B"]], "X": [["A", "B"], ["C"]], "Z": [["P"]]}
        witnesses = {"X": [["AB"], ["C"]], "Y": [["ABE", "CE"], ["B"]], "Z": [["P"]]}
        families = dict(A="a", B="b", C="c", E="e", P="b")

        def rebuild(flags):
            live = {k for k in flags if flags[k]}
            if not (flags["B"] and flags["P"]):
                live -= {"B", "P"}
            result = {}
            for node, branches in witnesses.items():
                active, roots = [], set()
                for i, alternatives in enumerate(branches):
                    ready = [set(row) for row in alternatives if set(row) <= live]
                    if ready:
                        active.append(i)
                        roots.update(*ready)
                result[node] = dict(valid=bool(active), active_branches=active, roots=sorted(roots),
                                    families=sorted({families[k] for k in roots}))
            return result

        for bits in product([False, True], repeat=len(families)):
            flags = dict(zip(families, bits))
            initial = rebuild(flags)
            for key in flags:
                after = {**flags, key: not flags[key]}
                rows = {k: source(families[k], value) for k, value in after.items()}
                recalculated = evaluate(proofs, rows)
                self.assertEqual(recalculated, rebuild(after))
                changed = [k for k in families if families[k] == families[key]]
                refreshed = initial.copy()
                for node in affected(proofs, changed):
                    refreshed[node] = recalculated[node]
                self.assertEqual(refreshed, rebuild(after))
