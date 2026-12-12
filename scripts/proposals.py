#!/usr/bin/env python3
"""The intake of kit proposals: every kitchen's lessons for the plugin, open ones oldest first.

    python3 proposals.py              # open proposals, oldest first (the session-start hook of this repo)
    python3 proposals.py --selftest

A kitchen's retro writes a lesson every kitchen needs to `<kitchen>/retro/kit-proposals.md`, one
`## <title>` each. `PROPOSALS.md` at this repo's root records the outcome of each one, a table row
`| <kitchen> | <title> | landed <sha> |` or `| … | declined: <why> |`. Every proposal without a
row is open. Its age comes from a date in its title, else the kitchen repo's commit that added it.
"""
import glob
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def proposals(kitchens):
    """[(date, kitchen, title)] for every proposal in every kitchen."""
    out = []
    for f in sorted(glob.glob(os.path.join(kitchens, "*", "retro", "kit-proposals.md"))):
        home = os.path.dirname(os.path.dirname(f))
        for title in re.findall(r"^## (.+?)\s*$", open(f).read(), re.M):
            m = re.search(r"\d{4}-\d{2}-\d{2}", title)
            date = m.group(0) if m else subprocess.run(
                ["git", "-C", home, "log", "--reverse", "--format=%as", "-S", title, "--", "retro/kit-proposals.md"],
                capture_output=True, text=True).stdout.split("\n")[0]
            out.append((date or time.strftime("%Y-%m-%d", time.localtime(os.path.getmtime(f))),
                        os.path.basename(home), title))
    return out


def decided(ledger):
    """{(kitchen, title)} with an outcome in the ledger."""
    if not os.path.exists(ledger):
        return set()
    return {(m.group(1), m.group(2)) for m in re.finditer(
        r"^\|\s*([^|]+?)\s*\|\s*(.+?)\s*\|\s*(?:landed|declined)\b", open(ledger).read(), re.M)}


def open_proposals(kitchens, ledger, today=None):
    today = today or time.strftime("%Y-%m-%d")
    days = lambda d: (time.mktime(time.strptime(today, "%Y-%m-%d")) - time.mktime(time.strptime(d, "%Y-%m-%d"))) // 86400
    done = decided(ledger)
    return [f"- {int(days(d))} days · {k}: {t}" for d, k, t in sorted(proposals(kitchens)) if (k, t) not in done]


def selftest():
    import tempfile
    with tempfile.TemporaryDirectory() as t:
        for k, body in (("shop", "# Kit proposals\n\n## 2026-12-01 · base misses a renamed repo\n\nx\n\n"
                                 "## 2026-11-20 · clean crashes on a dangling link\n"),
                        ("game", "## 2026-12-05 · leak-check matches Xcode ids\n")):
            os.makedirs(os.path.join(t, "kitchens", k, "retro"))
            open(os.path.join(t, "kitchens", k, "retro", "kit-proposals.md"), "w").write(body)
        ledger = os.path.join(t, "PROPOSALS.md")
        open(ledger, "w").write("| Kitchen | Proposal | Outcome |\n| --- | --- | --- |\n"
                                "| game | 2026-12-05 · leak-check matches Xcode ids | declined: not every kitchen |\n")
        assert open_proposals(os.path.join(t, "kitchens"), ledger, "2026-12-12") == [
            "- 22 days · shop: 2026-11-20 · clean crashes on a dangling link",
            "- 11 days · shop: 2026-12-01 · base misses a renamed repo"], open_proposals(os.path.join(t, "kitchens"), ledger, "2026-12-12")
    print("selftest ok")


if __name__ == "__main__":
    if sys.argv[1:] == ["--selftest"]:
        sys.exit(selftest())
    lines = open_proposals(os.environ.get("KITCHENS", os.path.expanduser("~/.claude/kitchens")),
                           os.path.join(ROOT, "PROPOSALS.md"))
    if lines:
        print(f"## Kit proposals waiting ({len(lines)}, oldest first; record each outcome in PROPOSALS.md)")
        print("\n".join(lines))
