# Kit proposals: outcomes

Kitchens write lessons for the plugin to `<kitchen>/retro/kit-proposals.md`. Each one gets a row
here once it is decided: `landed <sha>` or `declined: <why>`. `scripts/proposals.py` lists the rest,
oldest first, when a session opens in this repo. The title is the proposal's `## ` heading, exactly.

| Kitchen | Proposal | Outcome |
| --- | --- | --- |
| rush4blood | 0005-a · `handoff.py base` fails on old handoffs without a `commit` file | landed 125b685 |
| rush4blood | Stations spawn waiter shells for commands longer than the shell limit (order 0012, 2026-11-23) | landed 7f37b24 |
| mise | 2026-12-07 · `handoff.py base` stops on a cleaned handoff whose branch is gone | landed 125b685 |
| mise | 2026-12-09 · `handoff.py base` fails on a merged handoff whose branch was deleted | landed 125b685 |
| uzumaki | `handoff.py base` misses handoffs when the repo name differs from its folder (2026-12-01) | landed 0.18.2 |
| uzumaki | 2026-12-09 · handoff.py clean crashes on a dangling symlink | landed 0.18.2 |
| uzumaki | 2026-12-11 · `handoff.py base` misses overlaps when a ticket's Owns are absolute paths | landed 0.18.2 |
| mise | 2026-12-15 · agents save the owner's rules to Claude's session memory, not the source of truth | landed 0.23.0 |
