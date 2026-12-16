"""Offline multilingual retrieval. Only explicit preparation downloads public assets.

Representations depend on the complete batch for this dynamic INT8 model. We keep
query batches at one and key every document batch by all its members, in order.
"""
from __future__ import annotations
import os
import sys
import time
import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from .common import ROOT, DEFAULT_RUN, DEFAULT_DATA, IntegrityError, canonical, digest, open_db, read_json, transaction, write_json
from .blocks import Passage, UNIT_VERSION, collect
from .vault import Snapshot, Catalog

MODEL = ROOT / "models/e5"
DIM = 384
BATCH = 5
LIMIT = 448
MODEL_SHA = "dd476dd0c2514e9b9be83aeb3853fac0763e0bdf4a71645407587d77c48a2d88"
TOK_SHA = "0b44a9d7b51c3c62626640cda0e2c2f70fdacdc25bbbd68038369d14ebdf4c39"
ONNX = MODEL / "model_qint8_avx512_vnni.onnx"
TOKENIZER = MODEL / "tokenizer.json"
SPEC = "e5small:" + digest(canonical([MODEL_SHA, TOK_SHA, BATCH, LIMIT, UNIT_VERSION, "prefix-v1-avg-mask-l2"]))


class Encoder:
    def __init__(self, threads: int = 2):
        os.environ.setdefault("RAYON_NUM_THREADS", "2")
        os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
        from tokenizers import Tokenizer
        import onnxruntime as ort
        for path, expected in ((ONNX, MODEL_SHA), (TOKENIZER, TOK_SHA)):
            import hashlib
            with path.open("rb") as f:
                h = hashlib.file_digest(f, "sha256").hexdigest()
            if h != expected:
                raise IntegrityError("model artifact fingerprint mismatch")
        opt = ort.SessionOptions()
        opt.intra_op_num_threads = threads
        opt.inter_op_num_threads = 1
        opt.add_session_config_entry("session.intra_op.allow_spinning", "0")
        opt.add_session_config_entry("session.inter_op.allow_spinning", "0")
        self.model = ort.InferenceSession(str(ONNX), opt, providers=["CPUExecutionProvider"])
        self.tok = Tokenizer.from_file(str(TOKENIZER))
        self.tok.enable_padding(pad_id=1, pad_token="<pad>")
        self.tok.enable_truncation(max_length=LIMIT)
        self.truncated = 0

    def embed(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, DIM), np.float32)
        batch = self.tok.encode_batch(texts)
        self.truncated += sum(bool(x.overflowing) for x in batch)
        ids = np.array([x.ids for x in batch], dtype="int64")
        mask = np.array([x.attention_mask for x in batch], dtype="int64")
        out, = self.model.run(["last_hidden_state"], dict(
            input_ids=ids, attention_mask=mask, token_type_ids=np.zeros_like(ids)))
        out *= mask[:, :, None].astype(np.float32)
        pooled = out.sum(axis=1) / mask.sum(axis=1, keepdims=True).astype(np.float32)
        norm = np.linalg.norm(pooled, axis=1, keepdims=True)
        if not np.isfinite(norm).all() or (norm <= 0).any() or pooled.shape != (len(texts), DIM):
            raise IntegrityError("invalid vector representation")
        return (pooled / norm).astype("<f4")

    def query(self, question: str):
        return self.embed(["query: " + question])[0]


def batches(snapshot: Snapshot, ps: list[Passage]):
    groups = defaultdict(list)
    for idx, p in enumerate(ps):
        groups[p.doc_id].append(idx)
    for doc_id, indexes in groups.items():
        document = snapshot.notes[doc_id]
        inputs = {i: ps[i].text_for_model(document) for i in indexes}
        # Avoid excessive padding. Grouping never depends on other documents.
        def length(i):
            text = inputs[i]
            return len(text) + 2 * (len(text.encode())-len(text)) // 2
        indexes.sort(key=length)
        for j in range(0, len(indexes), BATCH):
            subset = indexes[j:j+BATCH]
            texts = [inputs[i] for i in subset]
            key = digest(canonical([SPEC, texts]))
            yield key, subset, texts


def unpack(row, count: int):
    if row is None:
        return None
    raw = row["data"]
    if len(raw) != count * DIM * 4 or digest(raw) != row["sha"]:
        raise IntegrityError("invalid or corrupt embedding cache")
    vec = np.frombuffer(raw, dtype="<f4").reshape(count, DIM)
    if not np.isfinite(vec).all() or (np.abs(np.linalg.norm(vec, axis=1) - 1) > .002).any():
        raise IntegrityError("invalid vector values")
    return vec


def prepare(snapshot: Snapshot, ps: list[Passage], path: Path, *, threads=2, progress=None, encode=None) -> dict:
    start = time.monotonic()
    db = open_db(path)
    db.execute("""CREATE TABLE IF NOT EXISTS embeddings(
        key TEXT PRIMARY KEY, spec TEXT NOT NULL, sha TEXT NOT NULL, data BLOB NOT NULL)""")
    new = known = done = 0
    pending = []
    def flush():
        if pending:
            with transaction(db):
                db.executemany("INSERT OR IGNORE INTO embeddings VALUES(?,?,?,?)", pending)
            pending.clear()
        if progress:
            progress(dict(new=new, reused=known, processed=done, total=len(ps),
                          wall_seconds=round(time.monotonic()-start, 2)))
    try:
        for key, indices, texts in batches(snapshot, ps):
            row = db.execute("SELECT sha,data FROM embeddings WHERE key=? AND spec=?", (key, SPEC)).fetchone()
            if unpack(row, len(texts)) is not None:
                known += len(indices)
            else:
                if encode is None:
                    encode = Encoder(threads)
                vec = encode.embed(texts)
                raw = vec.tobytes()
                pending.append((key, SPEC, digest(raw), raw))
                new += len(indices)
            done += len(indices)
            if len(pending) >= 12:
                flush()
        flush()
    finally:
        db.close()
    return dict(new=new, reused=known, count=len(ps), dims=DIM, batch=BATCH, spec=SPEC,
                corpus=snapshot.fingerprint, truncated_in_new=encode.truncated if encode else 0,
                wall_seconds=round(time.monotonic()-start, 4), cache_bytes=path.stat().st_size)


class DenseIndex:
    def __init__(self, snapshot: Snapshot, ps: list[Passage], path: Path, encoder: Encoder | None = None):
        db = open_db(path, readonly=True)
        self.matrix = np.empty((len(ps), DIM), dtype=np.float32)
        try:
            for key, indices, texts in batches(snapshot, ps):
                row = db.execute("SELECT sha,data FROM embeddings WHERE key=? AND spec=?", (key, SPEC)).fetchone()
                vec = unpack(row, len(indices))
                if vec is None:
                    raise IntegrityError("embeddings missing for this revision")
                self.matrix[indices] = vec
        finally:
            db.close()
        self.encoder = encoder or Encoder()

    def scores(self, text: str) -> np.ndarray:
        # Accumulate in double precision. Avoid vendor matmul flags and
        # keep the result independent of hardware-specific BLAS reductions.
        q=self.encoder.query(text)
        return np.einsum("ij,j->i", self.matrix, q, dtype=np.float64, optimize=False).astype(np.float32)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", type=Path, default=DEFAULT_RUN)
    parser.add_argument("--threads",type=int,default=3)
    args = parser.parse_args()
    os.umask(0o077)
    db = open_db(args.run / "catalog.sqlite")
    s = Catalog(db).load()
    db.close()
    ps = collect(s)
    print("passages",len(ps), "notes",len(s.notes), flush=True)
    def progress(data):
        write_json(args.run / "vector-progress.json", data)
        if data["processed"] % 1000 < 60:
            print(canonical(data), flush=True)
    result = prepare(s, ps, args.run / "vectors.sqlite", progress=progress, threads=args.threads)
    write_json(args.run / "vector-summary.json", result)
    print(canonical(result))

