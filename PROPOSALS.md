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
