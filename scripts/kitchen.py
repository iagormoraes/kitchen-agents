#!/usr/bin/env python3
"""Kitchen lookup and the owner guard, shared by the plugin's hooks.

    kitchen.py find <dir>     print "<kitchen home>\\t<root>" of the kitchen covering <dir>; exit 1 if none
    kitchen.py cooking <home> print "<order id>\t<worktree>" for each station still cooking: its ticket
                              names a Worktree that exists and its plate isn't done
    kitchen.py check <home>   exit 1 when a repo in <home>/kitchen.md lies outside its Root (every
                              station's repo must be under the root, or the hook never finds the kitchen)
    kitchen.py guard          PreToolUse hook: stdin is the hook JSON. Denies Edit/Write/MultiEdit/
                              NotebookEdit (1) inside the kitchen plugin itself, from a session a
                              kitchen covers (a project session never changes the plugin), (2) in
                              Claude's session memory (~/.claude/projects/*/memory/) from such a
                              session (a rule lives in House rules or the project's docs), and (3) on
                              a path an active owner ticket owns (the owner cooks it). For Bash, it
                              denies a destructive command that names one of the kitchen's Owner
                              resources (kitchen.md "## Owner resources"), and from a kitchen:* agent
                              (agent_type in the hook input) a push, pull request or release
                              A free session (KITCHEN_ROLE=free, set by whatever starts the session) is also denied every
                              kitchen:* skill and agent, any Edit/Write in its kitchen home, and a shell
                              command that names the home and writes
    kitchen.py prompt         UserPromptSubmit hook: blocks a typed /kitchen:* in a free session
    kitchen.py --selftest

Kitchens live in ${KITCHENS:-~/.claude/kitchens}/<name>/kitchen.md, each with a line
`- **Root:** \\`<absolute path>\\``. A folder belongs to the kitchen whose root is the longest match.
An owner ticket is `$KITCHEN_HOME/orders/<id>/ticket.md` with `**Station:** owner`; it is active until
its plate says `**Status:** done`, and it stops guarding when `$ORDERS/<id>/takeover` exists (the
owner said "take over"). Its Owns are read by ownership-check.py's parser: relative paths are
under the ticket's `**Repo:**`, `!path` tokens are exclusions (the test files the sous-chef writes).
"""
import fnmatch
import glob
import importlib.util
import json
import os
import re
import subprocess
import sys

sys.dont_write_bytecode = True   # importing ownership-check.py must not leave a __pycache__ behind
HERE = os.path.dirname(os.path.abspath(__file__))
KIT = os.path.realpath(os.environ.get("KITCHEN_KIT") or os.path.dirname(HERE))   # the plugin folder
_spec = importlib.util.spec_from_file_location("ownership_check", os.path.join(HERE, "ownership-check.py"))
oc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(oc)


def checkout_of(folder):
    """(worktree top, main checkout) of the git worktree holding <folder>, or None. A linked worktree
    (git worktree add, claude --worktree) has a top other than the main checkout."""
    d = os.path.realpath(folder)
    while d != "/" and not os.path.isdir(d):
        d = os.path.dirname(d)
    try:
        out = subprocess.run(["git", "-C", d, "rev-parse", "--path-format=absolute", "--show-toplevel",
                              "--git-common-dir"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return None
    lines = out.stdout.splitlines()
    if out.returncode or len(lines) < 2 or os.path.basename(lines[1].rstrip("/")) != ".git":
        return None
    return os.path.realpath(lines[0]), os.path.realpath(os.path.dirname(lines[1].rstrip("/")))


def find_kitchen(folder, base=None):
    """(kitchen home, root) for <folder>: the longest Root holding it, else the one holding the main
    checkout of the git worktree it is in (a worktree of the project kept anywhere), else None."""
    found = _root_match(folder, base)
    if found:
        return found
    checkout = checkout_of(folder)
    if checkout and checkout[0] != checkout[1]:
        return _root_match(checkout[1], base)
    return None


def _root_match(folder, base=None):
    base = base or os.environ.get("KITCHENS") or os.path.expanduser("~/.claude/kitchens")
    folder = os.path.realpath(folder).rstrip("/") + "/"
    best = (None, "")
    for md in glob.glob(os.path.join(base, "*", "kitchen.md")):
        m = re.search(r"^- \*\*Root:\*\* `([^`]*)`", open(md).read(), re.M)
        if not m:
            continue
        root = os.path.realpath(m.group(1)).rstrip("/")
        if folder.startswith(root + "/") and len(root) > len(best[1]):
            best = (os.path.dirname(md), root)
    return best if best[0] else None


def repos_outside_root(home):
    """Absolute repo paths in kitchen.md's Repos table that are not under its Root."""
    text = open(os.path.join(home, "kitchen.md")).read()
    m = re.search(r"^- \*\*Root:\*\* `([^`]*)`", text, re.M)
    if not m:
        return ["(no Root line)"]
    root = os.path.realpath(m.group(1)).rstrip("/")
    section = text.split("## Repos", 1)[1].split("\n## ", 1)[0] if "## Repos" in text else ""
    paths = [p for p in re.findall(r"`(/[^`]+)`", section)]
    return [p for p in paths if not (os.path.realpath(p).rstrip("/") + "/").startswith(root + "/")]


DESTRUCTIVE = re.compile(
    r"(\brm\s+-[a-zA-Z]*[rRf]|\brmdir\b|\bdown\b[^;&|]*(\s-v\b|--volumes)|\bvolumes?\s+(rm|remove|prune)\b"
    r"|\bprune\b|\bdrop\s+(database|schema|table)\b|\btruncate\b|\bflushall\b|\bflushdb\b|\bdestroy\b)",
    re.I)


def owner_resources(home):
    """The globs in kitchen.md's "## Owner resources" section: names, folders, ports the owner's own runs use."""
    path = os.path.join(home, "kitchen.md")
    if not os.path.exists(path):
        return []
    text = open(path).read()
    if "## Owner resources" not in text:
        return []
    section = text.split("## Owner resources", 1)[1].split("\n## ", 1)[0]
    return [t for t in re.findall(r"`([^`]+)`", section) if not t.startswith("<")]


def names_owner_resource(command, globs):
    """The first owner resource a command names, word by word (also the value of NAME=value and k:v)."""
    words = []
    for w in re.split(r"[\s;&|()]+", command):
        w = w.strip("'\"")
        words += [w] + re.split(r"[=:]", w)
    for g in globs:
        for w in words:
            if w and (fnmatch.fnmatch(w, g) or fnmatch.fnmatch(os.path.expanduser(w), os.path.expanduser(g))):
                return g
    return None


def cooking(home):
    """(order id, worktree) for each ticket whose Worktree exists and whose plate isn't done."""
    out = []
    for t in sorted(glob.glob(os.path.join(home, "orders", "*", "ticket.md"))):
        order = os.path.dirname(t)
        plate = os.path.join(order, "plate.md")
        if os.path.exists(plate) and re.search(r"\*\*Status:\*\*\s*done", open(plate).read()):
            continue
        m = re.search(r"^- \*\*Worktree:\*\* `([^`<]+)`", open(t).read(), re.M)
        if m and os.path.isdir(m.group(1)):
            out.append((os.path.basename(order), m.group(1)))
    return out


def active_owner_tickets(home):
    """Yield (order id, repo root, owned patterns, excluded patterns) for each owner ticket cooking."""
    for t in sorted(glob.glob(os.path.join(home, "orders", "*", "ticket.md"))):
        order = os.path.dirname(t)
        text = open(t).read()
        if not re.search(r"\*\*Station:\*\*\s*`?owner\b", text):
            continue
        plate = os.path.join(order, "plate.md")
        if os.path.exists(plate) and re.search(r"\*\*Status:\*\*\s*done", open(plate).read()):
            continue
        if os.path.exists(os.path.join(order, "takeover")):
            continue
        repo = re.search(r"\*\*Repo:\*\*\s*`([^`]+)`", text)
        if not repo:
            continue
        try:
            owns, excl = oc.owns_from_ticket(text)
        except SystemExit:
            continue
        yield os.path.basename(order), os.path.realpath(repo.group(1)), owns, excl


def owner_path(home, path):
    """The order id whose owner ticket owns <path>, or None. The ticket's paths hold in every worktree
    of its repo (the owner may cook in any), except the kitchen's own station worktrees."""
    path = os.path.realpath(path)
    under = lambda p, root: (p.rstrip("/") + "/").startswith(root.rstrip("/") + "/")
    tickets = list(active_owner_tickets(home))
    checkout = checkout_of(os.path.dirname(path)) if tickets else None
    for order, repo, owns, excl in tickets:
        if checkout and checkout[1] == repo:
            if under(checkout[0], os.path.join(os.path.realpath(home), "worktrees")):
                continue
            rel = os.path.relpath(path, checkout[0])
        elif under(path, repo):
            rel = os.path.relpath(path, repo)
        else:
            continue
        if oc.owned(rel, oc.relative_to_repo(owns, repo)) and not oc.owned(rel, oc.relative_to_repo(excl, repo)):
            return order
    return None


FREE = "KITCHEN_ROLE"   # a session started with KITCHEN_ROLE=free is free: one kitchen session expedites


# ponytail: a word list, not a parser: it stops a session's mistake, not a command hidden in a script
FREE_SHELL_WRITE = re.compile(r">(?!&|>?\s*/dev/null)|(?:^|[\s;|&(`])(?:tee|mv|cp|rm|rmdir|mkdir|touch|ln|install|rsync|dd|truncate|git|python3?|perl|sed\s+-i)(?=\s|$)")


def guard_prompt(event):
    """UserPromptSubmit: a free session never starts a kitchen skill typed as a slash command."""
    if os.environ.get(FREE) != "free" or not find_kitchen(os.path.realpath(event.get("cwd") or os.getcwd())):
        return None
    if not re.match(r"\s*/kitchen:", event.get("prompt") or ""):
        return None
    return {"decision": "block", "reason": (
        "This is a free session: kitchen steps run only in the project's kitchen session. "
        "Send this command there.")}


def guard_free(event):
    """A free session in a kitchen never runs a kitchen step: no kitchen skill or agent, no write in the home."""
    if os.environ.get(FREE) != "free":
        return None
    k = find_kitchen(os.path.realpath(event.get("cwd") or os.getcwd()))
    if not k:
        return None
    tool, ti = event.get("tool_name"), event.get("tool_input") or {}
    what = None
    if tool == "Skill" and str(ti.get("skill", "")).startswith("kitchen:"):
        what = f"the skill {ti['skill']}"
    elif tool in ("Agent", "Task") and str(ti.get("subagent_type", "")).startswith("kitchen:"):
        what = f"the agent {ti['subagent_type']}"
    elif tool == "Bash":
        command = ti.get("command") or ""
        home = os.path.realpath(k[0])
        named = home in command or k[0] in command or (os.path.realpath(event.get("cwd") or "") + "/").startswith(home + "/")
        if named and FREE_SHELL_WRITE.search(command):
            what = "a shell write in the kitchen home"
    elif tool in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        path = ti.get("file_path") or ti.get("notebook_path") or ""
        cwd = os.path.realpath(event.get("cwd") or os.getcwd())
        if path and (os.path.realpath(os.path.join(cwd, path)) + "/").startswith(os.path.realpath(k[0]) + "/"):
            what = f"a write in the kitchen home ({path})"
    if not what:
        return None
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": (
            f"This is a free session ({FREE}=free): {what} is order work, and only the project's kitchen "
            "session expedites. Tell the owner to send it to the kitchen session."),
    }}


# ponytail: a word list, not a parser: it stops an agent's mistake, not a push hidden in a script
SHIP = re.compile(r"(?:^|[\s;|&(`])(?:git(?:\s+-\S+(?:\s+(?!push\b)\S+)?)*\s+push|gh\s+pr\s+(?:create|merge|ready)|gh\s+release\s+create)\b")


def guard_ship(event):
    """A kitchen agent (station, reviewer, adversary, taster) never pushes, opens or merges a pull
    request, or releases: shipping is the project's flow, run from the main session."""
    who = str(event.get("agent_type") or "")
    if not who.startswith("kitchen:") or not SHIP.search((event.get("tool_input") or {}).get("command") or ""):
        return None
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": (
            f"{who} never pushes, opens or merges a pull request, or releases: the kitchen hands off a "
            "branch and the project's own flow ships it. Commit on your branch and report in the plate."),
    }}


def guard(event):
    free = guard_free(event)
    if free:
        return free
    if event.get("tool_name") == "Bash":
        return guard_ship(event) or guard_command(event)
    if event.get("tool_name") not in ("Edit", "Write", "MultiEdit", "NotebookEdit"):
        return None
    ti = event.get("tool_input") or {}
    path = ti.get("file_path") or ti.get("notebook_path")
    if not path:
        return None
    cwd = os.path.realpath(event.get("cwd") or os.getcwd())
    path = os.path.realpath(os.path.join(cwd, path))
    session_kitchen = find_kitchen(cwd)
    under = lambda p, root: (p.rstrip("/") + "/").startswith(root.rstrip("/") + "/")
    kit = os.path.realpath(KIT)
    if session_kitchen and under(path, kit) and not under(cwd, kit):
        return {"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": (
                f"{path} is inside the kitchen plugin. A project session never changes the plugin: "
                "put a lesson for this project in the House rules of "
                f"{session_kitchen[0]}/kitchen.md, and a lesson for every project in "
                f"{session_kitchen[0]}/retro/kit-proposals.md for the plugin's maintainer."),
        }}
    if session_kitchen and fnmatch.fnmatch(path, "*/.claude/projects/*/memory/*"):
        return {"hookSpecificOutput": {
            "hookEventName": "PreToolUse",
            "permissionDecision": "deny",
            "permissionDecisionReason": (
                f"{path} is Claude's session memory: per machine, unreviewed, unseen by stations. "
                "Put a rule about how the kitchen works in the House rules of "
                f"{session_kitchen[0]}/kitchen.md, a fact about the product in the project's own "
                f"CLAUDE.md or docs/, and a lesson for every kitchen in "
                f"{session_kitchen[0]}/retro/kit-proposals.md."),
        }}
    k = find_kitchen(os.path.dirname(path)) or session_kitchen
    if not k:
        return None
    order = owner_path(k[0], path)
    if not order:
        return None
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": (
            f"{path} is the owner's to cook (owner ticket {order}). Don't write it: point the owner "
            "to the file and the concept (kitchen:line). Only on the owner's own words \"take over\" "
            f"create {k[0]}/orders/{order}/takeover and log it in the plate."),
    }}


def guard_command(event):
    command = (event.get("tool_input") or {}).get("command") or ""
    if not DESTRUCTIVE.search(command):
        return None
    k = find_kitchen(os.path.realpath(event.get("cwd") or os.getcwd()))
    if not k:
        return None
    hit = names_owner_resource(command, owner_resources(k[0]))
    if not hit:
        return None
    return {"hookSpecificOutput": {
        "hookEventName": "PreToolUse",
        "permissionDecision": "deny",
        "permissionDecisionReason": (
            f"This command would destroy `{hit}`, one of the owner's resources ({k[0]}/kitchen.md, "
            "Owner resources). The kitchen never removes, wipes or resets what the owner's own runs use. "
            "Use a name only the station or check created, or ask the owner."),
    }}


def selftest():
    import atexit, shutil, tempfile
    t = tempfile.mkdtemp()
    atexit.register(shutil.rmtree, t, True)
    base, repo = os.path.join(t, "kitchens"), os.path.join(t, "app")
    home = os.path.join(base, "app")
    os.makedirs(os.path.join(home, "orders", "0002-owner"))
    os.makedirs(os.path.join(repo, "src", "lib"))
    open(os.path.join(home, "kitchen.md"), "w").write(f"- **Root:** `{repo}`\n")
    ticket = os.path.join(home, "orders", "0002-owner", "ticket.md")
    open(ticket, "w").write(f"- **Station:** owner\n- **Repo:** `{repo}`\n"
                            "- **Owns (may write):** `src/lib/`, `!**/*.test.*`\n")
    os.environ["KITCHENS"] = base
    ev = lambda p: {"tool_name": "Edit", "tool_input": {"file_path": os.path.join(repo, p)}, "cwd": repo}
    assert find_kitchen(os.path.join(repo, "src"))[0] == home
    assert guard(ev("src/lib/store.src"))["hookSpecificOutput"]["permissionDecision"] == "deny"
    assert guard(ev("src/lib/store.test.src")) is None          # tests are the sous-chef's
    assert guard(ev("src/app/page.src")) is None               # not in the owner's Owns
    assert guard({"tool_name": "Read", "tool_input": {"file_path": os.path.join(repo, "src/lib/a.src")}}) is None
    open(os.path.join(home, "orders", "0002-owner", "takeover"), "w").close()
    assert guard(ev("src/lib/store.src")) is None               # owner said "take over"
    os.remove(os.path.join(home, "orders", "0002-owner", "takeover"))
    open(os.path.join(home, "orders", "0002-owner", "plate.md"), "w").write("- **Status:** done\n")
    assert guard(ev("src/lib/store.src")) is None               # ticket finished
    # the plugin itself: denied from a session a kitchen covers, allowed for the plugin's maintainer
    global KIT
    kit_before, KIT = KIT, os.path.join(t, "plugin"); os.makedirs(os.path.join(KIT, "skills"))
    kit_edit = lambda cwd: guard({"tool_name": "Edit", "tool_input": {"file_path": os.path.join(KIT, "skills", "x.md")}, "cwd": cwd})
    assert kit_edit(repo)["hookSpecificOutput"]["permissionDecision"] == "deny"   # project session
    assert kit_edit(KIT) is None                                                 # working on the plugin
    assert kit_edit(os.path.join(t, "elsewhere")) is None                        # no kitchen covers it
    KIT = kit_before
    # Claude's session memory: never where a kitchen keeps a rule (mise, 2026-12-15)
    mem = lambda cwd: guard({"tool_name": "Write", "tool_input": {"file_path": os.path.join(
        t, ".claude", "projects", "-app", "memory", "rule.md")}, "cwd": cwd})
    assert "House rules" in mem(repo)["hookSpecificOutput"]["permissionDecisionReason"]
    assert mem(os.path.join(t, "elsewhere")) is None                             # no kitchen covers it
    # Bash: a destructive command naming an owner resource is denied; the station's own names pass
    open(os.path.join(home, "kitchen.md"), "a").write(
        "\n## Owner resources\n\n- **Names:** `shop-app`, `shop-app_*`\n- **Folders:** `~/data/owner-app`\n")
    sh = lambda c: guard({"tool_name": "Bash", "tool_input": {"command": c}, "cwd": repo})
    denied = lambda c: (sh(c) or {}).get("hookSpecificOutput", {}).get("permissionDecision") == "deny"
    assert denied("docker compose -p shop-app down -v")                    # the G1 class
    assert denied("COMPOSE_PROJECT_NAME=shop-app deploy/dev.sh down --volumes")
    assert denied("docker volume rm shop-app_postgres-data")
    assert denied("rm -rf ~/data/owner-app")
    assert not denied("docker compose -p shop-app-ops-0003 down -v")       # a station's own stack
    assert not denied("docker compose -p shop-app ps")                     # not destructive
    assert not denied("rm -rf /tmp/scratch/shop-app-check")                # not an owner name
    # a kitchen agent never ships: push, pull request, release are the project's flow, from the main session
    agent = lambda c, a="kitchen:station": guard({"tool_name": "Bash", "tool_input": {"command": c}, "cwd": repo, "agent_type": a})
    agent_denied = lambda *x: ((agent(*x) or {}).get("hookSpecificOutput") or {}).get("permissionDecision") == "deny"
    assert agent_denied("git push origin feat/0003-api")
    assert agent_denied("cd /x && git -C /y push")
    assert agent_denied("gh pr create --fill", "kitchen:reviewer")
    assert agent_denied("gh release create v1")
    assert not agent_denied("git merge main")                              # the station's own branch
    assert not agent_denied("git status; git log --oneline")
    assert not agent_denied("git push origin main", "general-purpose")     # the project's own agents
    assert not denied("git push origin main")                              # the main session ships
    # cooking: a ticket with a live worktree and no done plate is cooking; a done plate is not
    wt = os.path.join(t, "wt-0003"); os.makedirs(wt)
    o3 = os.path.join(home, "orders", "0003-api"); os.makedirs(o3)
    open(os.path.join(o3, "ticket.md"), "w").write(f"- **Worktree:** `{wt}`: your only working directory\n")
    assert cooking(home) == [("0003-api", wt)], cooking(home)
    open(os.path.join(o3, "plate.md"), "w").write("- **Status:** done\n")
    assert cooking(home) == []
    os.remove(os.path.join(o3, "plate.md"))
    # check: the real setup bug, a sibling repo offered as a station of another workspace's kitchen
    ws, other = os.path.join(t, "code", "acme"), os.path.join(t, "code", "billing-lib")
    k2 = os.path.join(t, "k2"); os.makedirs(k2)
    open(os.path.join(k2, "kitchen.md"), "w").write(
        f"- **Root:** `{ws}` · **Kind:** workspace\n\n## Repos\n\n| Repo | Absolute path | Default branch |\n"
        f"| --- | --- | --- |\n| web | `{ws}/web` | `main` |\n| billing-lib | `{other}` | `main` |\n\n## Stations\n")
    assert repos_outside_root(k2) == [other], repos_outside_root(k2)
    open(os.path.join(k2, "kitchen.md"), "w").write(
        f"- **Root:** `{ws}`\n\n## Repos\n\n| web | `{ws}/web` | `main` |\n")
    assert repos_outside_root(k2) == []
    print("selftest ok")


def main(argv):
    if argv[1:] == ["--selftest"]:
        return selftest()
    if len(argv) == 3 and argv[1] == "find":
        k = find_kitchen(argv[2])
        if not k:
            return 1
        print(f"{k[0]}\t{k[1]}")
        return 0
    if len(argv) == 3 and argv[1] == "cooking":
        for order, wt in cooking(argv[2]):
            print(f"{order}\t{wt}")
        return 0
    if len(argv) == 3 and argv[1] == "check":
        bad = repos_outside_root(argv[2])
        for p in bad:
            print(f"repo outside the kitchen's Root: {p}")
        print("kitchen check: " + ("fail" if bad else "ok"))
        return 1 if bad else 0
    if argv[1:] in (["guard"], ["prompt"]):
        try:
            out = (guard if argv[1] == "guard" else guard_prompt)(json.load(sys.stdin))
        except Exception:
            return 0          # a broken guard must never block every edit
        if out:
            print(json.dumps(out))
        return 0
    print(__doc__)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv))
