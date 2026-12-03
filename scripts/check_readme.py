"""H12.2: the README has every section the submission asks for. Exit code 1 lists what is missing."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HEADINGS = ["Installation", "How CoinGecko API is used", "How Solana is used", "MCP server", "Phase 2", "Credits", "Screenshots"]


def problems(text: str, root: Path = ROOT) -> list[str]:
    out = [f"missing section: {h}" for h in HEADINGS if not re.search(rf"^##+ {re.escape(h)}\s*$", text, re.M)]
    images = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", text)
    if not 2 <= len(images) <= 4:
        out.append(f"expected 2 to 4 screenshots, found {len(images)}")
    out += [f"screenshot not in the repo: {i}" for i in images if not (root / i).is_file()]
    if ".env.example" not in text or not (root / ".env.example").is_file():
        out.append(".env.example is not mentioned or does not exist")
    mcp = re.search(r"^## MCP server\n(.*?)(?=^## )", text, re.M | re.S)
    steps = re.findall(r"^\d+\. ", mcp[1], re.M) if mcp else []
    if not 1 <= len(steps) < 5:
        out.append(f"the MCP connection must be under 5 numbered steps, found {len(steps)}")
    if "make demo-offline" not in text:
        out.append("no offline run in the installation steps")
    if "December 1" not in text:
        out.append("does not say what was built since December 1")
    return out


if __name__ == "__main__":
    found = problems((ROOT / "README.md").read_text())
    print("\n".join(found) if found else f"README ok: {', '.join(HEADINGS)}")
    sys.exit(1 if found else 0)
