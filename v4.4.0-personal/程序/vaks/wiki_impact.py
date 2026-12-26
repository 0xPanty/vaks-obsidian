"""Find review candidates. No ranking, model decision, or publishing authority."""
from __future__ import annotations

from collections import Counter, defaultdict, deque
from dataclasses import dataclass
from pathlib import Path

from .source_signals import _words
from .common import canonical, digest
from .links import LinkGraph
from .vault import Snapshot, WORKBENCH_DIRS
from .wiki_start import FEEDBACK_FOLDER

ROLES = dict(zip(WORKBENCH_DIRS, ('idea', 'project', 'release', 'source',
                                 'history', 'skill', 'wiki')))


def role(path):
    if path.startswith(FEEDBACK_FOLDER + '/'):
        return 'feedback'
    return ROLES[path.split('/', 1)[0]]


@dataclass
class Edition:
    snapshot: Snapshot
    status: dict[str, str]
    bodies: dict[str, str]

    def manifest(self):
        return {p: [note.sha, self.status[p]] for p, note in self.snapshot.notes.items()}


def _references(edition):
    """Use existing Obsidian link parsing, including invisible text and ambiguity rules."""
    graph = LinkGraph(edition.snapshot)
    links, problems, spans = {}, [], {}
    occurrences = Counter()
    for item in graph.audit()['links']:
        path, line = item['origin_id'], item['line']
        if item['status'] != 'resolved':
            if item['status'] in ('broken', 'ambiguous', 'invalid'):
                problems.append(dict(path=path, line=line, status=item['status']))
            continue
        target = item['doc_id']
        if role(path) == 'source' or (target == path and item['kind'] == 'file'):
            continue
        start, end = graph.target_span(item)
        key = target, start, end
        if key not in spans:
            note = edition.snapshot.notes[target]
            # A changed effective date or scope constrains even an unchanged paragraph.
            spans[key] = digest(canonical([edition.status[target], note.lines[:note.front_end],
                                           graph.heading_path(target, start), note.lines[start-1:end]]))
        # Pair an unchanged citation even when another section gained lines.
        anchor = path, item['origin_anchor']['excerpt_sha256'], item['column']
        occurrences[anchor] += 1
        links[anchor, occurrences[anchor]] = (target, start, end, spans[key], line)
    return links, problems


def _replaced(edition, changed):
    """An edited successor can matter even if its predecessor was already flagged."""
    by_id = defaultdict(list)
    for path, note in edition.snapshot.notes.items():
        if role(path) == 'source' and note.meta.get('vaks_id'):
            by_id[note.meta['vaks_id']].append(path)
    causes = {}
    todo = deque((p, p) for p in sorted(changed) if p in edition.bodies and role(p) == 'source')
    while todo:
        path, cause = todo.popleft()
        prior = edition.snapshot.notes[path].meta.get('supersedes', [])
        for key in prior if isinstance(prior, list) else [prior]:
            for old in by_id.get(key, ()):
                if old not in causes and old != path:
                    causes[old] = cause
                    todo.append((old, cause))
    return causes


def _impact(before, after, changed):
    new, problems = _references(after)
    if not before.snapshot.generation or not changed:
        return [], problems
    old, _ = _references(before)
    rows = {}
    # A predecessor flagged because its successor changed is not the root cause.
    seeds = {p for p in changed if before.bodies.get(p) != after.bodies.get(p)
             or {before.status.get(p), after.status.get(p)} != {'source_candidate', 'supersession_review'}}
    # Traverse each edition separately. A removed link still matters, but never
    # manufacture a transitive route from edges that never coexisted.
    for version, links, other in (('current', new, old), ('previous', old, new)):
        replaced = _replaced(after if version == 'current' else before, seeds)
        back = defaultdict(lambda: defaultdict(list))
        pending = deque()
        seen = set()

        def enqueue(edge, cause):
            if edge not in seen:
                seen.add(edge)
                pending.append((edge, cause))

        for key, (target, start, end, sha, _) in links.items():
            back[target][start, end].append(key)
            peer = other.get(key)
            # A previously resolved citation can become ambiguous even though its
            # old target was not edited. Treat loss/retargeting as reviewable.
            if target in replaced or peer is None or peer[0] != target or (target in changed and peer[3] != sha):
                enqueue(key, replaced.get(target, target))
        while pending:
            key, source = pending.popleft()
            (path, _, column), _ = key
            line = links[key][4]
            if path in after.bodies:
                action = 'review_before_reuse' if role(path) == 'release' else 'review'
                rows.setdefault((key, links[key][0]), dict(
                    path=path, role=role(path), line=line, via=links[key][0],
                    trigger=source, location_version=version, action=action))
            spans = back[path]
            for start, end in list(spans):
                if start <= line <= end:
                    for parent in spans.pop((start, end)):
                        enqueue(parent, source)
    return sorted(rows.values(), key=lambda r: (r['path'], r['line'], r['via'])), problems


def _leads(previous, current, changes, impacts, limit=5):
    """A separate bounded list of lexical hints for possibly *new* dependencies."""
    seeds = [c['path'] for c in changes if c['role'] in ('source', 'feedback')
             and c['after'] in ('source_candidate', 'feedback')]
    if not seeds:
        return [], 0
    skipped = {i['path'] for i in impacts}
    words = set()
    for path in seeds:
        note = current.snapshot.notes[path]
        prior = previous.snapshot.notes.get(path)
        lines = note.lines[note.front_end:]
        if (prior and previous.status[path] == current.status[path]
                and prior.lines[:prior.front_end] == note.lines[:note.front_end]):
            # Exclude identical rows, never delete a repeated line from the vault.
            # Removed conditions matter as much as new ones for this comparison.
            old, new = Counter(prior.lines[prior.front_end:]), Counter(lines)
            delta = list(old - new) + list(new - old)
            if delta:
                lines = delta
        words.update(_words('\n'.join(lines)))
    candidates = []
    for path, note in current.snapshot.notes.items():
        if path in skipped or role(path) not in ('wiki', 'project', 'release', 'idea', 'skill'):
            continue
        overlap = words.intersection(_words(Path(path).stem + '\n' +
                                            '\n'.join(note.lines[note.front_end:])))
        if overlap:
            candidates.append((-len(overlap), path, sorted(overlap)[:4]))
    return [dict(path=p, role=role(p), terms=shared) for _, p, shared
            in sorted(candidates)[:limit]], max(0, len(candidates) - limit)


def compare(before, after):
    old, new = before.manifest(), after.manifest()
    changes = []
    for path in sorted(set(old) | set(new)):
        if old.get(path) == new.get(path):
            continue
        op = 'added' if path not in old else 'removed' if path not in new else 'updated'
        changes.append(dict(path=path, role=role(path), op=op, before=before.status.get(path),
                            after=after.status.get(path), old_sha=old[path][0] if path in old else None,
                            new_sha=new[path][0] if path in new else None))
    impacts, warnings = _impact(before, after, {c['path'] for c in changes})
    for path, state in after.status.items():
        if role(path) == 'source' and state != 'source_candidate':
            warnings.append(dict(path=path, status=state))
    leads, omitted = _leads(before, after, changes, impacts) if before.snapshot.generation else ([], 0)
    return dict(changes=changes, impacts=impacts, leads=leads, omitted_leads=omitted,
                warnings=warnings, fact_authority=False)
