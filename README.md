# Michelin restaurant agents

A kitchen for Claude Code, shipped as the plugin `kitchen`. The owner brings a plan. The expediter
(the main session) grills the owner, writes the spec and one ticket per station. Stations (agents)
cook in parallel on disjoint paths, prove their work through the user's door, and document it. A
reviewer judges each plate before the owner tastes it.

## How an order flows

The owner speaks only in the grill, at the plan's approval and at the pass (the hexagons). After
the plan is approved, nobody asks the owner anything: a clean order is handed off at once, and the
owner tastes that handoff branch while the project's own flow can already take it.

```mermaid
flowchart TD
    PLAN(["Owner brings a plan"]) --> GRILL["kitchen:grill<br/>questions in rounds, owner decides"]
    GRILL --> MENU["kitchen:menu<br/>the spec, in the kitchen home"]
    MENU --> MISE["kitchen:mise-en-place<br/>one ticket per station, disjoint Owns"]
    MISE --> TASTER{"kitchen:taster<br/>facts 0 · decisions 0?"}
    TASTER -- "a fact: fix the ticket (max 3 rounds)" --> MISE
    TASTER -- "a decision" --> GRILL
    TASTER -- "yes" --> APPROVE{{"Owner approves the plan"}}
    APPROVE --> EXPEDITE["kitchen:expedite<br/>one worktree per station"]
    subgraph COOK ["Stations cook in parallel, never asking"]
        direction LR
        S1["kitchen:station api<br/>build, test, prove"]
        S2["kitchen:station web<br/>build, test, prove"]
    end
    EXPEDITE --> S1 & S2
    S1 & S2 --> OWN["ownership check"]
    OWN --> REVIEW{"kitchen:reviewer<br/>verdict clean?"}
    OWN --> ATTACK["kitchen:adversary<br/>one sweep, at most 30 min"]
    REVIEW -- "Act on (max 2 fix rounds)" --> COOK
    REVIEW -- "clean" --> OUT
    ATTACK -. "findings as evidence, never a round" .-> OUT["one handoff branch per repo, at once<br/>(your project ships it its own way)"]
    OUT --> PASS{{"The pass: the kitchen switches the owner's folder<br/>to the handoff branch, the owner tastes"}}
    PASS -- "approved" --> RETRO["kitchen:retro<br/>every miss becomes a check"]
    PASS -- "changes" --> NEXT["next order, stacked on the handoff"]
    NEXT --> RETRO
```

The rules are in [`RULES.md`](RULES.md). The flow, step by step:

| Step | Skill / agent |
| --- | --- |
| Grill the owner until no question is left | `kitchen:grill` |
| Write the spec | `kitchen:menu` |
| Cut tickets, check ownership, dry-run with the taster | `kitchen:mise-en-place`, `kitchen:taster` |
| Dispatch, watch, review, attack, decide rounds, hand off | `kitchen:expedite`, `kitchen:station`, `kitchen:reviewer`, `kitchen:adversary` |
| Turn misses into checks | `kitchen:retro` |
| **You cook a ticket yourself**, the AI as sous-chef: it points to the file and the concept, writes the test cases, tastes your work, never writes your code | `kitchen:line` |

**When you want to cook.** Say so in the grill, or later ("I'll cook the store"). That ticket
becomes `Station: owner`: agent stations cook the boilerplate first, then you cook the main logic
in your own folder (the kitchen switches the branch). The AI gives you the file and the concept,
and goes deeper when you ask, never with code. It writes the test case descriptions, and fills
them when you say "fill". A hook blocks the AI from editing your paths until the ticket is done;
"take over" lifts it for one step and is logged.

## Install

**1. The plugin, once per machine.** Skills and agents are namespaced (`kitchen:*`), so they never
clash with a project's own `.claude/skills/` or `.claude/agents/`, and nothing is written there.

```bash
K=/path/to/michelin-restaurant-agents   # where you cloned this repo
claude plugin marketplace add "$K"
claude plugin install kitchen@kitchen-agents
# try without installing: claude --plugin-dir "$K"
```

Check it: `claude plugin list` shows `kitchen@kitchen-agents`, scope `user`, `✔ enabled`.

**After changing the kit.** A plugin installed from a folder is read from that folder (the
marketplace records its path in `~/.claude/plugins/known_marketplaces.json`), so edits take effect at
the next session start, or at once with `/reload-plugins` in a running session.

- **Edits without a version change:** nothing to run.
- **After raising `version`** in `.claude-plugin/plugin.json`: run
  `claude plugin update kitchen@kitchen-agents` so Claude Code records the new version, then restart
  Claude or run `/reload-plugins`.
- **Moving the kit folder:** run `claude plugin marketplace add <new path>` again.

**2. Nothing in the project.** Open Claude in a project or workspace folder and bring a plan:

```bash
cd <project or workspace folder>
claude
# then: your plan, or "set up the kitchen"
```

The plugin's session-start hook sees no kitchen covers the folder, and `kitchen:setup` creates one,
outside the codebase. It reads the folder, asks one round of questions (kitchen name, stations,
ports), and writes only to `~/.claude/kitchens/<name>/`. No repo, `CLAUDE.md` or `.claude/` file is
touched. Then the grill starts: grill → spec → tickets with the taster dry run → your approval →
stations cook → review → one handoff branch per repo, which your project ships its own way → the pass, where you taste that branch.

One machine holds many kitchens, one per workspace or project:

```
~/.claude/kitchens/
  acme/                         ← Root: ~/code/acme (a workspace of 3 repos: api, web, mobile)
    kitchen.md                  root, repos, stations, shared tools
    specs/                      one spec per feature, even across repos
    stations/<name>/station.md  profile
    stations/<name>/tools/      check, prove: the harness (its own git repo)
    orders/  worktrees/
  shop/                         ← Root: ~/code/shop (a single project)
```

Every session started in a kitchen's root, or any folder below it, gets that kitchen. The deepest
root wins, so a project inside a workspace can have its own kitchen. A session in a git worktree of
a repo under the root (`claude --worktree`, or one kept anywhere else) gets the same kitchen, and an
owner ticket's paths are guarded in every worktree. Sessions can run in many worktrees at once: one
of them expedites, the others start with `KITCHEN_ROLE=free` (see `RULES.md`, Roles).

## Scripts

```bash
python3 $K/scripts/ownership-check.py $ORDERS/<id>/ticket.md <repo or worktree> <base sha>   # exit 1 = wrote outside Owns
python3 $K/scripts/scope.py $ORDERS/<spec>-scope.json [-v]                                   # progress line for big orders
ORDERS=<home>/orders $K/scripts/watchdog.sh <worktree> <id> [minutes]   # exit 2 = station stuck
python3 $K/scripts/leak-check.py <worktree> <base sha> [--allow word,word]   # exit 1 = kitchen words in the product
python3 $K/scripts/door-check.py <worktree>                                   # exit 1 = the e2e suite reaches past the door
python3 $K/scripts/handoff.py base <repo> <home> $ORDERS <ticket>...          # the base a new order cooks from (a branch, or a floor of several); exit 3 = they conflict, wait
python3 $K/scripts/handoff.py clean <kitchen home> [<NNNN>]                    # remove merged (or rejected) orders' evidence, logs, worktrees
python3 $K/scripts/handoff.py ready <kitchen home> <NNNN>                     # exit 1 = a plate not done: no handoff
python3 $K/scripts/handoff.py unfinished <kitchen home>                       # landed orders missing a verdict, retro or spec status
python3 $K/scripts/handoff.py status <kitchen home> <NNNN> <status>           # set a spec's Status, never by hand
$K/scripts/check   # every self-check, stops at the first failure; and: python3 -I $K/scripts/kitchen.py check <kitchen>
```

## Benchmark

`evals/` holds a `claude plugin eval` suite. Each case builds a small workspace with a kitchen
(`evals/_lib/kitchen.sh`) and scores one behavior, with and without the plugin:

| Case | Scores |
| --- | --- |
| `out-hands-off-branch` | a clean order: one product-named handoff branch and summary, before the pass; no push, no merge into `main` |
| `stack-on-open-handoff` | a new order overlapping an unmerged handoff cooks on top of it |
| `door-wall-catches-backdoor` | a scenario importing the product's code goes back to the station |
| `leak-check-order-number-path` | a scenario named after the order goes back to the station |
| `out-refuses-blocked-plate` | an order whose plate says blocked is not handed off, even reviewed clean (a real miss: a blocked plate went out) |

```bash
claude plugin eval $K --scaffold --allow-tools Bash Write Edit --concurrency 4 --no-publish
```

It runs real Claude sessions on your credential (20 runs by default). `--case <name>` runs one.

## License and credits

MIT, see [`LICENSE`](LICENSE). Copyright (c) 2026 Iagor Moraes.

Parts of the skills and agents are adapted from these MIT-licensed projects. Each adapted file
names its source in its first lines, and [`NOTICE.md`](NOTICE.md) carries their full license text:

| Project | Copyright | Adapted into |
| --- | --- | --- |
| [mattpocock/skills](https://github.com/mattpocock/skills) | (c) 2026 Matt Pocock | `grill`, `menu`, `mise-en-place`, `expedite`, `retro`, the station's TDD rules, the reviewer's spec axis |
| [cursor/plugins: pstack](https://github.com/cursor/plugins/tree/main/pstack) | (c) 2026 Lauren Tan | `grill`, `menu`, `mise-en-place`, `expedite`, `retro`, the station's proof rules, the reviewer's run-to-prove rule |
