#!/usr/bin/env python3
"""Pick the base a new order cooks from, so orders handed off but not merged never collide.

    python3 handoff.py base <repo> <home branch> <ORDERS> <ticket.md>...
    python3 handoff.py landed <repo> <home branch> <branch>
    python3 handoff.py open <KITCHEN_HOME>
    python3 handoff.py clean <KITCHEN_HOME> [<NNNN>]
    python3 handoff.py ready <KITCHEN_HOME> <NNNN>
    python3 handoff.py unfinished <KITCHEN_HOME>
    python3 handoff.py round <KITCHEN_HOME> <ticket id>
    python3 handoff.py review <KITCHEN_HOME> <ticket id>
    python3 handoff.py attack <KITCHEN_HOME> <ticket id> [recheck]
    python3 handoff.py dry-run <KITCHEN_HOME> <ticket id>
    python3 handoff.py status <KITCHEN_HOME> <NNNN> <draft|approved|parked|handed off|rejected>
    python3 handoff.py --selftest

The kitchen hands each order off as one product-named branch with one commit, and the project
decides when to push or merge it. Each handoff is recorded in `$ORDERS/<NNNN>-handoff/<repo
name>/branch` (one line: the branch name). `base` reads those records for this repo, skips the
branches already in the home branch, and compares what each open one changed with the Owns of the
new order's tickets:

- no overlap: prints the home branch (cook in parallel, merge in any order);
- overlap with branches that build on one another: prints the newest (stack on it);
- overlap with branches where none builds on the others: prints a floor, one merge commit of their
  tips made without a worktree (signed when the repo signs), then a line `floor of: <branches>`.
  The order cooks on the floor and its handoff builds on every one of them, so it never waits
  for a merge;
- those branches change the same lines, so no floor merges them: exit 3, the order waits until one
  of them lands.

`open` lists every handoff of the kitchen not yet in its repo's home branch (the Repos table of
kitchen.md gives each repo's path and home branch), one line each:
`- <repo>: <branch> on <base> · <summary path> · tasted: <verdict>`. The session-start brief
prints it, so a new session knows what waits to be shipped. A record whose repo or branch is gone
is skipped.

The kitchen hands off before the pass, so the owner's verdict comes later, in
`$ORDERS/<NNNN>-handoff/tasted` (one word): `approved`, `changes` (the handoff stays open and the
next order stacks on it), `rejected`, `none` (nothing to taste) or `untasted` (landed, the owner let it go). No file yet: `waiting`. A
rejected handoff is no longer open: `open` and `base` skip it, so nothing stacks on it.

`clean` removes what a delivered order leaves behind, once every handoff of the order is in its
home branch: each `evidence/` and `scenarios/` folder and every log, image, video or archive
under `$ORDERS/<NNNN>-*/`, and the order's worktrees under `worktrees/<NNNN>*` (a worktree with
uncommitted changes is kept and named). The paperwork stays (tickets, plates, verdicts, gates,
summaries: small, and retros read them). `$ORDERS/<NNNN>-handoff/cleaned` marks it done. With
`<NNNN>` it cleans that order now, landed or not (a rejected order). The session-start hook runs
it, so an order is cleaned in the first session after its merge.

A handoff records its commit in `.../<repo name>/commit` too: a project that deletes the branch
on merge (`gh pr merge -d`) leaves the commit, so landing is still seen.

`ready` exits 1, naming each, when a plate of the order does not say `done` (blocked, paused) or
has no reviewer verdict beside it: the out step never hands such an order off.

`unfinished` lists each landed order (one `clean` marked) still missing the owner's verdict (or,
with no verdict or `none`, handed off with a plate not done), its retro (`retro/<NNNN>*.md`, or
`$ORDERS/<NNNN>-handoff/retro` naming a catch-up retro) or its spec status (still `draft` or
`approved`). The session-start brief prints it. The verdict `untasted` records an order the owner
lets go without tasting.

`round` exits 1 when the ticket's next fix round would pass the cap of 2 (it counts the
verdicts: the first review plus one per round), so the expediter stops and brings a re-spec.
The station runs it too, before a fix run, and parks when refused. `review` exits 1 once the
ticket has MAX_ROUNDS + 1 verdicts (the reviewer writes no more); `attack` exits 1 once it has an
`attack-*.md` (one attack per order), and `attack ... recheck` once it has a `recheck-*.md` or no
attack yet. Each agent runs its own check, so a limit holds whatever the expediter does.

`dry-run` exits 1 unless the ticket's last `taster-<round>.md` starts `facts: 0 · decisions: 0`
or it had 3 rounds: no ticket is dispatched untasted, the ticket that is its own spec included.

`status` rewrites the Status line of `specs/<NNNN>-*.md`, so no step sets it by hand.

`landed` exits 0 when the branch's change is in the home branch, 1 when not. A squash merge keeps
a one-commit branch's patch, so `git cherry` sees it even though the commit ids differ.
Exit 2: bad usage or git failed.
"""
import glob
import importlib.util
import os
import re
import subprocess
import sys

_spec = importlib.util.spec_from_file_location(
    "ownership_check", os.path.join(os.path.dirname(os.path.abspath(__file__)), "ownership-check.py"))
oc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(oc)


def git(repo, *a):
    return subprocess.run(["git", "-C", repo, *a], check=True, capture_output=True, text=True).stdout


def repo_name(repo):
    common = os.path.realpath(os.path.join(repo, git(repo, "rev-parse", "--git-common-dir").strip()))
    return os.path.basename(os.path.dirname(common))


def landed(repo, home, branch):
    return not any(l.startswith("+") for l in git(repo, "cherry", home, branch).splitlines())


def owns_of(repo, tickets):
    roots = {os.path.realpath(l[len("worktree "):])
             for l in git(repo, "worktree", "list", "--porcelain").splitlines() if l.startswith("worktree ")}
    owns, excl = [], []
    for t in tickets:
        text = open(t).read()
        o, e = oc.owns_from_ticket(text)
        # the ticket's own worktree, not cut yet when the base is picked: its absolute Owns live there
        rs = roots | set(re.findall(r"\*\*Worktree:\*\*\s*`([^`]+)`", text))
        owns += [p for r in rs for p in oc.relative_to_repo(o, r)]
        excl += [p for r in rs for p in oc.relative_to_repo(e, r)]
    return owns, excl


def tasted(order_folder):
    """The owner's verdict on a handoff: approved, changes, rejected, none, or waiting."""
    f = os.path.join(order_folder, "tasted")
    return (open(f).read().strip() or "waiting") if os.path.exists(f) else "waiting"


def floor_of(repo, tips):
    """One merge commit of every tip, made without a worktree and signed when the repo signs.
    None when two of the tips change the same lines."""
    sign = ["-S"] if git(repo, "config", "--bool", "--default", "false", "commit.gpgsign").strip() == "true" else []
    floor = tips[0]
    for tip in tips[1:]:
        merged = subprocess.run(["git", "-C", repo, "merge-tree", "--write-tree", floor, tip], capture_output=True, text=True)
        if merged.returncode == 1:
            return None
        if merged.returncode:
            raise subprocess.CalledProcessError(merged.returncode, merged.args, merged.stdout, merged.stderr)
        floor = git(repo, "commit-tree", *sign, merged.stdout.split()[0], "-p", floor, "-p", tip,
                    "-m", "Build on " + ", ".join(tips)).strip()
    return floor


def pick_base(repo, home, orders, tickets):
    """(home, []), (the one branch to stack on, []), (a floor commit, [the branches it merges]),
    or (None, [the branches that conflict])."""
    owns, excl = owns_of(repo, tickets)
    names = {repo_name(repo)}          # the folder's name, and the one the kitchen's Repos table gives it
    if os.path.exists(os.path.join(os.path.dirname(orders), "kitchen.md")):
        names |= {n for n, path, _ in repos_of(os.path.dirname(orders)).values()
                  if os.path.basename(os.path.realpath(path)) in names}
    open_branches = []
    for rec in sorted(r for n in names for r in glob.glob(os.path.join(orders, "*-handoff", n, "branch"))):
        b = open(rec).read().strip()
        if b and tasted(os.path.dirname(os.path.dirname(rec))) != "rejected" and record_landed(os.path.dirname(rec), repo, home) is False:
            open_branches.append(b)
    hit = [b for b in open_branches
           if any(oc.owned(p, owns) and not oc.owned(p, excl)
                  for p in git(repo, "diff", "--name-only", "--no-renames", f"{home}...{b}").split())]
    if not hit:
        return home, []
    tips = [t for t in hit if not any(t != b and subprocess.run(
        ["git", "-C", repo, "merge-base", "--is-ancestor", t, b]).returncode == 0 for b in hit)]
    if len(tips) == 1:
        return tips[0], []
    floor = floor_of(repo, tips)
    return (floor, tips) if floor else (None, tips)


def repos_of(home):
    """{repo name or folder name: (name, path, home branch)} from kitchen.md's Repos table."""
    import re
    repos = {}
    for m in re.finditer(r"^\|\s*([^|`]+?)\s*\|\s*`([^`]+)`\s*\|\s*`([^`]+)`\s*\|", open(os.path.join(home, "kitchen.md")).read(), re.M):
        repos[m.group(1)] = repos[os.path.basename(m.group(2).rstrip("/"))] = (m.group(1), m.group(2), m.group(3))
    return repos


def record_landed(folder, path, branch_home):
    """True / False for one handoff record, None when neither its branch nor its commit is there."""
    for name in ("branch", "commit"):
        f = os.path.join(folder, name)
        ref = open(f).read().strip() if os.path.exists(f) else ""
        if ref:
            try:
                return landed(path, branch_home, ref)
            except subprocess.CalledProcessError:
                continue
    return None


LEFTOVER_DIRS = {"evidence", "scenarios"}
LEFTOVER_EXT = (".log", ".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".mp4", ".mov", ".webm", ".gz", ".zip")


def clean_order(home, number):
    """Remove one order's leftovers; returns a summary line, or None when there was nothing."""
    import shutil
    files = size = 0
    for folder in glob.glob(os.path.join(home, "orders", f"{number}-*")):
        for d, dirs, names in os.walk(folder, topdown=True):
            for x in [x for x in dirs if x in LEFTOVER_DIRS]:
                for dd, _, nn in os.walk(os.path.join(d, x)):
                    files += len(nn); size += sum(os.lstat(os.path.join(dd, n)).st_size for n in nn)   # a dangling link too
                shutil.rmtree(os.path.join(d, x)); dirs.remove(x)
            for n in names:
                if n.lower().endswith(LEFTOVER_EXT):
                    size += os.lstat(os.path.join(d, n)).st_size; files += 1; os.remove(os.path.join(d, n))
    kept, removed = [], 0
    for wt_root in glob.glob(os.path.join(home, "worktrees", f"{number}*")):
        for gitfile in glob.glob(os.path.join(wt_root, "*", ".git")):
            wt = os.path.dirname(gitfile)
            try:
                common = git(wt, "rev-parse", "--git-common-dir").strip()
                main_repo = os.path.dirname(os.path.realpath(os.path.join(wt, common)))
                git(main_repo, "worktree", "remove", wt); removed += 1
            except subprocess.CalledProcessError:
                kept.append(wt)
        for d, _, _ in sorted(os.walk(wt_root), key=lambda w: -len(w[0])):
            if not os.listdir(d):
                os.rmdir(d)
    if not (files or removed or kept):
        return None
    line = f"- order {number}: removed {files} file(s) ({size / 1e6:.1f} MB), {removed} worktree(s)"
    return line + (f"; kept {len(kept)} with uncommitted changes: " + ", ".join(kept) if kept else "")


def clean(home, number=None):
    """Clean every delivered order not yet cleaned (or just `number`). Returns the summary lines.
    One at a time: every session start runs it, and sessions in many worktrees start together."""
    import fcntl
    os.makedirs(os.path.join(home, "orders"), exist_ok=True)
    with open(os.path.join(home, "orders", ".clean-lock"), "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return _clean(home, number)


def _clean(home, number):
    import time
    out = []
    if number:
        numbers = [number]
    else:
        repos, numbers = repos_of(home), []
        for folder in sorted(glob.glob(os.path.join(home, "orders", "*-handoff"))):
            records = [r for r in glob.glob(os.path.join(folder, "*")) if os.path.isdir(r)]
            if os.path.exists(os.path.join(folder, "cleaned")) or not records:
                continue
            states = [record_landed(r, repos[os.path.basename(r)][1], repos[os.path.basename(r)][2])
                      if os.path.basename(r) in repos else None for r in records]
            if all(states):
                numbers.append(os.path.basename(folder)[:-len("-handoff")])
    for n in numbers:
        line = clean_order(home, n)
        if line:
            out.append(line)
        os.makedirs(os.path.join(home, "orders", f"{n}-handoff"), exist_ok=True)
        open(os.path.join(home, "orders", f"{n}-handoff", "cleaned"), "w").write(time.strftime("%Y-%m-%d") + "\n")
    return out


def open_handoffs(home):
    """Lines for the handoffs of this kitchen not yet in their repo's home branch."""
    import re
    repos = repos_of(home)
    out = []
    for rec in sorted(glob.glob(os.path.join(home, "orders", "*-handoff", "*", "branch"))):
        folder = os.path.dirname(rec)
        if os.path.basename(folder) not in repos:
            continue
        name, path, branch_home = repos[os.path.basename(folder)]
        b = open(rec).read().strip()
        verdict = tasted(os.path.dirname(folder))
        if not b or verdict == "rejected" or record_landed(folder, path, branch_home) is not False:   # landed, gone or dropped
            continue
        summary = os.path.join(folder, "summary.md")
        m = os.path.exists(summary) and re.search(r"\*\*Builds on:\*\*\s*(`[^`]+`(?:,\s*`[^`]+`)*)", open(summary).read())
        on = m.group(1).replace("`", "") if m else branch_home
        out.append(f"- {name}: {b} on {on} · {summary} · tasted: {verdict}")
    return out


STATUSES = ("draft", "approved", "parked", "handed off", "rejected")


def ready(home, number):
    """(True, []) when every plate of the order says done and has a verdict beside it;
    else (False, ['<folder>: <status, or no review>'])."""
    import re
    bad = []
    for p in sorted(glob.glob(os.path.join(home, "orders", f"{number}-*", "plate.md"))):
        m = re.search(r"\*\*Status:\*\*\s*`?([a-z]+)", open(p).read())
        if not m or m.group(1) != "done":
            bad.append(f"{os.path.basename(os.path.dirname(p))}: {m.group(1) if m else 'no status'}")
        elif not glob.glob(os.path.join(os.path.dirname(p), "verdict-*.md")):
            bad.append(f"{os.path.basename(os.path.dirname(p))}: no review")
    return not bad, bad


MAX_ROUNDS = 2


def fix_round(home, ticket_id):
    """(allowed, the round's number). Each review writes one verdict, so the next round is the count
    of verdicts. Rounds sent back before any review (ownership, leak) write none and don't count."""
    n = len(glob.glob(os.path.join(home, "orders", ticket_id, "verdict-*.md")))
    return n <= MAX_ROUNDS, n


def review_allowed(home, ticket_id):
    """(allowed, verdicts so far). The first review plus one per fix round: MAX_ROUNDS + 1 in all."""
    n = len(glob.glob(os.path.join(home, "orders", ticket_id, "verdict-*.md")))
    return n < MAX_ROUNDS + 1, n


def attack_allowed(home, ticket_id, recheck=False):
    """(allowed, the file that decides it). One attack per order; then at most one re-check of its
    findings (`recheck-<sha>.md`), never before the attack."""
    first = lambda pat: (sorted(glob.glob(os.path.join(home, "orders", ticket_id, pat))) or [None])[0]
    attack = first("attack-*.md")
    if not recheck:
        return attack is None, attack and os.path.basename(attack)
    done = first("recheck-*.md")
    if done:
        return False, os.path.basename(done)
    return attack is not None, attack and os.path.basename(attack)


def dry_run(home, ticket_id):
    """(True, last line) when the ticket's last taster round asked nothing or it had 3 rounds;
    else (False, why)."""
    files = glob.glob(os.path.join(home, "orders", ticket_id, "taster-*.md"))
    if not files:
        return False, "no taster file"
    last = max(files, key=lambda f: int(re.sub(r"\D", "", os.path.basename(f)) or 0))
    head = open(last).readline().strip()
    clean = re.match(r"facts:\s*0\s*·\s*decisions:\s*0\b", head)
    return bool(clean) or len(files) >= 3, f"{os.path.basename(last)[:-3]}: {head}"


def spec_of(home, number):
    specs = sorted(glob.glob(os.path.join(home, "specs", f"{number}-*.md")))
    return specs[0] if specs else None


def set_status(home, number, status):
    """Rewrite the spec's Status line to `status`. False when the order has no spec."""
    import re
    if status not in STATUSES:
        raise ValueError(f"status must be one of: {', '.join(STATUSES)}")
    spec = spec_of(home, number)
    if not spec:
        return False
    text, n = re.subn(r"^(- )?\*\*Status:\*\*.*$", lambda m: f"{m.group(1) or ''}**Status:** {status}",
                      open(spec).read(), count=1, flags=re.M)
    open(spec, "w").write(text)
    return n == 1


def unfinished(home):
    """Lines for each landed order still missing the owner's verdict, its retro or its spec status.
    Landed = `clean` marked it, so no git runs here."""
    import re
    out = []
    for folder in sorted(glob.glob(os.path.join(home, "orders", "[0-9][0-9][0-9][0-9]-handoff"))):
        if not os.path.exists(os.path.join(folder, "cleaned")):
            continue
        n, miss = os.path.basename(folder)[:4], []
        verdict = tasted(folder)
        if verdict == "waiting":
            miss.append("no verdict")
        if verdict in ("waiting", "none"):
            miss += [f"plate {b}" for b in ready(home, n)[1]]
        if not (os.path.exists(os.path.join(folder, "retro")) or glob.glob(os.path.join(home, "retro", f"{n}*.md"))):
            miss.append("no retro")
        spec = spec_of(home, n)
        m = spec and re.search(r"\*\*Status:\*\*\s*`?(draft|approved)", open(spec).read())
        if m:
            miss.append(f"spec says {m.group(1)}")
        if miss:
            out.append(f"- {n}: " + " · ".join(miss))
    return sorted(out, key=lambda l: "no verdict" not in l and "plate " not in l)   # the owner's first


def selftest():
    import shutil
    import tempfile
    os.environ.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t",
                      GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="commit.gpgsign", GIT_CONFIG_VALUE_0="false")
    env = dict(os.environ)
    with tempfile.TemporaryDirectory() as t:
        repo, orders = os.path.join(t, "shop"), os.path.join(t, "orders")
        sh = lambda *a: subprocess.run(["git", "-C", repo, *a], check=True, capture_output=True, env=env)

        def commit(branch, path, base=None):
            if base:
                sh("switch", "-q", "-c", branch, base)
            os.makedirs(os.path.dirname(os.path.join(repo, path)), exist_ok=True)
            open(os.path.join(repo, path), "w").write(branch)
            sh("add", "."); sh("commit", "-qm", branch)

        def handoff(n, branch):
            os.makedirs(os.path.join(orders, f"{n}-handoff", "shop"), exist_ok=True)
            open(os.path.join(orders, f"{n}-handoff", "shop", "branch"), "w").write(branch + "\n")

        def ticket(*owns):
            p = os.path.join(t, "ticket-" + "-".join(o.replace("/", "_") for o in owns) + ".md")
            open(p, "w").write("- **Owns (may write):** " + ", ".join(f"`{o}`" for o in owns) + "\n")
            return p

        os.makedirs(repo); subprocess.run(["git", "init", "-q", "-b", "main", repo], check=True)
        commit("main", "README.md")
        commit("invoice-export", "src/invoice/export.js", "main"); handoff("0001", "invoice-export")
        commit("invoice-email", "src/invoice/email.js", "invoice-export"); handoff("0002", "invoice-email")
        commit("cart-badge", "src/cart/badge.js", "main"); handoff("0003", "cart-badge")
        sh("switch", "-q", "main")
        base = lambda *owns: pick_base(repo, "main", orders, [ticket(*owns)])
        open(os.path.join(t, "kitchen.md"), "w").write(
            f"| Repo | Absolute path | Default branch |\n| --- | --- | --- |\n| shop | `{repo}` | `main` |\n")
        open(os.path.join(orders, "0002-handoff", "shop", "summary.md"), "w").write("**Builds on:** `invoice-export`\n")
        assert [l.split(" · ")[0] for l in open_handoffs(t)] == [
            "- shop: invoice-export on main", "- shop: invoice-email on invoice-export", "- shop: cart-badge on main"], open_handoffs(t)
        assert all(l.endswith(" · tasted: waiting") for l in open_handoffs(t)), open_handoffs(t)
        open(os.path.join(orders, "0003-handoff", "tasted"), "w").write("approved\n")
        assert open_handoffs(t)[2].endswith(" · tasted: approved"), open_handoffs(t)
        assert base("src/profile") == ("main", []), base("src/profile")                  # disjoint
        assert base("src/cart") == ("cart-badge", []), base("src/cart")                  # one overlap
        assert base("src/invoice") == ("invoice-email", []), base("src/invoice")         # a chain: the tip
        # two independent stacks: a floor merges their tips, so the order never waits for a merge
        floor, tips = base("src")
        assert tips == ["invoice-email", "cart-badge"], tips
        assert git(repo, "rev-list", "--parents", "-n1", floor).split()[1:] == [
            git(repo, "rev-parse", t).strip() for t in tips], "the floor's parents are the tips"
        assert set(git(repo, "ls-tree", "-r", "--name-only", floor).split()) >= {
            "src/invoice/export.js", "src/invoice/email.js", "src/cart/badge.js"}
        commit("cart-invoice", "src/cart/invoice.js", floor); handoff("0007", "cart-invoice"); sh("switch", "-q", "main")
        open(os.path.join(orders, "0007-handoff", "shop", "summary.md"), "w").write(
            "**Builds on:** `invoice-email`, `cart-badge`\n")
        assert "- shop: cart-invoice on invoice-email, cart-badge" in [l.split(" · ")[0] for l in open_handoffs(t)]
        shutil.rmtree(os.path.join(orders, "0007-handoff"))
        # two handoffs that change the same lines: no floor, the order waits
        commit("theme-dark", "src/theme.css", "main"); handoff("0005", "theme-dark")
        commit("theme-light", "src/theme.css", "main"); handoff("0006", "theme-light"); sh("switch", "-q", "main")
        assert base("src/theme.css") == (None, ["theme-dark", "theme-light"]), base("src/theme.css")
        for n in ("0005", "0006"):
            shutil.rmtree(os.path.join(orders, f"{n}-handoff"))
        assert base("src", "!src/cart") == ("invoice-email", [])                         # an exclusion
        # the project squash-merges the first handoff: it lands, its stack stays open
        sh("merge", "--squash", "invoice-export"); sh("commit", "-qm", "Export invoices")
        assert landed(repo, "main", "invoice-export") and not landed(repo, "main", "invoice-email")
        assert base("src/invoice") == ("invoice-email", [])
        for p in ("0003-web/evidence/web-1/badge/01-open.png", "0003-web/evidence/web-1/result.json",
                  "0003-web/server.log", "0003-web/plate.md", "0003-web/verdict-abc.md", "0002-web/evidence/x.png"):
            os.makedirs(os.path.dirname(os.path.join(orders, p)), exist_ok=True)
            open(os.path.join(orders, p), "w").write("x" * 100)
        sh("worktree", "add", "-q", os.path.join(t, "worktrees", "0003-web", "shop"), "cart-badge")
        assert clean(t) == [], clean(t)                                                  # nothing landed yet
        assert os.path.exists(os.path.join(orders, "0003-web", "server.log"))
        sh("merge", "--squash", "cart-badge"); sh("commit", "-qm", "Cart badge")
        lines = clean(t)
        assert [l.split(":")[0] for l in lines] == ["- order 0003"] and "1 worktree" in lines[0], lines
        assert sorted(os.listdir(os.path.join(orders, "0003-web"))) == ["plate.md", "verdict-abc.md"]
        assert not os.path.exists(os.path.join(t, "worktrees", "0003-web"))
        assert os.path.exists(os.path.join(orders, "0002-web", "evidence", "x.png"))    # its stack is still open
        assert clean(t) == []                                                            # done once
        assert os.path.exists(os.path.join(orders, "0001-handoff", "cleaned"))           # landed, nothing to remove
        assert base("src/cart") == ("main", []), base("src/cart")                        # landed: home again
        # a rejected handoff is dropped: nothing stacks on it and the brief stops listing it
        commit("cart-total", "src/cart/total.js", "main"); handoff("0004", "cart-total"); sh("switch", "-q", "main")
        assert base("src/cart") == ("cart-total", []), base("src/cart")
        open(os.path.join(orders, "0004-handoff", "tasted"), "w").write("rejected\n")
        assert base("src/cart") == ("main", []), base("src/cart")
        assert all("cart-total" not in l for l in open_handoffs(t)), open_handoffs(t)
        assert [l.split(" · ")[0] for l in open_handoffs(t)] == ["- shop: invoice-email on invoice-export"]
        # the project deletes the branch on merge: the recorded commit still shows it landed
        open(os.path.join(orders, "0002-handoff", "shop", "commit"), "w").write(
            subprocess.run(["git", "-C", repo, "rev-parse", "invoice-email"], capture_output=True, text=True).stdout)
        sh("merge", "--squash", "invoice-email"); sh("commit", "-qm", "Email invoices")
        sh("branch", "-D", "invoice-email")
        assert open_handoffs(t) == []
        assert base("src/invoice") == ("main", []), base("src/invoice")                  # gone branch: no crash
        assert [l.split(":")[0] for l in clean(t)] == ["- order 0002"]
        assert not os.path.exists(os.path.join(orders, "0002-web", "evidence"))
        # a rejected order is cleaned by its number, landed or not
        os.makedirs(os.path.join(orders, "0009-web", "evidence")); open(os.path.join(orders, "0009-web", "evidence", "a.mp4"), "w").write("v")
        assert [l.split(":")[0] for l in clean(t, "0009")] == ["- order 0009"]
        # a landed order stays listed until it has the owner's verdict, its retro and its spec status
        os.makedirs(os.path.join(t, "specs")); os.makedirs(os.path.join(t, "retro"))
        spec = os.path.join(t, "specs", "0003-cart-badge.md")
        open(spec, "w").write("# 0003 · Cart badge\n\n- **Status:** approved\n- **Greenfield:** no\n")
        open(os.path.join(orders, "0002-web", "plate.md"), "w").write("- **Status:** blocked (waits for a VM)\n")
        open(os.path.join(orders, "0002-handoff", "tasted"), "w").write("none\n")
        assert unfinished(t) == [
            "- 0001: no verdict · no retro",
            "- 0002: plate 0002-web: blocked · no retro",                               # handed off blocked
            "- 0009: no verdict · no retro",
            "- 0003: no retro · spec says approved"], unfinished(t)
        assert not ready(t, "0002")[0] and ready(t, "0002")[1] == ["0002-web: blocked"]  # never handed off
        assert set_status(t, "0003", "handed off") and "- **Status:** handed off\n- **Greenfield:**" in open(spec).read()
        open(os.path.join(t, "retro", "0003.md"), "w").write("retro")
        open(os.path.join(orders, "0002-handoff", "retro"), "w").write("catch-up-2026-12-12.md\n")
        open(os.path.join(orders, "0002-handoff", "tasted"), "w").write("untasted\n")       # the owner said so
        assert [l.split(":")[0] for l in unfinished(t)] == ["- 0001", "- 0009"], unfinished(t)
        open(os.path.join(orders, "0002-web", "plate.md"), "w").write("- **Status:** done (fix round 2)\n")
        assert ready(t, "0002") == (False, ["0002-web: no review"])                      # never reviewed
        open(os.path.join(orders, "0002-web", "verdict-abc.md"), "w").write("v")
        assert ready(t, "0002") == (True, [])
        # kit proposals (uzumaki, 2026-12-01/09/11): the kitchen names the repo apart from its folder,
        # a ticket's Owns are absolute paths in a worktree not cut yet, an attack leaves a dangling link
        commit("pill", "src/pill.js", "main"); sh("switch", "-q", "main")
        os.makedirs(os.path.join(orders, "0010-handoff", "shop-flow"))
        open(os.path.join(orders, "0010-handoff", "shop-flow", "branch"), "w").write("pill\n")
        open(os.path.join(t, "kitchen.md"), "w").write(f"| shop-flow | `{repo}` | `main` |\n")
        assert base("src/pill.js") == ("pill", []), base("src/pill.js")
        wt = os.path.join(t, "worktrees", "0011-web", "shop")
        open(os.path.join(t, "ticket-abs.md"), "w").write(
            f"- **Worktree:** `{wt}`: your only working directory\n- **Owns (may write):** `{wt}/src/**`\n")
        assert pick_base(repo, "main", orders, [os.path.join(t, "ticket-abs.md")]) == ("pill", [])
        os.makedirs(os.path.join(orders, "0012-web", "evidence", "attack"))
        os.symlink("../outside/newkey", os.path.join(orders, "0012-web", "evidence", "attack", "access-key"))
        os.symlink("gone.txt", os.path.join(orders, "0012-web", "server.log"))
        assert [l.split(":")[0] for l in clean(t, "0012")] == ["- order 0012"]
        assert os.listdir(os.path.join(orders, "0012-web")) == []
        # at most 2 fix rounds: the first review plus one verdict per round, so a third verdict ends it
        os.makedirs(os.path.join(orders, "0020-api"))
        for sha in ("aaa", "bbb"):
            open(os.path.join(orders, "0020-api", f"verdict-{sha}.md"), "w").write("v")
            assert fix_round(t, "0020-api")[0]
        open(os.path.join(orders, "0020-api", "verdict-ccc.md"), "w").write("v")
        assert fix_round(t, "0020-api") == (False, 3)
        # the agents check for themselves: a fourth review and a second attack are refused
        assert review_allowed(t, "0020-api") == (False, 3)
        os.remove(os.path.join(orders, "0020-api", "verdict-ccc.md"))
        assert review_allowed(t, "0020-api") == (True, 2)
        assert attack_allowed(t, "0020-api") == (True, None)
        assert attack_allowed(t, "0020-api", recheck=True) == (False, None)                # nothing to re-check yet
        open(os.path.join(orders, "0020-api", "attack-aaa.md"), "w").write("a")
        assert attack_allowed(t, "0020-api") == (False, "attack-aaa.md")
        assert attack_allowed(t, "0020-api", recheck=True) == (True, "attack-aaa.md")
        open(os.path.join(orders, "0020-api", "recheck-ccc.md"), "w").write("r")
        assert attack_allowed(t, "0020-api", recheck=True) == (False, "recheck-ccc.md")    # one re-check only
        assert main(["h", "attack", t, "0020-api"]) == 1 and main(["h", "review", t, "0020-api"]) == 0
        # a ticket cooks only once the taster has nothing left to ask, or after its 3 rounds
        assert dry_run(t, "0020-api") == (False, "no taster file")
        taste = lambda r, line: open(os.path.join(orders, "0020-api", f"taster-{r}.md"), "w").write(line + "\nQ1 · ...\n")
        taste(1, "facts: 2 · decisions: 0")
        assert dry_run(t, "0020-api") == (False, "taster-1: facts: 2 · decisions: 0")
        taste(2, "facts: 0 · decisions: 0")
        assert dry_run(t, "0020-api")[0]
        taste(2, "facts: 1 · decisions: 1"); taste(3, "facts: 1 · decisions: 0")
        assert dry_run(t, "0020-api")[0]                                                 # 3 rounds: the loop ends
    print("selftest ok")


def main(argv):
    if argv[1:] == ["--selftest"]:
        return selftest()
    try:
        if len(argv) >= 6 and argv[1] == "base":
            b, tips = pick_base(argv[2], argv[3], argv[4], argv[5:])
            if b:
                print(b)
                if tips:
                    print("floor of: " + ", ".join(tips))
                return 0
            print("conflict: these open handoffs change the same lines, so no floor merges them: " + ", ".join(tips))
            return 3
        if len(argv) == 3 and argv[1] == "open":
            for line in open_handoffs(argv[2]):
                print(line)
            return 0
        if len(argv) in (3, 4) and argv[1] == "clean":
            for line in clean(argv[2], argv[3] if len(argv) == 4 else None):
                print(line)
            return 0
        if len(argv) == 3 and argv[1] == "unfinished":
            for line in unfinished(argv[2]):
                print(line)
            return 0
        if len(argv) == 4 and argv[1] == "ready":
            ok, bad = ready(argv[2], argv[3])
            for line in bad:
                print(f"not done: {line}")
            return 0 if ok else 1
        if len(argv) == 4 and argv[1] == "round":
            ok, n = fix_round(argv[2], argv[3])
            print(f"fix round {n}: go" if ok else f"refused: fix rounds used up ({n - 1} of {MAX_ROUNDS}), the order parks for a re-spec")
            return 0 if ok else 1
        if len(argv) == 4 and argv[1] == "review":
            ok, n = review_allowed(argv[2], argv[3])
            print(f"review {n + 1}: go" if ok else f"refused: review limit reached ({n} verdicts), the order parks")
            return 0 if ok else 1
        if len(argv) in (4, 5) and argv[1] == "attack" and argv[4:] in ([], ["recheck"]):
            recheck = len(argv) == 5
            ok, f = attack_allowed(argv[2], argv[3], recheck)
            if ok:
                print(f"re-check of {f}: go, confirm its findings only" if recheck else "attack: go")
            elif recheck:
                print(f"refused: one re-check per order, already done ({f})" if f and f.startswith("recheck-") else "refused: no attack to re-check")
            else:
                print(f"refused: one attack per order, already done ({f})")
            return 0 if ok else 1
        if len(argv) == 4 and argv[1] == "dry-run":
            ok, why = dry_run(argv[2], argv[3])
            print(("tasted: " if ok else "not tasted, never dispatch it: ") + why)
            return 0 if ok else 1
        if len(argv) >= 5 and argv[1] == "status":
            if set_status(argv[2], argv[3], " ".join(argv[4:])):
                return 0
            print(f"no spec with a Status line: {argv[2]}/specs/{argv[3]}-*.md", file=sys.stderr); return 1
        if len(argv) == 5 and argv[1] == "landed":
            ok = landed(*argv[2:5])
            print("landed" if ok else "not landed"); return 0 if ok else 1
    except subprocess.CalledProcessError as e:
        print(e.stderr.strip() if e.stderr else e, file=sys.stderr); return 2
    print(__doc__); return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
