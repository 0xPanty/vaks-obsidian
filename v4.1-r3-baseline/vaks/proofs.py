"""Evaluate explicit evidence dependencies. No text parsing or source verification."""
from __future__ import annotations

from collections.abc import Iterable
from graphlib import CycleError, TopologicalSorter


def _identifier(value: str) -> str:
    if (not isinstance(value, str) or not value or value.strip() != value
            or not value.isprintable()):
        raise ValueError("证明节点和来源族需要非空、无首尾空白的单行 ID")
    return value


def _order(proofs: dict[str, list[list[str]]]) -> list[str]:
    """Validate the entire graph, including unused alternatives, before evaluation."""
    if not isinstance(proofs, dict):
        raise ValueError("证明图必须是字典")
    graph = TopologicalSorter()
    for node, branches in proofs.items():
        _identifier(node)
        if not isinstance(branches, list) or not branches:
            raise ValueError("每个派生节点至少需要一条证明分支")
        for branch in branches:
            if not isinstance(branch, list) or not branch:
                raise ValueError("每条证明分支至少需要一个条件")
            graph.add(node, *(_identifier(ref) for ref in branch))
    try:
        return [node for node in graph.static_order() if node in proofs]
    except CycleError as exc:
        raise ValueError("证明关系不能成环") from exc


def _check_dependencies(proofs, dependencies):
    if not isinstance(dependencies, dict):
        raise ValueError("复核依据必须是字典")
    for node, parents in dependencies.items():
        if node not in proofs or not isinstance(parents, dict):
            raise ValueError("复核依据缺少对应判断")
        inputs = {ref for branch in proofs[node] for ref in branch}
        for parent, expected in parents.items():
            if parent not in proofs or parent not in inputs:
                raise ValueError("复核依据必须来自直接上游判断")
            if (not isinstance(expected, list) or not expected
                    or any(_identifier(key) in proofs for key in expected)
                    or sorted(set(expected)) != expected):
                raise ValueError("复核依据需要已排序且不重复的原始依据 ID 列表")


def evaluate(proofs: dict[str, list[list[str]]], leaves: dict[str, dict], *,
             dependencies: dict[str, dict[str, list[str]]] | None = None) -> dict[str, dict]:
    """Each branch requires all its inputs. One complete branch suffices.

    Unknown leaves supply no support. Keep revoked originals as invalid leaves
    so even a copy with a different ID cannot reactivate the same source family.
    Optional dependencies pin a direct parent's reviewed root IDs per child.
    A mismatch disables only the branches using that parent. Unpinned inputs
    depend on the current proof alone.
    """
    order = _order(proofs)
    if dependencies is None:
        dependencies = {}
    _check_dependencies(proofs, dependencies)
    if not isinstance(leaves, dict):
        raise ValueError("原始依据必须是字典")
    blocked = set()
    for leaf, record in leaves.items():
        if _identifier(leaf) in proofs:
            raise ValueError("同一 ID 不能同时表示原始依据和派生节点")
        if (not isinstance(record, dict) or record.keys() != {"family", "valid"}
                or type(record["valid"]) is not bool):
            raise ValueError("每条原始依据必须包含来源族 family 和布尔值 valid")
        family = _identifier(record["family"])
        if not record["valid"]:
            blocked.add(family)

    # Presence here means at least one complete proof rooted in live sources.
    support = {key: {key} for key, record in leaves.items() if record["family"] not in blocked}
    result = {}
    for node in order:
        # Each parent already reflects any changes further upstream.
        changed = {parent for parent, expected in dependencies.get(node, {}).items()
                   if result[parent]["roots"] != expected}
        active, roots = [], set()
        for index, branch in enumerate(proofs[node]):
            if all(ref in support and ref not in changed for ref in branch):
                active.append(index)
                for ref in branch:
                    roots.update(support[ref])
        if active:
            support[node] = roots
        result[node] = dict(valid=bool(active), active_branches=active, roots=sorted(roots),
                            families=sorted({leaves[key]["family"] for key in roots}))
    return result


def affected(proofs: dict[str, list[list[str]]], changed: Iterable[str]) -> list[str]:
    """Return all strict descendants, even through inactive alternatives, sorted by ID.

    This is a structural traversal of the full DAG. The caller must include all
    affected old and new family members in changed, since no leaf table is supplied.
    """
    order = _order(proofs)
    if isinstance(changed, (str, bytes)):
        raise ValueError("变更节点需要 ID 集合或序列")
    try:
        dirty = {_identifier(node) for node in changed}
    except TypeError as exc:
        raise ValueError("变更节点需要可迭代的 ID") from exc
    downstream = []
    for node in order:
        if any(ref in dirty for branch in proofs[node] for ref in branch):
            dirty.add(node)
            downstream.append(node)
    return sorted(downstream)
