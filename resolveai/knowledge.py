"""Sparse CPU retrieval over authored lab notes and synthetic postmortems."""

import math
import re
from collections import Counter

# probe, log signature, report terms, playbook, historical evidence
BOOK = {
    "database": (
        "tcp",
        "econnrefused",
        "connect storage",
        "Restore database listener access on TCP 5432",
        "A closed listener rejected every checkout connection.",
    ),
    "timeout": (
        "timing",
        "deadline exceeded",
        "deadline timeout",
        "Restore inventory latency below the 500 ms deadline",
        "Slow stock reads exceeded the gateway budget.",
    ),
    "memory": (
        "runtime",
        "oomkilled",
        "restarting memory",
        "Recycle the leaking worker and monitor heap",
        "Exit 137 coincided with heap saturation.",
    ),
    "configuration": (
        "config",
        "region validation",
        "environment region",
        "Restore the validated EU region setting",
        "A missing region blocked startup validation.",
    ),
    "availability": (
        "replicas",
        "no ready",
        "endpoints replicas",
        "Restore three checkout replicas",
        "A scale event left zero ready workers.",
    ),
    "http": (
        "build",
        "serializer exception",
        "500 deploy",
        "Roll back the checkout serializer to v17",
        "Version 18 failed while encoding responses.",
    ),
    "dependency": (
        "circuit",
        "circuit open",
        "inventory unavailable",
        "Recover inventory and close the circuit",
        "Stock requests failed despite healthy storage.",
    ),
    "pool": (
        "leases",
        "lease wait",
        "queue clients",
        "Release stale database leases",
        "Free slots hit zero while TCP remained reachable.",
    ),
}
ACTIONS = dict(
    zip(
        BOOK,
        [
            "open_port",
            "restore_latency",
            "recycle_heap",
            "restore_region",
            "scale_up",
            "rollback",
            "recover_stock",
            "release_leases",
        ],
        strict=True,
    )
)
DOCS = [
    dict(id=f"{kind}-{i + 1:02}", cause=c, text=f"{c} / {sig} / {terms}. {body}.")
    for i, (c, (_, sig, terms, fix, hist)) in enumerate(BOOK.items())
    for kind, body in [("KB", fix), ("INC", hist.rstrip("."))]
]


def tokens(t):
    return Counter(re.findall(r"[a-z0-9]+", t.lower()))


DF = Counter(word for doc in DOCS for word in tokens(doc["text"]))


def embed(t):
    vec = {
        k: v * math.log(1 + len(DOCS) / DF[k]) for k, v in tokens(t).items() if k in DF
    }
    norm = math.sqrt(sum(v * v for v in vec.values())) or 1
    return {k: v / norm for k, v in vec.items()}


def retrieve(t):
    q = embed(t)
    hits = []
    for d in DOCS:
        score = sum(q.get(k, 0) * v for k, v in embed(d["text"]).items())
        if score:
            hits.append(dict(d, score=round(score, 3)))
    return sorted(hits, key=lambda d: -d["score"])[:4]
