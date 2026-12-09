# Set up Cerebro for the person you work with

You are a coding agent with a shell, and the person is in this chat. Cerebro builds a wiki from the person's sources and serves it to agents over MCP. Follow these steps in order, and run each check before you go on.

**Check you have all of it.** This file has ten numbered steps, and its last line is `End of setup file.` If you see fewer steps or no such line, you were given a summary or a cut copy. Do not start. Get the exact text with `curl -fsSL https://raw.githubusercontent.com/Endgame-Labs/cerebro/main/docs/agent-setup.md` and read all of it.

Words in angle brackets are yours to fill in. `<folder>` is the workspace folder as a full path, and `<zone>` is the person's time zone. The examples use a project called Atlas. Use the person's own subject in its place.

**Rules for you**

- Never ask for a key, token or password in the chat, and never write one to a file or an environment variable. The person types each one into their own terminal. Cerebro's own messages mention `export FIREWORKS_API_KEY=...` and piping a value in. Those are for the person, not for you.
- Ask the person before anything that spends money, accepts an article, or changes a file outside the workspace, such as their shell profile or an agent's settings.
- Never pass `--approve-suggested` to `cerebro serve`, and never use `cerebro review --accept-from`. Both accept articles the person has not seen.
- Add `--workspace <folder>` to every `cerebro` command after step 3. Do not rely on `cd`, because your shell may not keep it between commands.
- When you hand the person a command for their own terminal, write it out in full: the full path to `cerebro` if step 2 needed one, and `--workspace <folder>` with their real folder.
- On an error, stop that step. Show the person the exact output and the doc it points to. Do not work around it.
- A step that waits on the person is not an error. Do the later steps that do not need it, and list what is waiting in your report.

## 1. Ask the person, all at once

Ask these four things together. Some question boxes hold only four.

1. Where should the workspace go? Suggest `~/wikis/team-wiki`. The folder must be new or empty.
2. A blank workspace, where you write the first agent together, or the `gtm` template, a ready-made set of agents for a sales team? Also ask which models to run on. Every job can run on one of these, so one account is enough:
   - `claude-code`: their Claude plan, through Claude Code signed in on this machine. No key.
   - `codex`: their ChatGPT plan, through Codex signed in on this machine. No key.
   - `anthropic` or `openai`: one API key.
   - `fireworks`, the default: a Fireworks key and a Typesafe key.
3. What should Cerebro read? Notes as Markdown files need no login. So does what you research on the web for them, kept as notes, as [Sources](https://raw.githubusercontent.com/Endgame-Labs/cerebro/main/docs/sources.md#research-from-the-web) shows. These need a login the person enters: `calendar`, `github`, `gmail`, `gong`, `granola`, `linear`, `slack`, `salesforce`. A database or an MCP server needs a source file written first, which [Sources](https://raw.githubusercontent.com/Endgame-Labs/cerebro/main/docs/sources.md) covers.
4. Their time zone and two daily spending caps. Offer the machine's own zone, as an IANA name such as `Europe/Berlin`, and the default caps of 25 dollars each. One cap is for turning records into facts, and one is for writing articles.

In step 8 you connect the agent you are. Ask which agent to connect only if the person wants a different one.

## 2. Install

First run `cerebro version`. If it prints a version, Cerebro is already installed. Tell the person which version it is and ask whether to keep it. If they keep it, skip the rest of this step.

You need `uv`. Check with `uv --version`. If it is missing, ask the person before you install it. Use `brew install uv` on a Mac with Homebrew. Otherwise use this, which leaves their shell profile alone:

```sh
curl -LsSf https://astral.sh/uv/install.sh | env UV_NO_MODIFY_PATH=1 sh
```

It installs into `~/.local/bin`, so call it as `~/.local/bin/uv` if `uv` is not found. `uv` fetches Python 3.13 by itself, which Cerebro needs. The Python a Mac ships is too old.

```sh
uv tool install cerebro-core
```

If it says `cerebro` already exists, an older Cerebro was installed from a clone. Ask the person, then run `uv tool uninstall cerebro` and install again.

**Check:** `cerebro version` prints `cerebro` and a version number, such as `cerebro 0.1.12`.

If the command is not found, `uv tool dir --bin` prints the folder it installed into, such as `~/.local/bin`. Use the full path, such as `~/.local/bin/cerebro`, in every command from here on, and in every command you hand the person. `uv tool update-shell` fixes it for good, but it edits their shell profile, so run it only with their yes.

## 3. Make the workspace

**If they chose `gtm`,** hand them this for their own terminal, and wait until they are done:

```sh
cerebro init <folder>
```

With no options at a terminal, `init` walks them through it: the template, where they pick `gtm`, their name, email, team and web domain, the two caps and the time zone, how Cerebro runs its models (on their Claude or ChatGPT plan, or with model keys) and any keys, the sources, their agent, how many days of data to preview, and the first list of articles to approve. The template needs those answers and logins, so it goes best in their hands. When they are done, go to step 9.

**For a blank workspace,** fill in their answers:

```sh
cerebro init <folder> --provider <provider> --timezone <zone> --extraction-daily-usd 25 --compilation-daily-usd 25 </dev/null
```

`<provider>` is their answer to question 2: `claude-code`, `codex`, `anthropic`, `openai` or `fireworks`. With these options, and `</dev/null` so it reads no terminal, `init` asks nothing. Save its output now. The `claude mcp add` line and the JSON block under it are what step 8 needs, and Cerebro does not print them again. `init` refuses a folder that is already a workspace, but not a folder that holds other files, so check first that `<folder>` is new or empty.

**Check:** `cerebro status --workspace <folder>` prints `workspace`, `agents` and `sources    local` lines. Until step 4 it also prints a `key` line for each key, as `key        TYPESAFE_API_KEY required for fact extraction and grounding: ...`, may print `notice` lines, and ends `[!] Done with warnings`. On a plan it prints a `plan` line in place of the key lines while the program is missing or not signed in, and ends the same way. That is expected. `init` trusts the folder it makes, so `cerebro trust` is not needed.

## 4. The person adds the model keys

**On a plan, with `claude-code` or `codex`,** there is no key. The program must be installed and signed in on this machine, once. [Workspace](https://raw.githubusercontent.com/Endgame-Labs/cerebro/main/docs/workspace.md#run-everything-on-one-provider) says how to install each. If `cerebro status --workspace <folder>` prints a `plan` line, hand them the command it names for their own terminal: `claude`, then `/login`, or `codex login`. Use the sign-in of the plan they want Cerebro to spend. Then go to step 5.

**If the person wants to mix providers,** change the `extraction` or `compilation` line under `models:` in `<folder>/settings.yaml` first. Keep each line's shape. For facts from OpenAI and articles from Anthropic:

```yaml
models:
  extraction: { provider: openai, model: gpt-6-sol, effort: low }
  decision: { provider: typesafe, model: jev-1.13.0 }
  compilation: { provider: anthropic, model: claude-opus-5-5, effort: high }
```

[Workspace](https://raw.githubusercontent.com/Endgame-Labs/cerebro/main/docs/workspace.md) says which providers each job can run on. The model ids above are examples: use the ones the person picks. Then `cerebro status --workspace <folder>` prints a `key` line for each key the models still need, and a `price` line for a model Cerebro has no price for, which a daily cap refuses.

Cerebro's default models need a Fireworks key and a Typesafe key. The Typesafe key is needed while `decision` is on Typesafe. With other providers, use their names, such as `openai` or `anthropic`, in place of `fireworks`, one command for each.

Hand the person these for their own terminal. Each one asks for the key and hides what they type:

```sh
cerebro secrets set fireworks --workspace <folder>
cerebro secrets set typesafe --workspace <folder>
```

**Check:** `cerebro secrets list --workspace <folder>` prints a `secret` line for each provider, such as `secret   fireworks` and `secret   typesafe`, and `cerebro status --workspace <folder>` has no `key` lines.

If the person cannot add keys now, do steps 5, 6 and 8, skip step 7, and say in your report that these two commands and step 7 are still to do.

## 5. Add something to read

**Notes.** Cerebro reads every `.md` file under `<folder>/local/`, whatever its name. Ask the person which notes to copy there. Lines at the top say what a note is about:

```text
Project: Atlas
Date: 2026-11-16

Lena Ortiz said the Atlas launch moves from 2 December to 9 December.
```

**Check:** `cerebro sources check local --workspace <folder>` calls no model. It prints a `listed    local: 1 record ...` line, a `record` line for each note, and `waiting   1 record waits for the next pass ...`.

**A source with a login.** Hand the person `cerebro connect <name> --workspace <folder>` for their own terminal, such as `cerebro connect github --workspace <folder>`. It asks for the login and checks it. For `github`, `linear` and `slack` it also lets them tick what to read. `salesforce` needs the Salesforce command line tool signed in first. Off a terminal `connect` refuses, so you cannot run it for them.

A connected source is read as far back as its window, 90 days for most kinds, and that reading costs money on the next pass. Tell the person before step 7.

**Check:** `cerebro sources check <name> --workspace <folder>` lists the records it would read.

## 6. Write the first agent

Agree with the person what the first article is about and what to call it. An article's address is a collection and a name, such as `projects/atlas`. Then:

```sh
cerebro agents new projects/atlas --workspace <folder>
```

This writes `<folder>/agents/projects/atlas.md` with `heartbeat: [manual]`. Replace its contents with the agent from step 5 of the [quickstart](https://raw.githubusercontent.com/Endgame-Labs/cerebro/main/docs/quickstart.md), worded for their subject, and with `heartbeat: [change]` so a pass runs it.

Then give the article its key. The key matches a line at the top of the notes, so `Project: Atlas` in a note goes with `project=Atlas` here:

```sh
cerebro admit projects/atlas --title Atlas --identity project=Atlas --workspace <folder>
```

**Check:** `cerebro agents list --workspace <folder>` prints `projects/atlas  writer of projects/atlas  heartbeat change`, and `cerebro compile --dry-run --workspace <folder>` prints `projects/atlas  stale  projects/atlas  its first build`.

## 7. Run it once

This is the first step that calls a model and costs money, or spends their plan. It needs the keys or the sign-in from step 4. Without them it fails with `MissingModelKey`, `ProgramMissing` or `NotSignedIn`, so do not run it. Run `cerebro compile --dry-run --workspace <folder>` and tell the person first:

- Its `estimate` line, when there is one: what writing the articles is guessed to cost. It shows none when nothing is stale yet, as on a template's first run, whose list is decided first. Turning the notes into facts is not in it, and its own cap bounds it. On a plan, the line gives what the same work costs at API prices, and the plan's limits are what it spends.
- Every model call is checked against its daily cap before it starts. A day can end over a cap by the calls already under way, which on a large model can be dollars. It can end further over if they approve one article's run past the compilation cap with `--approve-overage`. `cerebro status` shows the overrun.

Wait for their yes, then run:

```sh
cerebro serve --once --workspace <folder>
```

It ends with `wrote     projects/atlas  articles/projects/atlas.md` and `Done: 1 written.`

**Check:** `cerebro status --workspace <folder>` shows `articles` with a count and a `spent      today $...` line. Each article is a Markdown file under `<folder>/articles/`.

## 8. Connect the person's agent

Connect the agent you are, or the one the person named. Each of these changes a settings file in the person's home folder, so get their yes first. Use the lines `init` printed in step 3. They hold the full path to `cerebro`.

- **Claude Code:** run the `claude mcp add` line as printed. Its shape is `claude mcp add --scope user cerebro-<folder name> -- <full path to cerebro> mcp --workspace <folder>`. Check with `claude mcp get cerebro-<folder name>`.
- **Cursor:** add the printed `mcpServers` entry to `~/.cursor/mcp.json`, keeping every other entry.
- **Codex:** add this table to `~/.codex/config.toml`, with the same command and folder:

```toml
[mcp_servers.cerebro-<folder name>]
command = "<full path to cerebro>"
args = ["mcp", "--workspace", "<folder>"]
```

If the printed lines carry `-e` settings and an `env` entry, such as `CEREBRO_SECRETS_STORE=file`, keep them. In Codex's table they go on one line, as `env = { CEREBRO_SECRETS_STORE = "file" }`.

**Check:** `cerebro tools find --json '{"name": "Atlas"}' --workspace <folder>` prints the article id under `matches`. That is what their agent gets. A `pending` entry means the article is not written yet. Once step 7 has run, they restart the client and ask it about their subject, such as "Where does the Atlas launch stand?"

## 9. Keep it current

`cerebro serve` keeps the wiki current, and it keeps spending: each day it can use up to both caps. Tell the person that. If they want it, hand them this to leave running in their own terminal:

```sh
cerebro serve --workspace <folder>
```

It prints `serving   MCP on localhost, a pass every 30 seconds. Ctrl-C stops.` It checks each source every 15 minutes. A changed file is read once it has sat still for 2 minutes, and an article that is already written waits 4 hours before new evidence rewrites it.

**Check:** once they have started it, `curl -s http://127.0.0.1:4747/healthz` prints `ok`. If they have not, say so in your report.

## 10. Report back

Tell the person, in a few lines:

- Where you stopped, if you did not finish, and the exact commands they still have to run.
- What is set up: the workspace folder, blank or `gtm`, each source, and which agent is connected.
- What the run cost: the `spent` line from `cerebro status --workspace <folder>`.
- What needs them: each `key`, `login`, `price`, `failing`, `held`, `failed`, `notice`, `pending`, `review`, `expire`, `waiting` or `refused` line from that same output, and what its last line names after `Check:`.
- What Cerebro proposes: `cerebro review --json --workspace <folder>` lists it. Show them each proposal's `id`, `change`, `target` and `reason`. Accept only the ones they approve, with `cerebro review --accept <id>,<id> --workspace <folder>`, and use `--reject` for any they turn down.
- What to try first: ask their agent about an article, add a note, and read one article under `<folder>/articles/`.
- After they update Cerebro with `uv tool upgrade cerebro-core`: stop `cerebro serve`, then run `cerebro upgrade --workspace <folder>`, which backs the workspace up first and changes no agent file. If it says the release has new or updated files, follow `.cerebro/upgrade/<release>/AGENTS.md` to bring them in. `cerebro upgrade --revert` restores the previous store and facts, not agent files. The [changelog](https://github.com/Endgame-Labs/cerebro/blob/main/CHANGELOG.md) says what each release changes.

## On a Mac with Claude Desktop

Claude Desktop starts Cerebro's MCP server itself. Its config file is `~/Library/Application Support/Claude/claude_desktop_config.json`. Say these to the person when Claude Desktop is their agent.

- **Use full paths.** An app opened from the Dock does not get the shell's `PATH`. Put the full path to `cerebro` in Claude Desktop's config, as `init` prints it. Cerebro looks for `claude` and `codex` on `PATH`, then where their installers put them, as [Workspace](https://raw.githubusercontent.com/Endgame-Labs/cerebro/main/docs/workspace.md#run-everything-on-one-provider) lists. If one is elsewhere, add `"env": {"CEREBRO_CLAUDE": "<full path to claude>"}` to the server's entry.
- **Claude Code from npm needs `node`,** which an app opened from the Dock may not find, so `claude` does not start. Install Claude Code with its own installer, which needs no `node`, or add `node`'s folder to `PATH` in the server's `env`, such as `"PATH": "/opt/homebrew/bin:/usr/bin:/bin"`.
- **Codex installs only from npm,** so `codex` needs `node` the same way. Add `node`'s folder to `PATH` in the server's `env`, as above.
- **Sign in the `claude` program.** On `claude-code`, Cerebro runs the `claude` program, not Claude Desktop. Run `claude` in Terminal, then `/login`, with the account of the plan to spend. `cerebro status` prints a `plan` line until it is signed in.
- **Keys.** A new workspace on a plan asks the Keychain nothing until it keeps a secret, such as a source's login. Set `CEREBRO_SECRETS_STORE=file` in the server's `env` to keep keys in a file only their user can read.

When something fails, these docs say what to do:

- [Runs](https://github.com/Endgame-Labs/cerebro/blob/main/docs/runs.md#when-a-run-fails) for a run that fails.
- [Workspace](https://github.com/Endgame-Labs/cerebro/blob/main/docs/workspace.md#keys-and-logins) for keys and trust.
- [MCP](https://github.com/Endgame-Labs/cerebro/blob/main/docs/mcp.md) for connecting an agent.

End of setup file.
