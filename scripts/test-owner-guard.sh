#!/bin/sh
# Check of the owner guard as Claude Code calls it: hook JSON on stdin, decision JSON on stdout.
#   sh scripts/test-owner-guard.sh      # prints "ok", exit 1 on the first wrong case
set -e
kit=$(cd "$(dirname "$0")/.." && pwd)
t=$(mktemp -d); trap 'rm -rf "$t"' EXIT
repo="$t/app"; home="$t/kitchens/app"; o="$home/orders/0002-owner"
mkdir -p "$repo/src/lib" "$o" "$t/other"
printf -- '- **Root:** `%s`\n' "$repo" > "$home/kitchen.md"
printf -- '- **Station:** owner\n- **Repo:** `%s`\n- **Owns (may write):** `src/lib/`, `!**/*.test.*`\n' "$repo" > "$o/ticket.md"

expect() {  # <deny|allow> <tool> <path> [cwd]
  out=$(printf '{"tool_name":"%s","tool_input":{"file_path":"%s"},"cwd":"%s"}' "$2" "$3" "${4:-$repo}" |
        KITCHENS="$t/kitchens" python3 -I "$kit/scripts/kitchen.py" guard)
  case "$1:$out" in deny:*'"deny"'*|allow:) ;; *) echo "FAIL: $2 $3 want $1, got: $out"; exit 1 ;; esac
}
expect deny  Edit  "$repo/src/lib/store.src"
expect deny  Write "src/lib/new.src"                    # relative path, resolved from cwd
expect deny  MultiEdit "$repo/src/lib/store.src"
expect allow Edit  "$repo/src/lib/store.test.src"       # the sous-chef's tests
expect allow Write "$repo/src/app/page.src"            # an agent station's or nobody's path
expect allow Read  "$repo/src/lib/store.src"            # reading is always fine
expect allow Edit  "$t/other/x.src" "$t/other"          # no kitchen covers it
touch "$o/takeover";  expect allow Edit "$repo/src/lib/store.src"; rm "$o/takeover"
printf -- '- **Status:** done\n' > "$o/plate.md"; expect allow Edit "$repo/src/lib/store.src"; rm "$o/plate.md"
# the owner ticket holds in every worktree of its repo (the owner may cook in any), not in station worktrees
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@t GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@t
gr="$t/g/app"; gh="$t/kitchens/g"; mkdir -p "$gh/orders/0003-owner" "$gr/src/lib"; touch "$gr/src/lib/.keep"
git init -q -b main "$gr"; git -C "$gr" add .; git -C "$gr" commit -qm init
printf -- '- **Root:** `%s`\n' "$gr" > "$gh/kitchen.md"
printf -- '- **Station:** owner\n- **Repo:** `%s`\n- **Owns (may write):** `src/lib/`\n' "$gr" > "$gh/orders/0003-owner/ticket.md"
git -C "$gr" worktree add -q -b a "$t/g/app-a"; git -C "$gr" worktree add -q -b b "$gr/.claude/worktrees/b"
git -C "$gr" worktree add -q -b c "$gh/worktrees/0004-api/app"
expect deny  Write "$gr/src/lib/x.src" "$gr"
expect deny  Write "$t/g/app-a/src/lib/x.src" "$t/g/app-a"                 # a worktree kept outside the root
expect deny  Write "$gr/.claude/worktrees/b/src/lib/x.src" "$gr"           # claude --worktree
expect allow Write "$t/g/app-a/src/app/x.src" "$t/g/app-a"                 # not the owner's path
expect allow Write "$gh/worktrees/0004-api/app/src/lib/x.src" "$gr"        # a station's own worktree
# the plugin itself: a project session (a kitchen covers its folder) never edits it
mkdir -p "$t/plugin/skills"
kit() { printf '{"tool_name":"Edit","tool_input":{"file_path":"%s/plugin/skills/x.md"},"cwd":"%s"}' "$t" "$1" |
        KITCHEN_KIT="$t/plugin" KITCHENS="$t/kitchens" python3 -I "$kit/scripts/kitchen.py" guard; }
case "$(kit "$repo")" in *'"deny"'*) ;; *) echo "FAIL: project session edited the plugin"; exit 1 ;; esac
[ -z "$(kit "$t/plugin")" ] || { echo "FAIL: the plugin's own session was blocked"; exit 1; }
[ -z "$(kit "$t/other")" ] || { echo "FAIL: a session with no kitchen was blocked"; exit 1; }
# destructive shell commands against the owner's resources (kitchen.md "## Owner resources")
printf '\n## Owner resources\n\n- **Names:** `app-dev`, `app-dev_*`\n' >> "$home/kitchen.md"
sh() { printf '{"tool_name":"Bash","tool_input":{"command":"%s"},"cwd":"%s"}' "$1" "$repo" |
       KITCHENS="$t/kitchens" python3 -I "$kit/scripts/kitchen.py" guard; }
case "$(sh 'compose -p app-dev down -v')" in *'"deny"'*) ;; *) echo "FAIL: owner stack wipe allowed"; exit 1 ;; esac
case "$(sh 'volume rm app-dev_db-data')" in *'"deny"'*) ;; *) echo "FAIL: owner volume removal allowed"; exit 1 ;; esac
[ -z "$(sh 'compose -p app-dev-api-0003 down -v')" ] || { echo "FAIL: a station could not clean its own stack"; exit 1; }
[ -z "$(sh 'compose -p app-dev ps')" ] || { echo "FAIL: a read-only command was blocked"; exit 1; }
# a free session (KITCHEN_ROLE=free) runs no kitchen step; a kitchen session still does
free() {  # <role> <json>
  printf '%s' "$2" | KITCHEN_ROLE=$1 KITCHENS="$t/kitchens" python3 -I "$kit/scripts/kitchen.py" guard; }
grill='{"tool_name":"Skill","tool_input":{"skill":"kitchen:grill"},"cwd":"'$repo'"}'
station='{"tool_name":"Agent","tool_input":{"subagent_type":"kitchen:station"},"cwd":"'$repo'"}'
spec='{"tool_name":"Write","tool_input":{"file_path":"'$home'/specs/0005-x.md"},"cwd":"'$repo'"}'
bash_w='{"tool_name":"Bash","tool_input":{"command":"echo x > '$home'/specs/0002.md"},"cwd":"'$repo'"}'
for j in "$grill" "$station" "$spec" "$bash_w"; do
  case "$(free free "$j")" in *'"deny"'*) ;; *) echo "FAIL: free session allowed $j"; exit 1 ;; esac
  [ -z "$(free kitchen "$j")" ] || { echo "FAIL: kitchen session blocked $j"; exit 1; }
done
[ -z "$(free free '{"tool_name":"Skill","tool_input":{"skill":"deploy"},"cwd":"'$repo'"}')" ] || { echo "FAIL: free session blocked a non-kitchen skill"; exit 1; }
[ -z "$(free free '{"tool_name":"Write","tool_input":{"file_path":"'$repo'/src/app/x.src"},"cwd":"'$repo'"}')" ] || { echo "FAIL: free session blocked a product write"; exit 1; }
[ -z "$(free free '{"tool_name":"Skill","tool_input":{"skill":"kitchen:grill"},"cwd":"'$t/other'"}')" ] || { echo "FAIL: free session with no kitchen was blocked"; exit 1; }
[ -z "$(free free '{"tool_name":"Bash","tool_input":{"command":"cat '$home'/kitchen.md 2>/dev/null"},"cwd":"'$repo'"}')" ] || { echo "FAIL: free session blocked reading the home"; exit 1; }
prompt() { printf '%s' "$2" | KITCHEN_ROLE=$1 KITCHENS="$t/kitchens" python3 -I "$kit/scripts/kitchen.py" prompt; }
case "$(prompt free '{"prompt":"/kitchen:grill x","cwd":"'$repo'"}')" in *'"block"'*) ;; *) echo "FAIL: typed /kitchen: allowed in a free session"; exit 1 ;; esac
[ -z "$(prompt kitchen '{"prompt":"/kitchen:grill x","cwd":"'$repo'"}')" ] || { echo "FAIL: kitchen session blocked a typed /kitchen:"; exit 1; }
[ -z "$(prompt free '{"prompt":"/deploy staging","cwd":"'$repo'"}')" ] || { echo "FAIL: free session blocked a non-kitchen command"; exit 1; }
# a broken hook input never blocks
out=$(echo 'not json' | KITCHENS="$t/kitchens" python3 -I "$kit/scripts/kitchen.py" guard); [ -z "$out" ] || { echo "FAIL: bad input blocked"; exit 1; }
echo ok
