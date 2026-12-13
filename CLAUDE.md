# Working on the kitchen plugin

Every kitchen runs the installed copy from `~/.claude/plugins/cache/kitchen-agents/kitchen/<version>`,
so whatever lands here reaches all of them at their next session start.

- **Check before every commit.** `scripts/check` runs every self-check and stops at the first
  failure. The pre-commit hook runs it; turn the hook on once per clone with
  `git config core.hooksPath hooks/git`.
- **A fix starts with a failing selftest case.** Add the case that reproduces the miss to the
  script's `--selftest` (or its `scripts/test-*.sh`), watch it fail, then fix.
- **One change, one commit, one version.** Bump `version` in `.claude-plugin/plugin.json` in the
  same commit: patch for a fix, minor for a behavior change. The body says why, and ends with
  "Bumps the plugin to X.Y.Z." Sign every commit.
- **Push before `claude plugin update`.** The update installs what GitHub has; an unpushed version
  never reaches the kitchens. Push only when the owner says so.
- **Keep RULES.md from growing.** An expedite session reads it whole (about 37 KB) on top of the
  skills. A new rule replaces or tightens an old one; a rule a script can enforce goes in the script.
- **Kitchens' proposals come in through `PROPOSALS.md`.** A session here opens with the open kit
  proposals of every kitchen, oldest first (`scripts/proposals.py`). Decide one by adding its row:
  `landed <sha or version>` or `declined: <why>`. A script bug a proposal reports becomes a selftest
  case first.
- **Re-run the evals when behavior text changes.** A commit that touches `RULES.md`, `skills/` or
  `agents/` re-runs `claude plugin eval . --scaffold --allow-tools Bash Write Edit --concurrency 4
  --no-publish` (about $6) and says the score in its body. A new case comes from a real miss, not
  a wish list.
- **Lessons go in versioned files**: RULES.md, a kitchen's House rules, or this file. Not memory.
