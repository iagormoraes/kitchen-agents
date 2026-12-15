---
name: expedite
description: Steps 6 to 9 of the kitchen. Dispatch approved tickets to stations, watch them, check ownership, run the review, decide fix rounds, leave one handoff branch per repo for the project to ship as soon as the order is clean, then hand the owner that branch to taste and record the verdict. Use after the owner approves the spec and ownership map from mise-en-place.
---

Adapted from pstack `orchestrate`, `autopilot-stack`, `ketchup` (MIT) and mattpocock/skills
`implement-spec` (MIT).

**First:** if you haven't in this session, read `$KITCHEN/RULES.md` in full (the absolute path is in
the session-start brief). It holds the rules every step below relies on.

**You run the order, never the code.** You don't edit a path a station owns. You read diffs and
evidence, not only summaries.

## 1. Dispatch

- **First ticket alone.** On a new kitchen or a new kind of order, send one ticket and take it
  through cook, review and verdict before sending the rest. A flawed ticket then costs one run.
- **Each station's worktree and branches** are made once, in `mise-en-place` (before the taster),
  with the commands below; reuse them here, and make them only if they're missing. Never the Agent
  `isolation` option: it needs the session inside a git repo and picks its own folder and branch.
  Also create the ticket's branch `feat/<id>-<station>` in the station's tools repo
  (`git -C $KITCHEN_HOME/stations/<station>/tools switch -c feat/<id>-<station>`). An owner ticket
  (`Station: owner`) gets **no worktree**: the owner cooks in their own folder (`kitchen:line`).
  ```bash
  git -C <repo> worktree add $WORKTREES/<id>/<repo name> -b feat/<id>-<station> <base sha>
  ```
  The last folder carries the **repo's own name**, never the order id: tools that read the folder
  name (a project generator run in `.` names the project after it) then get the real name.
  **Empty repo** (no commit yet): there is no base to branch from.
  ```bash
  git -C <repo> worktree add --orphan -b feat/<id>-<station> $WORKTREES/<id>/<repo name>
  ```
  The base sha is git's empty tree, `4b825dc642cb6eb9a060e54bf8d69288fbee4904` (the ownership
  check and the reviewer diff against it). The out step has the matching merge.
  Write that folder, the base sha, the absolute `$ORDERS` path and the station's port into the
  ticket. A station alone in its repo still gets a worktree, so the owner's checkout is never touched
  while cooking (only at the pass, by you, in §6 Set the table).
- **One agent per path, across all orders.** Before dispatching a ticket, compare its `Owns` with
  every ticket still cooking in any order (`$ORDERS/*/plate.md` not `done`). An overlap waits until
  that order is handed off (§5), then stacks on its handoff branch: `mise-en-place` cuts the
  worktree again from the base `handoff.py base` now prints.
- **An owner ticket** (`Station: owner`) is never dispatched to an agent. When its blockers are
  done, run `kitchen:line` with the owner, while agent tickets keep cooking. Its review and pass
  are the same as any station's.
- **No ticket cooks untasted**, a ticket that is its own spec (a bug, an issue) included:
  `python3 $KITCHEN/scripts/handoff.py dry-run $KITCHEN_HOME <id>` exit 1 means run the taster
  first (`mise-en-place` §4).
- Then dispatch every ticket whose `Blocked by` is done, in parallel, in the background:
  `Agent` with `subagent_type: kitchen:station`, `run_in_background: true`. The prompt is only the ticket's
  absolute path and "read it in full and follow it". Everything else is in the ticket.
  **Headless session** (`claude -p`, CI, a script): background agents are stopped when the
  session ends its turn. Dispatch with `run_in_background: false` instead, every station call in
  one response so they still cook in parallel, and carry the order to the pass in that turn.
  Keep about 4 stations cooking at once; the rest wait for a free slot.
- A ticket that depends on another station's work gets that station's `plate.md` pasted into its
  Context section before dispatch. When it also needs that station's code, create its worktree
  from the blocker's last clean sha (or from `order/<NNNN>` after the merge), not from the base.

## 2. Watch

- **The clock is the plugin's monitor** (`kitchen-watch`, started the first time this skill runs,
  interactive sessions only). It checks every cooking station every 5 minutes and wakes you with
  one line when one is idle past its limit. Act on that line: stop that station, start a fresh run
  on the same ticket (its plate and branch hold the resume point), tell the owner. In a headless
  session there is no monitor: you are already waiting in the turn, so check each station yourself
  with `ORDERS=$ORDERS $KITCHEN/scripts/watchdog.sh <station worktree> <id>` (exit 2 = stalled).
- **After a restart or a compaction** the session-start brief lists the stations still cooking,
  with their idle minutes. One past its limit gets a fresh run the same way; one under it is left to
  finish.
- Retry by cause: smaller scope after a context limit; same ticket after a dropped run. After two
  failed retries, drop the ticket and tell the owner why.
- Never forward new owner input to a cooking station. Write it down as the next order.
- Send each `Agent` dispatch in a response of its own, with no other tool call: a hook that
  rewrites commands (for example a token-saving proxy) can make auto mode reject a mixed response.

## 3. When a station hands back

1. Read `$ORDERS/<id>/plate.md`. If the station returned its plate as text instead (a write was
   blocked), save that text unchanged as `plate.md`, with one line on top saying so.
2. `python3 $KITCHEN/scripts/ownership-check.py $ORDERS/<id>/ticket.md <repo> <base>`. Fail = a fix
   round with "revert or move the out-of-scope changes", no review needed yet.
3. **Leak check:** `python3 $KITCHEN/scripts/leak-check.py <station worktree> <base> --spec <every
   spec in $KITCHEN_HOME/specs/> [--allow <House rules "Leak check allows">] [--exclude <the owner's
   own design docs>]`. With `--spec` it also finds the spec's ids (`C7`, `D9`, `S5`) in comments,
   docs and names. A hit is a fix round before review: the product never
   knows about the kitchen. When the repo has an e2e suite, `python3 $KITCHEN/scripts/door-check.py
   <station worktree>`: a crossing is a fix round too (a scenario reaching past the door proves
   nothing). Then run every **Check** in this kitchen's House rules. Then read the
   diff yourself for what no word list catches (an isolation-only setting, "a later order" in a
   comment).
4. Review: `Agent` with `subagent_type: kitchen:reviewer`, giving it, all as **absolute** paths: the
   order id, the station worktree, branch and base sha, the ticket, the spec, the plate, `$KITCHEN`,
   and the verdict path to write (`$ORDERS/<id>/verdict-<sha>.md`); for a re-review, the previous
   verdict. Agents don't get the session-start brief: a path you don't pass, they can't resolve.
   **Attack once, in parallel with the first review**, whenever the ticket's **Attack surface**
   isn't "none" or the branch adds a dependency. There is no re-attack after a fix round. Make a
   detached worktree of the station's branch
   (`git -C <repo> worktree add --detach $WORKTREES/<id>-attack/<repo name> <sha>`), then
   `Agent` with `subagent_type: kitchen:adversary`, giving it, all absolute: the order id, that
   worktree and the base sha, the ticket, the spec, the plate, `$KITCHEN`, a free port, a scratch
   folder under `$ORDERS/<id>/evidence/`, and the report path (`$ORDERS/<id>/attack-<sha>.md`).
   **It has 30 minutes.** Not done at 35 minutes from its start: stop it, kill the processes it
   started (by PID, from its scratch folder), and take the report file as it stands, adding
   `**Stopped at the time limit.**` under its Result. Remove the worktree after. A ticket with no
   surface skips it; say so in the pass. **The attack never decides a round:** its findings are
   evidence for the owner (§5, §7), whatever their severity.
5. Merge the station branches of the order into `order/<NNNN>` **of their own repo** when their
   verdicts are clean (one order branch per repo touched; disjoint `Owns` means no conflicts; a
   conflict is an ownership bug: stop and tell the owner). Merge in a **temporary worktree**
   (`git -C <repo> worktree add $WORKTREES/<NNNN>-merge/<repo name> order/<NNNN>`), run every
   station's verify command once more there, then **remove that worktree**: a branch checked out
   in a worktree can't be switched to in the owner's folder (§6).
6. A station that owns a **shared service** (a local backend, a DB): once its repo's `order/<NNNN>`
   is merged, send a fresh run of that station to rebuild the service from it and log the restart.
   Only then dispatch the tickets that consume it.

## 4. Decide: another round, or hand off

**At most 2 fix rounds. Attack findings never make a round: they become follow-ups. A refusal
from a station, reviewer or adversary parks the order.** Each of them checks its own limit with
`handoff.py` (`round`, `review`, `attack`), so a skipped check here still stops at theirs. One
re-check of the attack at the hand-off commit is allowed (`attack ... recheck`, `recheck-<sha>.md`):
it only confirms the earlier findings.

| State | Action |
| --- | --- |
| Verdict clean, the attack report written (or no surface), every 🤖 row passes at a verified level, ownership check passes, the full suite passes on `order/<NNNN>` | hand off (§5) |
| The full suite fails on a scenario this order did not touch | run that scenario on the base commit (detached worktree). Fails there too: pre-existing, listed in the pass, not a round. Passes there: this order broke it, a fix round |
| "Act on" findings | first `python3 $KITCHEN/scripts/handoff.py round $KITCHEN_HOME <id>`: exit 1 means past fix round 2, the row below. Exit 0: a **fresh** station run: ticket + plate + verdict. Only "Act on" findings go back, each fixed with a test that fails on the old code. The re-review covers the new commit; the attack is not run again |
| Proven attack findings, any severity | never a round. They go to the owner in the handoff and the pass, with the report path. The owner's own flow decides what happens to them |
| Still "Act on" after fix round 2 | stop. The ticket or spec is wrong. Bring the owner a re-spec proposal (approved in advance: park it with that proposal, `RULES.md`) |
| A 🤖 row only `build-only` or `blocked` | a fix round, unless the plate proves no tool can reach it: then it becomes a 👤 row |
| "Consider" or "Noted" only | hand off. List them in the pass, don't cook them |

**Every run of a tool or proof happens in a worktree, never in the owner's folder.** For a run on
a branch that is checked out somewhere else, use a detached one:
`git -C <repo> worktree add --detach $WORKTREES/<id>-check/<repo name> <branch or sha>`, and remove
it after. If the worktree can't be created, stop: never fall back to the owner's folder.

**Before the handoff, prove the order completely:** in a detached worktree of `order/<NNNN>`, run
each touched repo's station `prove --all` once. Its `result.json` must say `"selected": "all"`. A
repo with no suite yet says so in the pass.

**Then scan the whole product, not just this order's changes:**
`python3 $KITCHEN/scripts/leak-check.py <detached worktree of order/<NNNN>> --all --spec <every spec>
[--allow …] [--exclude …]`. A diff only shows what this order changed; a leak an earlier order left
is found here. Any hit, whoever wrote it, is removed as small work on `order/<NNNN>` before the
handoff, never filed as Consider.

## 5. Out: hand off at once

A clean order is handed off **without waiting for the owner**. The pass comes after, on the
handoff branch itself, so the owner tastes exactly what the project's flow may already be
shipping. **First, `python3 $KITCHEN/scripts/handoff.py ready $KITCHEN_HOME <NNNN>`**: exit 1 names
each plate that does not say `done` (blocked, paused) or has no verdict beside it. Such an order is never handed off: it is a
stop for the owner (for an order approved in advance, park it). For each repo touched, build the handoff branch **without touching the owner's folder**:

1. Name it for the product (`invoice-export`), from the spec's goal. Write the commit message
   (what changed in the product, in the repo's own commit style) to
   `$ORDERS/<NNNN>-handoff/<repo name>/commit-msg` and the name to `.../branch`. Both pass
   `python3 $KITCHEN/scripts/leak-check.py --message <file> --spec <every spec>`: no order, spec,
   ticket or id, not even a bare `0063`.
2. The base is the one the order cooked on (the home branch, or the handoff branch it stacked on).
   `git -C <repo> worktree add $WORKTREES/<NNNN>-out/<repo name> -b <name> <base>`, then in it
   `git merge --squash order/<NNNN>` and `git commit -F <commit-msg>`. **Base with no commit
   yet** (empty repo): `worktree add --orphan -b <name> <folder>`, `git checkout order/<NNNN> -- .`,
   then the one commit. Check `git diff --quiet <name> order/<NNNN>`, write `git rev-parse <name>`
   to `.../commit`, then remove that worktree.
3. Write `.../summary.md` from `$KITCHEN/templates/handoff.md` and copy into `.../evidence/` only
   what it shows: for each scenario the order added or changed, its last screenshot and its
   video, plus any failing step. Rename nothing by id. Run `leak-check.py --message` on
   `summary.md` too.

Then merge each station's `feat/<id>-<station>` branch in its tools repo (if it changed tools).
Set the spec's status with `python3 $KITCHEN/scripts/handoff.py status $KITCHEN_HOME <NNNN> handed
off` (never by hand), and write `Reviewed: <sha>, verdict clean` with each repo's handoff branch. Apply the plate's **Profile updates** to `$KITCHEN_HOME/stations/<name>/station.md`
(they are facts: its tools, run command, gotchas, what it cannot reach), so the next ticket starts
from a true profile. Commit both in the kitchen repo. If the spec added or changed an owner
default, update `kitchen.md` Owner resources too.

Remove each station's worktree (`git -C <repo> worktree remove <folder>`). Once the handoff
branch's tree equals `order/<NNNN>`'s, delete `order/<NNNN>` and every `feat/<id>-*` branch of
the order in the product repo (`git branch -D`): the repo keeps only the product-named handoff
branch, never kitchen branches. `git -C <repo> branch --list 'feat/*' 'order/*'` must then print
nothing for this order's id. **Never push, merge or delete the handoff branch**: it is the
project's now. **A handed-off branch is never rewritten**: anything found after this point is a
next order stacked on it, never a fix round.

**An order with no 👤 row and no gate waiting** has nothing to taste: write `none` to
`$ORDERS/<NNNN>-handoff/tasted` now, skip §6 and §7, and tell the owner in the handoff message.

**Hand over in one message:** each repo's handoff branch, its base, and the summary path, so the
project's own flow can take it from there, now or after the pass, by its own rule:
`<repo>: <branch> on <base, or each branch of its floor> · $ORDERS/<NNNN>-handoff/<repo name>/summary.md`, then one line for the
attack: `attack: <held | broken: <n> findings (critical <n>, high <n>, medium <n>) | not run: no
surface> · $ORDERS/<id>/attack-<sha>.md`, adding `· later commits not attacked: <shas>` when a fix
round came after it. Then go straight on
to §6: the project's flow and the pass run side by side.

## 6. Set the table: the kitchen switches the branch

**An order approved in advance** skips this section: switch nothing, and send §7 as information
with "Your folder is ready" replaced by `Taste it on <handoff branch> when you like.`. Then run the
`retro` skill at once, without waiting for a verdict (`RULES.md` "An order approved in advance").

The owner never runs git. They taste in their own folder with the project's usual dev command;
every branch move is yours. For each repo touched, in the owner's main checkout:

1. **Look first.** `git -C <repo> status --porcelain` must be empty. Uncommitted changes there
   are the owner's work: never stash, reset or switch over them. Stop and tell the owner which
   files, and taste from the screenshots until they commit or clear them.
2. Note the branch it is on now (`git -C <repo> branch --show-current`): the **home branch**.
3. `git -C <repo> switch <handoff branch>`, then the station profile's install step when the
   lockfile differs from the home branch (the project's own install command). If git refuses
   because the branch is already used by another worktree (`git worktree list` names it), switch
   nothing and never force: the owner tastes in that worktree. Name it in the pass message instead
   of "your folder".
4. Tell the owner, in the pass message, that the folder is now on the handoff branch.

Before the pass message, **check each owner command on its defaults, leaving the owner's machine
exactly as you found it.** First look: is anything already using the defaults (a port held, the
owner's project or data folder present, from `kitchen.md` Owner resources)?

- **In use by the owner's own run:** don't start, stop or reset anything. Only check that what
  holds the defaults is the owner's run and that it answers. Say so in the pass.
- **Taken by something else:** the defaults are wrong, so it is a next order (choose new
  defaults), stacked on this handoff. Say so in the pass; never the owner's surprise.
- **Free:** start each owner command once, with no argument, from a detached worktree of the
  handoff branch (never the owner's folder). Check it answers, then stop only the processes you
  started. Never remove data it created (no volume, data folder or database removal): the owner's
  next run may use it.

## 7. The pass: one hand-off to the owner

Every item must be decidable from this message alone. Never hand the owner a check you could run.

```markdown
## <order> ready to taste

**Outcome:** <one sentence, against the spec's goal>

| Station | Repo | Branch @ sha | 🤖 rows | Verdict | Rounds |
| --- | --- | --- | --- | --- | --- |

**Your folder is ready:** I switched `<repo>` to `<handoff branch>` (already handed off) and
installed its dependencies. Run `<the daily "start developing" command from the spec's Owner
commands, with no argument>` there and open `<url>`. Nothing is in `<home branch>` yet.

**Taste these (👤):** <numbered steps, expected result each>
**Evidence:** `<evidence folder>` (screenshots per step, a video per scenario)
**Full suite:** <N scenarios passed on `<handoff branch>`> · pre-existing failures: <scenario: one line each, or "none">
**Gates waiting on you:** <each: question, options, default taken> or "none"
**Consider (not done):** <one line each> or "none"
**Attack (evidence, nothing was sent back):** <held, or each finding: severity, one line, on the base too or not> · `<report path>` · or "no surface"
**Next orders born during cooking:** <one line each> or "none"

Approve, ask for changes, or reject. (Handed off as `<handoff branch>` in: <each repo touched>,
one commit each, on `<base>`. The kitchen never pushes or merges: your project's flow ships it.)
```

## 8. The owner's verdict

Write the verdict, one word, to `$ORDERS/<NNNN>-handoff/tasted`: `approved`, `changes` or
`rejected`. The project's flow reads it there, from this session or a new one (the session-start
brief shows it next to each open handoff). Then, in each repo where §6 switched it, `switch` the
owner's folder back to the home branch and run the install step, so the folder is as the owner left
it. A worktree the owner tasted in is theirs: leave it.

- **Approved:** run the `retro` skill.
- **Changes** (a 👤 row failed, a gate answered differently from the default taken, or a spec
  violation the review missed): the handoff stays open, and the changes become the **next order**,
  stacked on it (`handoff.py base` picks the handoff branch as its base). Never a fix round: the
  handed-off branch is never rewritten. Then run the `retro` skill.
- **Rejected:** `handoff.py status $KITCHEN_HOME <NNNN> rejected`, remove the order's evidence and logs (`python3 $KITCHEN/scripts/handoff.py clean
  $KITCHEN_HOME <NNNN>`). The handoff branch stays: it is the project's, and dropping it is the
  project's flow. The kitchen stops counting it as open, so no order stacks on it. Then run the
  `retro` skill.
