# Examples

Example wikis built with Cerebro, one folder each. Each folder is a whole workspace: its sources, its agents, an eval suite, and a README with an article it wrote on a real run.

| Example | Domain | Who it's for and what it writes | Run cost |
| --- | --- | --- | --- |
| [`backstage-clock/`](backstage-clock/) | Creative | A substitute crew's cited call for a play whose most important clock must never ring | $0.40 |
| [`home-stewardship/`](home-stewardship/) | Personal | An owner's manual for an old house and its garden, shared with contractors and future owners | $1.14 |
| [`lit-review/`](lit-review/) | Science | A PhD student's articles on each paper, idea, and open question, with ideas linked to the papers for and against them | $4.15 |
| [`incident-ops/`](incident-ops/) | Ops | An on-call wiki for a team that runs payments and webhooks | $1.47 |
| [`lantern-lease/`](lantern-lease/) | Law | A cited lease handoff for counsel taking over a matter | $1.01 |
| [`vet-clinic/`](vet-clinic/) | Health | A patient handover wiki for the vet about to see an animal next: current doses, what to watch for, and how it got here | $1.33 |
| [`tabletop-lore/`](tabletop-lore/) | Creative | Campaign canon, faction ledgers, oaths, betrayals, and dockside rumors for a tabletop RPG game master and players | $2.71 |
| [`research-vessel/`](research-vessel/) | Science | Voyage operations and sensor wiki for chief scientists and deck engineers aboard a North Atlantic survey ship | $1.00 |
| [`little-compiler/`](little-compiler/) | Software | A compiler maintainer’s wiki of behavior, design reasons, and regression investigations | $1.70 |
| [`northwind-sales/`](northwind-sales/) | Sales | A sales team's wiki on the `gtm` template: accounts, deals, people, calls, and a weekly pipeline report | $1.95 |
| [`product-feedback/`](product-feedback/) | Product | A product team's roadmap-review wiki of customer requests by feature and theme, with both sides of opposite requests | $0.98 |
| [`field-deployments/`](field-deployments/) | Engineering | A forward-deployed engineering team's wiki of a data platform rollout at three customers, read before a sync | $1.03 |
| [`campaign-room/`](campaign-room/) | Marketing | A marketing team's wiki of campaigns, personas, content and competitors, with this quarter's campaigns and a pricing watch | $0.69 |

The cost is what one real run spent on the default models.

## Run one

From this repo, install Cerebro, trust a copy of an example with a fresh id, add your two model keys, and run one pass:

```sh
uv tool install cerebro-core
cp -r examples/backstage-clock ~/backstage-clock && cd ~/backstage-clock
cerebro trust --new-id .
cerebro secrets set fireworks
cerebro secrets set typesafe
cerebro serve --once --approve-suggested
```

The articles land in `articles/`. Each example's README has its own command and what to look at.

## Find a feature

| To see | Look at |
| --- | --- |
| A first wiki from plain files | `backstage-clock/` |
| A SQLite database read with `sql` evidence | `home-stewardship/`, `research-vessel/` |
| A custom app with an `@mcp_tool` | `home-stewardship/`, `tabletop-lore/` |
| Custom fact kinds in `facts/` | `lantern-lease/`, `incident-ops/`, `vet-clinic/` |
| Evidence from a script | `incident-ops/`, `little-compiler/` |
| Subagents that compose an article | `incident-ops/`, `vet-clinic/`, `northwind-sales/` |
| Articles that link across collections | `lit-review/`, `tabletop-lore/` |
| Review before an archive, merge, or split | `lantern-lease/`, `tabletop-lore/` |
| CSV or JSON Lines rows as records | `research-vessel/`, `tabletop-lore/`, `little-compiler/` |
| A daily or weekly digest | `research-vessel/`, `little-compiler/`, `northwind-sales/` |
| The `gtm` template on file sources | `northwind-sales/` |
| Each source's own `ingest:` and `default_window:` | `product-feedback/`, `field-deployments/`, `campaign-room/` |
| One narrow line that reads further back than its source | `northwind-sales/`, `field-deployments/`, `campaign-room/` |
| Facts ranked by meaning with `matching` | `product-feedback/`, `field-deployments/`, `campaign-room/` |
| A report on this quarter, with `this_quarter` | `northwind-sales/`, `campaign-room/` |
| What left a query since the last report, with `left` | `incident-ops/`, `northwind-sales/` |
| An agent querying the facts over MCP | `product-feedback/`, `field-deployments/`, `campaign-room/` |
| A later record that ends or replaces what earlier facts said | `product-feedback/`, `field-deployments/`, `campaign-room/` |
