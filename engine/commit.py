"""The commitment: what gets hashed and written to Solana before the final period runs."""
import hashlib
import json

MEMO_PREFIX = "veredicto:v1:"


def merkle_root(hashes: list[str]) -> str:
    """Merkle root (SHA-256) of the sorted, distinct rule hashes explored before freezing."""
    nodes = [bytes.fromhex(h) for h in sorted(set(hashes))]
    if not nodes:
        return hashlib.sha256(b"").hexdigest()
    while len(nodes) > 1:
        if len(nodes) % 2:
            nodes.append(nodes[-1])
        nodes = [hashlib.sha256(nodes[i] + nodes[i + 1]).digest() for i in range(0, len(nodes), 2)]
    return nodes[0].hex()


def build(rule_sha256: str, snapshot: str, engine: str, final_from: str, final_to: str, seed: int,
          attempt_n: int, explored: list[str]) -> dict:
    return {"v": "veredicto.commit.v1", "rule_sha256": rule_sha256, "snapshot": snapshot, "engine": engine,
            "final_period": {"from": final_from, "to": final_to}, "seed": int(seed), "attempt_n": int(attempt_n),
            "explored_root": merkle_root(explored)}


def canonical(commit: dict) -> str:
    """RFC 8785 for this object: only strings and integers, so sorted keys and no spaces is enough."""
    return json.dumps(commit, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256(commit: dict) -> str:
    return hashlib.sha256(canonical(commit).encode()).hexdigest()


def memo(commit: dict) -> str:
    return MEMO_PREFIX + sha256(commit)
