# Command line

Look up any `cerebro` command. Each one works on the workspace in the current folder, or the one you name with `--workspace <folder>`. Add `--help` to any command for its full options.

```sh
cerebro status --workspace ~/wikis/team-wiki
```

## Set up

| Command | What it does |
|---|---|
| `cerebro init [folder]` | Makes a workspace. With no options at a terminal, it asks for a daily budget for fact extraction and one for article compilation, $25 each. With any option but `--plain` or `--workspace`, it asks nothing: `--extraction-daily-usd` and `--compilation-daily-usd` set the budgets, and each one you leave out is $25, or none with `--no-cap`. `--template gtm` starts from the [gtm template](templates/gtm.md). With no options at a terminal, once your keys are set and it has something to read, it asks last how many days of data the first run previews, 14 by default, then runs the first pass. With any option it does not ask: `--preview-days 30` sets the days, a whole number from 1 to 36500, and with none the first run previews 14 days. |
| `cerebro trust [folder]` | Trusts a workspace you cloned or copied, so Cerebro will run it |
| `cerebro secrets set <name>` | Keeps a key, such as `fireworks`, asking for it without showing it |
| `cerebro secrets list` | Lists the names of the keys kept, never the values |
| `cerebro secrets unset <name>` | Removes a key |
| `cerebro forget [folder]` | Removes what a workspace keeps outside its folder, before you delete it |
| `cerebro upgrade` | Moves a workspace's data forward after you install a new release, backing it up first. It never changes your agent files, and lays out the release's newer agent definitions under `.cerebro/upgrade/<release>/` for your coding agent. `--dry-run` shows what it would do. `--revert` restores the previous store and facts. |
| `cerebro version` | Prints the installed version, and the latest release Cerebro knows of |

Once a day, `cerebro status` and `cerebro serve` ask GitHub for the latest release, sending only Cerebro's version, and say when a newer one is out:

```text
notice     cerebro 0.1.13 is out, you have 0.1.12: install it with uv tool upgrade cerebro-core, then run cerebro upgrade
```

Set `CEREBRO_NO_UPDATE_CHECK=1` to turn this off.

## Sources

| Command | What it does |
|---|---|
| `cerebro sources new <name>` | Writes a source that reads a folder of files |
| `cerebro sources check <name>` | Shows what a source will read on the next pass, and keeps nothing |
| `cerebro connect <name>` | Gets, checks and keeps the login a source needs |
| `cerebro connect salesforce --org <alias>` | Connects the Salesforce org you logged in to as `<alias>`, and asks nothing |
| `cerebro distill` | Reads every source now and turns new records into facts, with no agent run |

[Sources](sources.md) has the details.

## Agents

| Command | What it does |
|---|---|
| `cerebro agents new <collection>/<name>` | Writes a starting agent file |
| `cerebro agents list` | Lists every agent and its job, and any file that doesn't load |
| `cerebro agents run <id> [article]` | Runs one agent now. `--show-prompt` prints what it would see, and calls no model. `--approve-overage` approves one article's run past today's compilation budget, and each agent in it still stops at its own budget. |
| `cerebro compile --article <id>` | Rebuilds one article now, every part of it, whether or not anything it reads changed. `--dry-run` shows what would run. `--approve-overage` approves one article's run past today's compilation budget, and each agent in it still stops at its own budget. |
| `cerebro prompts list` | Lists the built-in prompts Cerebro wraps around your agents |
| `cerebro prompts eject <name>` | Copies a built-in prompt into `prompts/` so you can edit it |

[Agents](agents.md) has the details.

## Run and serve

| Command | What it does |
|---|---|
| `cerebro serve` | Keeps the wiki current and serves it over HTTP |
| `cerebro serve --once` | Runs one pass, then stops. On a first run, it writes what you approved, and the next pass reads the rest |
| `cerebro mcp` | Serves the wiki to one MCP client that starts it |
| `cerebro status` | Shows what the wiki holds, what each source reads, each agent's last run, and what today cost |

[Runs](runs.md) and [MCP](mcp.md) have the details.

## Decide

| Command | What it does |
|---|---|
| `cerebro review` | Opens what agents propose at a terminal, to approve what you select or reject one. With `--plain`, asks about each |
| `cerebro review --accept-from <curator file>` | Accepts everything one curator proposed, and asks nothing |
| `cerebro admit <collection>/<slug> --title "<name>"` | Adds an article at once, at a path in slug form such as `projects/atlas`. `--identity project=Atlas` gives it a key, and can repeat. |
| `cerebro archive <collection>/<slug>` | Takes an article out at once. `cerebro admit` brings it back. |

## Connect agents

| Command | What it does |
|---|---|
| `cerebro tools <tool> --json '<arguments>'` | Calls a tool as you, and prints the reply |
| `cerebro tokens new <name>` | Makes a token for an HTTP client. |
| `cerebro tokens list` | Lists tokens and when each was last used |
| `cerebro tokens revoke <name>` | Ends a token at once |

## Check answers with eval

`cerebro eval` asks your wiki a set of questions, the way an agent would, and scores the answers. Use it to check that a change to an agent didn't make the wiki worse.

A suite is a YAML file. Each question says what to ask, how to look it up, and what a good answer holds:

```yaml
context: A team's wiki built from its meeting notes, read by an outside agent.
questions:
  - id: launch-date
    ask: When does the Atlas launch happen?
    find: Atlas
    expect:
      article: projects/atlas
      holds: ["9 December"]
      judge: The answer says the launch moved to 9 December.
  - id: blocker
    ask: What blocks the Atlas launch, and who owns it?
    find: Atlas
    expect:
      holds: [Sam Reyes]
      judge: The answer says the security review blocks the launch, and Sam Reyes owns it.
```

| Key | What it does |
|---|---|
| `find`, `query` or `read` | How to look the answer up: a name, a source, or ids |
| `article` | The article the answer must come from |
| `holds`, `lacks` | Words the answer must have, or must not |
| `judge` | What a right answer says, for the decision model to check |

```text
$ cerebro eval atlas.yaml --no-model
atlas: questions, 2 cases, judge none: rules alone, score 1.00, 2 of 2 passed every check
evaluation: 0 decision calls, 0 input and 0 output tokens, $0.0000, 0.0s
```

Read `passed every check` first. It counts the questions whose answer met every check. The `score` is the share of checks each question passed, averaged over the questions, so an easy check such as `article` counts as much as `judge` there.

Cerebro reads the suite's path from the folder you run the command in, not from the workspace. From another folder, give the suite's full path along with `--workspace`:

```sh
cerebro eval ~/wikis/team-wiki/atlas.yaml --workspace ~/wikis/team-wiki
```

Without `--no-model`, the decision model judges each answer against `judge`. Evals have their own daily cap, $2 unless `settings.yaml` says otherwise.

## Good to know

- **`--plain`** prints plain text with no colour or drawing, for logs and scripts.
- **`--json`** prints data as JSON on `status`, `agents list`, `prompts list`, `review` and `eval`.
- **If a command says the store is busy,** a pass or `cerebro serve` is writing to it. Nothing is wrong: try again in a moment.
- **A command never looks in a folder above** the one it runs in. Name the workspace with `--workspace` instead.
- **Tab completion:** `source <(cerebro completion zsh)`, or `bash` or `fish` in its place.
