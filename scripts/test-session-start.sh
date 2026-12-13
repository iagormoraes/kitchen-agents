#!/bin/sh
# Check of session-start.sh: which kitchen a session gets. Run after changing the hook.
#   sh scripts/test-session-start.sh      # prints "ok", exit 1 on the first wrong case
set -e
kit=$(cd "$(dirname "$0")/.." && pwd)
t=$(mktemp -d); trap 'rm -rf "$t"' EXIT
mkdir -p "$t/kitchens/shop" "$t/kitchens/game" "$t/ws/web" "$t/ws/server/src" "$t/ws-x" "$t/other"
printf -- '- **Root:** `%s`\n\nmarker SHOP\n' "$t/ws/web" > "$t/kitchens/shop/kitchen.md"
printf -- '- **Root:** `%s/`\n\nmarker GAME\n' "$t/ws" > "$t/kitchens/game/kitchen.md"   # trailing / on purpose

expect() {  # <folder> <text the output must contain>
  out=$(CLAUDE_PROJECT_DIR=$1 CLAUDE_PLUGIN_ROOT=$kit KITCHENS=$t/kitchens sh "$kit/scripts/session-start.sh")
  case "$out" in *"$2"*) ;; *) echo "FAIL: $1 should give '$2'"; echo "$out" | head -3; exit 1 ;; esac
}
expect "$t/ws"            "marker GAME"        # workspace root
expect "$t/ws/server/src" "marker GAME"        # subfolder of the workspace
expect "$t/ws/web"        "marker SHOP"        # inner project with its own kitchen: longest root wins
expect "$t/ws-x"          "no kitchen covers"  # a sibling sharing a prefix is not inside
expect "$t/other"         "no kitchen covers"  # unrelated folder
expect "$t/ws"            "## Principles"      # the brief carries the principles
# a worktree of a kitchen's repo gets that kitchen wherever it is kept; another repo's worktree doesn't
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
g="$t/ws/game-repo"; git init -q -b main "$g"; git -C "$g" commit -q --allow-empty -m init
git -C "$g" worktree add -q -b wt-out "$t/game-wt"; git -C "$g" worktree add -q -b wt-in "$g/.claude/worktrees/x"
expect "$t/game-wt"                  "marker GAME"          # kept outside the root
expect "$t/game-wt"                  "outside its root"     # and told so
expect "$g/.claude/worktrees/x"      "marker GAME"          # claude --worktree, inside the root
out=$(CLAUDE_PROJECT_DIR=$g/.claude/worktrees/x CLAUDE_PLUGIN_ROOT=$kit KITCHENS=$t/kitchens sh "$kit/scripts/session-start.sh")
case "$out" in *"outside its root"*) echo "FAIL: a worktree inside the root was called outside"; exit 1 ;; esac
o="$t/other/repo"; git init -q -b main "$o"; git -C "$o" commit -q --allow-empty -m init; git -C "$o" worktree add -q -b w "$t/other-wt"
expect "$t/other-wt"                 "no kitchen covers"    # a worktree of a repo no kitchen holds
# a station still cooking is listed at session start (restart or compaction)
mkdir -p "$t/kitchens/game/orders/0004-web" "$t/wtc"; git -C "$t/wtc" init -q
printf -- '- **Worktree:** `%s`: your only working directory\n' "$t/wtc" > "$t/kitchens/game/orders/0004-web/ticket.md"
expect "$t/ws"            "0004-web: idle"
out=$(KITCHEN_ROLE=free CLAUDE_PROJECT_DIR=$t/ws CLAUDE_PLUGIN_ROOT=$kit KITCHENS=$t/kitchens sh "$kit/scripts/session-start.sh")
case "$out" in *"This is a free session"*) ;; *) echo "FAIL: a free session got no notice"; exit 1 ;; esac
case "$out" in *"0004-web"*) echo "FAIL: a free session was told to restart a station"; exit 1 ;; esac
printf -- '- **Status:** done\n' > "$t/kitchens/game/orders/0004-web/plate.md"
out=$(CLAUDE_PROJECT_DIR=$t/ws CLAUDE_PLUGIN_ROOT=$kit KITCHENS=$t/kitchens sh "$kit/scripts/session-start.sh")
case "$out" in *"0004-web"*) echo "FAIL: a finished station was listed"; exit 1 ;; esac
# a handoff not yet merged is listed; once the project squash-merges it, it is gone
r="$t/ws/shop"; git init -q -b main "$r"
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
echo a > "$r/a"; git -C "$r" add .; git -C "$r" commit -qm init
git -C "$r" switch -q -c invoice-export; echo b > "$r/b"; git -C "$r" add .; git -C "$r" commit -qm export; git -C "$r" switch -q main
printf '\n| Repo | Absolute path | Default branch |\n| --- | --- | --- |\n| shop | `%s` | `main` |\n' "$r" >> "$t/kitchens/game/kitchen.md"
mkdir -p "$t/kitchens/game/orders/0005-handoff/shop"; echo invoice-export > "$t/kitchens/game/orders/0005-handoff/shop/branch"
mkdir -p "$t/kitchens/game/orders/0005-web/evidence"; echo png > "$t/kitchens/game/orders/0005-web/evidence/shot.png"
printf -- '- **Status:** done\n' > "$t/kitchens/game/orders/0005-web/plate.md"; echo v > "$t/kitchens/game/orders/0005-web/verdict-a.md"
expect "$t/ws"            "shop: invoice-export on main"
[ -f "$t/kitchens/game/orders/0005-web/evidence/shot.png" ] || { echo "FAIL: evidence of an open order was removed"; exit 1; }
git -C "$r" merge -q --squash invoice-export >/dev/null; git -C "$r" commit -qm "Export invoices"
out=$(CLAUDE_PROJECT_DIR=$t/ws CLAUDE_PLUGIN_ROOT=$kit KITCHENS=$t/kitchens sh "$kit/scripts/session-start.sh")
case "$out" in *"shop: invoice-export"*) echo "FAIL: a merged handoff was listed"; exit 1 ;; esac
# the first session after the merge cleans the order's leftovers and keeps its paperwork
case "$out" in *"order 0005: removed 1 file"*) ;; *) echo "FAIL: the merged order was not cleaned"; echo "$out" | tail -4; exit 1 ;; esac
# a landed order with no verdict or retro is listed until both are recorded
case "$out" in *"- 0005: no verdict · no retro"*) ;; *) echo "FAIL: a landed order with no verdict was not listed"; echo "$out" | tail -4; exit 1 ;; esac
[ ! -e "$t/kitchens/game/orders/0005-web/evidence" ] && [ -f "$t/kitchens/game/orders/0005-web/plate.md" ] || { echo "FAIL: wrong files cleaned"; exit 1; }
# sessions in many worktrees start together: the order is cleaned once, by one of them, and nobody crashes
git -C "$r" switch -q -c refunds; echo c > "$r/c"; git -C "$r" add .; git -C "$r" commit -qm refunds; git -C "$r" switch -q main
git -C "$r" worktree add -q -b feat/0006-web "$t/kitchens/game/worktrees/0006-web/shop" refunds
mkdir -p "$t/kitchens/game/orders/0006-handoff/shop"; echo refunds > "$t/kitchens/game/orders/0006-handoff/shop/branch"
git -C "$r" merge -q --squash refunds >/dev/null; git -C "$r" commit -qm "Refunds"
for i in 1 2 3 4 5 6 7 8 9 10; do python3 -I "$kit/scripts/handoff.py" clean "$t/kitchens/game" > "$t/race$i" 2>&1 & done; wait
[ "$(cat "$t"/race* | grep -c 'order 0006')" = 1 ] && ! grep -q Traceback "$t"/race* || { echo "FAIL: a race cleaned twice or crashed"; cat "$t"/race*; exit 1; }
echo ok
