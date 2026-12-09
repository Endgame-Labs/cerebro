# Workspace

Know what's in a workspace folder, what to commit, where your keys live, and how to move or remove a workspace.

A workspace is one folder of plain files. You edit the files to change what Cerebro does, and Cerebro keeps what it produces beside them. `cerebro init` makes one:

```text
team-wiki/
├── settings.yaml        # models, daily budgets, time zone
├── workspace.md         # who the wiki is for, which every run reads
├── profile.md           # who you are, when you gave init your name or email
├── AGENTS.md            # how a coding agent should work in this folder
├── sources/local.yaml   # reads the notes you drop into local/
├── local/               # your notes, one .md file each
├── agents/              # your context agents
├── articles/            # a readable copy of each article
├── .cerebro/            # everything Cerebro produces
└── .gitignore           # leaves out articles/ and .cerebro/
```

## What to commit

| Path | What it is | In git |
|---|---|---|
| `settings.yaml`, `workspace.md`, `profile.md`, `AGENTS.md`, `agents/`, `sources/` | What you write and review | Yes |
| `local/` | Notes you drop in | Your choice |
| `articles/` | A read-only copy of each article in the working set, rewritten after each run. An archived or merged article has none. To change one, tell Cerebro what to change, as [Tell](tell.md) shows. | No |
| `.cerebro/` | The store: articles, facts, logs and tokens, in one SQLite file | No |
| The secrets store | Model keys and source logins, kept outside the folder | Never |

## settings.yaml

`init` writes this `settings.yaml`:

```yaml
# The models by job, the daily budgets, and the time zone. AGENTS.md says what the rest of the folder is.
id: team-wiki-6f455a   # opens this workspace's secrets store, as cerebro secrets set uses it; one id, one folder
models:
  extraction: { provider: fireworks, model: glm-5p3-flash, effort: low }
  decision: { provider: typesafe, model: jev-1.13.0 }
  compilation: { provider: fireworks, model: glm-5p3, effort: high }
budget:
  extraction_daily_usd: 25   # fact extraction stops for the day past this
  compilation_daily_usd: 25   # article compilation stops for the day past this
timezone: UTC
```

Each model has one job:

| Job | What it does |
|---|---|
| `extraction` | Turns your records into facts |
| `compilation` | Writes articles |
| `decision` | Scores each sentence against its facts, and answers small yes or no questions |

Every job also runs on Anthropic, OpenAI, or a Claude or ChatGPT plan, as [Run everything on one provider](#run-everything-on-one-provider) shows. Change that job's `provider` and `model`, then keep the key with `cerebro secrets set openai` or `cerebro secrets set anthropic`. On Anthropic, OpenAI and the Claude and ChatGPT plans, `cerebro init` offers extraction and decision only the small models, since they run once a record and once a fact. To use another, write it in `settings.yaml`.

With `decision` on Typesafe, extraction decides on the facts it finds with Typesafe's `jev-1.13.0`. A workspace on Fireworks alone runs extraction on `glm-5p3-flash` and decisions on `rune`, and extraction decides on its facts with Rune too, so it needs no Typesafe key. A workspace that decides with Rune flags far fewer contradictions between sources than one that decides with Jev, and marks more facts superseded.

### Run everything on one provider

Pick one provider when you make the workspace, and every job runs on it:

```sh
cerebro init team-wiki --provider anthropic --timezone UTC
```

`cerebro init` at a terminal with no options asks the same as its first model question, Model provider, and writes the same models. It also offers Fireworks alone: every job on Fireworks, with `rune` for decisions, so you need only a Fireworks key. No `--provider` writes that one.

Pick it before the first read. Once a workspace holds facts, keep its extraction on the provider it has, or move it only among `anthropic`, `claude-code` and `codex`, which embed alike. After any other move, every new record fails to become facts, and search fails too. For that move, make a new workspace with `cerebro init --provider` and connect its sources there.

| `--provider` | What you need | Models `init` writes |
|---|---|---|
| `fireworks` (the default) | A Fireworks key and a Typesafe key | `glm-5p3-flash`, `jev-1.13.0`, `glm-5p3` |
| `anthropic` | An Anthropic API key | `claude-haiku-5-5` for facts and decisions, `claude-opus-5-5` for articles |
| `openai` | An OpenAI API key | `gpt-6-luna` for facts and decisions, `gpt-6-sol` for articles |
| `claude-code` | A Claude plan, with Claude Code signed in | the same Claude models, through `claude -p` |
| `codex` | A ChatGPT plan, with Codex signed in | the same OpenAI models, through `codex exec` |

With `claude-code` or `codex` you need no API key. Each model call runs the program on your own plan, so it spends your plan's limits, which your own chats and coding share. Install the program, then sign it in once, in a terminal:

| Plan | Install | Sign in |
|---|---|---|
| Claude, as `claude-code` | `curl -fsSL https://claude.ai/install.sh \| bash`, or `npm install -g @anthropic-ai/claude-code` | `claude`, then `/login` |
| ChatGPT, as `codex` | `npm install -g @openai/codex` | `codex login` |

`cerebro status` prints a `plan` line, and ends with a warning, while the program is missing, not signed in, or signed in with an API key, which bills by the token and not your plan. While it is not ready, a pass sends the program no call, so no call bills a key, and jobs on other providers go on.

- **The decision model** is the small model on these providers, asked every question about a text in one request.

- **Daily caps** still count dollars. A call on a plan costs nothing, so it counts what the same tokens cost on that model's API. The caps then bound how much one day's passes do. Those dollars show labelled `(included in plan)`, as `compilation $0.014 of $25.00 (included in plan)`.
- **A plan's limit.** When the program says your plan's limit is reached, Cerebro calls it no more for the rest of the pass, and the line quotes what the program said, which may say when the limit resets. A call that fails for any other reason is tried again.
- **Search** on these providers, and on Anthropic, embeds on your machine, by the words a text shares. It costs nothing, and it is weaker than an embedding model:
  - Search finds a fact reworded in other words less often.
  - When a record is read again, the model may word a fact a little differently. A fact keeps its id only when it reads close enough to the old one, and these embeddings see fewer rewordings as close, so more facts get a new id.
  - The facts layer spots a fact said twice in other words less often, so it keeps both.
- **Where Cerebro looks for the program:** your `PATH`, then where its installers put it. For `claude`, that is `~/.local/bin`, `~/.claude/local`, `/opt/homebrew/bin` and `/usr/local/bin`. For `codex`, it is `/opt/homebrew/bin` and `/usr/local/bin`. Set `CEREBRO_CLAUDE` or `CEREBRO_CODEX` to its full path to choose one.

`effort` sets how much a model thinks before it answers: `none`, `low`, `medium`, `high`, `xhigh` or `max`. Leave it out to keep the model's own default. On `claude-code`, the `claude` program ignores `none` and uses its own default.

A reply's thinking counts toward the model's output limit, so a higher effort leaves less room for the text. A reply cut at that limit lands nothing. The writer is asked once to write it again shorter, unless it was already asked to hand in or its `tokens_per_run` is spent. On Fireworks, `glm-5p3`, `glm-5p3-flash`, `deepseek-v4p1-flash` and `qwen3p8-max` hold a reply to 65,536 tokens, and a writer on one of them is told so.

### Write articles with Claude

To have Claude write your articles, point the compilation job in `settings.yaml` at Anthropic, then keep your key:

```yaml
models:
  extraction: { provider: fireworks, model: glm-5p3-flash, effort: low }
  decision: { provider: typesafe, model: jev-1.13.0 }
  compilation: { provider: anthropic, model: claude-opus-5-5, effort: high }
```

```sh
cerebro secrets set anthropic
```

- **`effort`** becomes Claude's own effort, with its thinking on. A model with no `xhigh`, such as Opus 4.6, takes `max` for it.
- **`none`** thinks as little as the model allows. That is `low` on a model that always thinks, such as Opus 5.5, thinking only between tool calls on Sonnet 5.5, and no thinking on the rest.
- **An older model, such as Haiku 4.5,** takes a thinking budget in place of effort, from 2,048 tokens at `low` to 32,768 at `xhigh` and `max`.
- **To run every job on Claude,** start with `init --provider anthropic`, as [above](#run-everything-on-one-provider).

A model call that times out, hits a rate limit or meets a server error is tried again, 3 times by default. Extraction does not try again a call the provider answers with HTTP 408.

A refused key is never tried again, and neither is a credit balance or spend limit the provider says is spent, even when it sends that as a rate limit. When an article's run meets either, no more calls go to that host until the next pass, and calls to other hosts go on. Through a gateway, that host is the gateway's.

To change how many times a job's calls are tried again, add `retries` to its model in `settings.yaml`:

```yaml
models:
  extraction: { provider: fireworks, model: glm-5p3-flash, effort: low }
  decision: { provider: typesafe, model: jev-1.13.0, retries: 1 }
  compilation: { provider: fireworks, model: glm-5p3, effort: high, retries: 5 }
```

An agent's reply may take 10 minutes to start, as a model that thinks first can be silent. Once it starts, it counts as timed out only when nothing new arrives for a minute, so a long reply that keeps coming finishes.

The decision model scores each sentence an agent writes from 0 to 1. A sentence under 0.6 lands marked as not fully backed by the facts it cites. To change that floor for every agent, set `min_grounding`. An agent's own `min_grounding` takes its place, as [agents](agents.md#how-cerebro-checks-what-an-agent-writes) shows.

```yaml
min_grounding: 0.7
```

### Model calls through a gateway

If your company sends every model call through its own gateway, point Cerebro at it with a `providers:` block in `settings.yaml`. Every call goes there: agent runs, decisions, facts, embeddings and key checks.

```yaml
providers:
  base_url: http://gateway.example.internal:8769   # shared: swaps the host, keeps each provider's own path
  headers:
    X-Example-Context:              # a mapping is sent as one JSON object, text values only
      service: example-wiki
      org_id: org_123
      call_name: "{call}"           # filled by Cerebro on each call
      agent: "{agent}"
      run_id: "{run}"
    X-Example-Key: { secret: gateway-key }
  fireworks:
    headers:
      X-Example-Context: { target: https://api.fireworks.ai }   # merged over the shared mapping
  typesafe:
    headers:
      X-Example-Context: { api_format: jev }
```

- `base_url` and `headers` at the top apply to every provider. A provider's own block, such as `fireworks:`, takes the same two keys and overrides them. Its header mapping is merged over the shared one.
- A header's value is text, a mapping of text, or `{ secret: name }`, read from the secrets store. Keep it with `cerebro secrets set gateway-key`.
- With a `base_url`, Cerebro never sends the provider's own key. It sends `Authorization: Bearer unused`. If your gateway wants a key, keep it as a header, as `Authorization: { secret: gateway-auth }`, which replaces that line.
- A number or a list inside a header mapping stops every command with its line. Quote it, as `org_id: "123"`.

Cerebro fills three placeholders on each call. A placeholder with nothing to fill leaves its key out of the JSON.

| Placeholder | Holds |
|---|---|
| `{call}` | The kind of call: `agent_run`, `decision`, `key_proof`, `extraction`, `embedding`, `extraction_decision`, or the name of the prompt a source asks with |
| `{agent}` | The agent's id, on an agent run only |
| `{run}` | The run's id, on an agent run only |

Any change to the `providers:` block means you trust the workspace again with `cerebro trust`. `cerebro status` shows where calls go:

```text
models     fireworks, openai, anthropic, typesafe calls go to http://gateway.example.internal:8769
```

If the gateway refuses a call with 401, 402 or 403, the pass stops and says why, and the next pass tries again. Any other error fails that call alone. If every call fails with 400, check `base_url` and the headers in `providers:`. Your daily caps still apply.

Other keys you may want, each with its own guide:

| Key | What it sets | Guide |
|---|---|---|
| `budget:` | Daily caps per job | [Runs](runs.md) |
| `schedule:` | How often sources are checked, and how long an article waits between rewrites | [Runs](runs.md) |
| `serve:` | Port, host and the names a server is reached by | [Deploy](deploy.md) |
| `providers:` | A gateway that model calls go through | [Above](#model-calls-through-a-gateway) |
| `min_grounding:` | The score under which a sentence lands marked as not fully backed | [Agents](agents.md#how-cerebro-checks-what-an-agent-writes) |

A misspelt key stops every command with one line that names it, so a typo never goes unnoticed:

```text
Error: settings.yaml: line 8: unknown key "extration_daily_usd": delete it, or fix its spelling
```

## workspace.md and profile.md

`workspace.md` says who the wiki is for. Every agent reads it, so a few plain lines here steer every article. Its top lines name the workspace and your own email domains, so Cerebro can tell your people from everyone else's:

```markdown
---
name: team-wiki
identity:
  name: Example Co
  domains: [example.com]   # your own email domains: people at one are your side
---

Who this workspace is for, in a few lines. Every run reads this file.
```

To use fiscal time ranges such as `this_fiscal_year`, add one line to its body, such as `The fiscal year starts February 1.`

`profile.md` says who you are. A connected agent reads it, so it knows who it's helping and how you like to be briefed.

## Keys and logins

Cerebro keeps keys in a secrets store outside the folder: your system keychain when one works, or else a file only you can read under `~/.config/cerebro/secrets/`. A workspace that keeps no key, as one on a Claude or ChatGPT plan, never opens the keychain.

| To keep | Run |
|---|---|
| A model key | `cerebro secrets set fireworks` |
| A source's login | `cerebro connect <source>`, which checks it first |
| Anything else | `cerebro secrets set <name>` |

Make each model key in its provider's console:

| Provider | Make a key at |
|---|---|
| Fireworks | [app.fireworks.ai/settings/users/api-keys](https://app.fireworks.ai/settings/users/api-keys) |
| Typesafe | [console.typesafe.ai/keys](https://console.typesafe.ai/keys) |
| OpenAI | [platform.openai.com/api-keys](https://platform.openai.com/api-keys) |
| Anthropic | [platform.claude.com/settings/keys](https://platform.claude.com/settings/keys) |

`cerebro secrets list` shows the names kept, never the values. A key in your environment, such as `FIREWORKS_API_KEY`, works too. Cerebro masks every stored value in everything it keeps, logs or sends to a model.

## Trust

Cerebro runs a workspace only from a folder you trust, since its files tell a model what to do and may run scripts. `init` trusts the folder it makes. A workspace you clone from git needs one command first:

```text
$ cerebro trust ~/wikis/team-wiki
read      sources/local.yaml: kind files, files local/**/*.md
store     class sqlite, .../team-wiki/.cerebro/cerebro.sqlite
agents    1 agent file, each instructions to a model
trusted   .../team-wiki
```

Until then, `cerebro status` shows what trusting it would allow, and runs nothing.

A copy of a workspace on the same machine carries the original's id, so a plain `cerebro trust` refuses it. Run `cerebro trust --new-id <folder>` instead. The copy gets an id of its own and an empty secrets store, so keep its keys again.

## Remove a workspace

A workspace keeps three things outside its folder: its keys, the record that ties its id to the folder, and its trust record. Before you delete the folder, run `cerebro forget` in it. It leaves the folder for you to delete:

```text
$ cerebro forget --yes
...
removed  the trust record of .../team-wiki, from .../.config/cerebro/trusted.json
left     the folder .../team-wiki and its files stay as they were
left     an MCP client entry you added from the line init printed: run claude mcp remove --scope user cerebro-team-wiki for Claude Code, or delete cerebro-team-wiki under mcpServers in Claude Desktop's or Cursor's config
```

Forgot to run it first? Run `cerebro forget` in a folder with no workspace, and it lists what deleted workspaces left behind.
