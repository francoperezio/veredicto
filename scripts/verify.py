"""Run a milestone's automatic checks and print one line per criterion.

    python scripts/verify.py 3            -> milestone 3
    python scripts/verify.py --through 5  -> milestones 1..5

Tests are named test_h<milestone>_<criterion>_<what>, so H3.1 is every test_h3_1_*.
The output is saved to docs/verification/h<N>.txt with the date and git hash.
"""
import datetime
import re
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run(h: int) -> bool:
    flags = ["-rA", "--no-header", "-p", "no:cacheprovider", "-q"]
    out = subprocess.run([sys.executable, "-m", "pytest", "-m", f"h{h}", *flags], cwd=ROOT, capture_output=True, text=True).stdout
    if h in (3, 4, 5, 9):   # extracted functions against the original gs-quant, in its own environment
        out += "\n" + subprocess.run(["uv", "run", "--with", "gs-quant", "pytest", "engine/vendor/tests", "-m", f"h{h} and contrast", *flags],
                                     cwd=ROOT, capture_output=True, text=True).stdout
    crit = defaultdict(lambda: defaultdict(int))
    for status, name in re.findall(r"^(PASSED|FAILED|ERROR|SKIPPED).*?(test_h\d+_\d+\w*)", out, re.M):
        m = re.match(r"test_h(\d+)_(\d+)", name)
        crit[(int(m[1]), int(m[2]))][status] += 1
    git = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
    lines = [f"Milestone H{h} · {datetime.datetime.now(datetime.UTC):%Y-%m-%d %H:%M} UTC · git {git or 'uncommitted'}"]
    ok = bool(crit)
    for (hh, c), st in sorted(crit.items()):
        bad = st["FAILED"] + st["ERROR"]
        if bad:
            verdict, ok = "FAIL", False
        elif st["PASSED"]:
            verdict = "PASS"
        else:
            verdict = "SKIPPED"
        detail = ", ".join(f"{n} {k.lower()}" for k, n in st.items() if n)
        lines.append(f"H{hh}.{c} {verdict} ({detail})")
    skipped = re.findall(r"^SKIPPED \[(\d+)\] [^:]+: (.*)$", out, re.M)
    if not crit and skipped and not re.search(r"\d+ (failed|error)", out):
        # every check of the milestone needs a key this machine does not have: reported as skipped, not as a failure
        lines.append(f"H{h} SKIPPED ({sum(int(n) for n, _ in skipped)} skipped: {skipped[0][1]})")
        ok = True
    elif not crit:
        lines.append("no tests found for this milestone")
    lines += [ln for ln in out.splitlines() if re.match(r"\d+ (passed|failed|skipped)|=+ .*(passed|failed)|\[h\d+", ln)]
    text = "\n".join(lines)
    print(text)
    if not ok:
        print(out[-3000:])
    (ROOT / "docs" / "verification" / f"h{h}.txt").write_text(text + "\n")
    return ok


if __name__ == "__main__":
    args = sys.argv[1:]
    hs = range(1, int(args[1]) + 1) if args[0] == "--through" else [int(args[0])]
    results = [run(h) for h in hs]
    sys.exit(0 if all(results) else 1)
