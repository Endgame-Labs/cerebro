# Changelog

What changed in each release, newest first.

## 0.1.5 (unreleased)

- **A fact the facts layer found out of date reads `retracted`.** Each fact now reads the status Factoid gives it. A fact a later fact took the place of reads `superseded`, `ended` or `corrected`. A fact another one disagrees with reads `contradicted` and still stands, so a query, a `read` and an article's count of facts keep it. A fact only an earlier save of its record gave reads `replaced`, where it read `superseded`, and a reply gives when it was replaced as `replaced_at`, in place of `superseded_at` and `revision`. The writer and the judge see each status, and the judge is told that a fact that no longer holds backs only what was.
- **A writer states a disputed fact as plain truth.** A contradicted fact's line in a writer's evidence now names the fact it disagrees with, which the writer may cite, and the writer is told to say the facts disagree and give the other side. The judge backs a sentence that says so, and marks a plain statement of either side. Once the other side is taken back, the fact reads to both as one that stands.
- **Factoid's extractor does not know what a record is about.** It now reads a line that names the record, its keys and the ids it links, as `This Record is about Acme Works, acme.example.`, and each fact it gives carries the record's keys. A record whose keys change is read again, even when its text is the same, so its facts carry the new keys. That read costs what extracting the record costs.
- **An agent keeps text whose fact no longer stands until its cooldown ends.** An agent now runs on the next pass, whatever its cooldown, once a fact its text cited at its last run stops standing, as when a later save of its record no longer gives it. Before, only a fact you took back did this.
- **A record its source removes takes back a fact another record still states.** Cerebro now withdraws the record, so a fact only it stated stops standing and one another record also states stands. Its lines stay until their agent writes again, which it does at once. Taking back a tell withdraws it the same way, and brings back what its facts corrected, superseded or ended.
- **`cerebro status` counts a contradicted fact as current.** Its facts line now counts them apart, as `facts     40 current, 2 contradicted, from 12 records`.
- **A query's `since` misses a fact a later record said again.** `since` now counts from when a fact was last said, as `window` does.
- **`facts: revisions_kept:` caps how many earlier saves keep their facts.** Every earlier save now keeps its facts, so the key is gone. A `settings.yaml` that sets it is refused with a line that says to delete it.

### Upgrading

- 0.1.5 cannot read a workspace an older Cerebro made, and stops with a line that says so. Move `.cerebro/cerebro.sqlite` and `.cerebro/factoid/` aside, and the next run starts anew.
- Starting anew loses what people told Cerebro, their decisions on proposals, and app records such as notes. Every record is extracted again. On the default models that cost about 3 cents for each 1,000 words of a record's text, so a 300-word email cost under a cent. The figure comes from one run of three made-up records, of 47, 284 and 1,138 words, on an empty workspace, which cost $0.0395 in all.
- Delete `facts: revisions_kept:` from `settings.yaml` if you set it.
- An app or an agent of your own that read a fact's `superseded_at` or `revision` reads `replaced_at` now. No reply numbers the saves.
- A `Store` of your own needs `states_ending(suffix)`, which gives the keys of the state kept whose name ends with `suffix`.

## 0.1.4

- **`cerebro serve` misses an edited agent file until you restart it.** It now reads agent files again before each pass, so a file you save runs on the next pass, unless its heartbeat is `manual`. An agent woken only by `hourly`, `daily` or `weekly` runs at once on each article it last wrote from the old file. A change to `extensions.py` still needs a restart.
- **A fact or record you take back still shows as live.** When you take back a fact or a record an article cites, a line that cites only what you took back comes out on its agent's next run there, which is the next pass whatever its cooldown, or when you run it if its heartbeat is `manual`. A footnote of a fact or a record you took back reads `retracted` in place of its source and quote, and the judge and the writer are told it backs nothing. A query of the `mcp-requests` log marks a tell you took back `retracted` and leaves out its words, and a `read` of a record you took back says `record <id> was retracted`.
- **A note you take back still shows in Notes.** Notes has a new `delete_note`, as `delete_note { "id": "2026-11-20-export-plan" }`, and any note you take back counts as deleted. A deleted note is gone from every listing and query of notes and from a session's five newest, it cannot be revised, and its facts are taken back. The workspace still holds its words.
- **A query of an app's records still lists a record you took back.** A query of an app's records and `Workspace.records` now leave out those a retract took back, and a query says how many, as `1 record of note was retracted, so the query left it out`. A query by `collection` alone now filters as any field does, and gives no `collections` or `recent`. Notes has a new `browse_notes` that lists a collection as a folder does, without the notes' text.
- **A field's fact carries the time Cerebro first read it, not its record's date.** A field's fact is now dated by its record's time, and a record with no time, or one still ahead, such as a meeting to come, is dated when it is read. The same value at a new time adds no fact and keeps its date, for one small model call at most. The gtm template's calls and opportunities writers and its people overview now read every fact of their article, whatever its date, so a deal or a person untouched for a year still shows its fields.
- **A curator's held list leaves out a record's fields.** A `held` line now takes `fields`, as `- held: { fields: [status, due] }`, and shows the curator each named field of a held record that has a value. A text field you name, such as a calendar's `description`, shows the record's text to the curator.
- **An article whose one-article agent you renamed or removed lingers, and only a curator can archive it.** `cerebro status` now names such an article `leftover`, with the command that takes it out. Where no curator keeps its collection, `cerebro archive <id>` takes it out at once, and `cerebro admit <id>` brings it back at once.
- **An admit refused because a key found an article does not say which key.** The line now names the key as the article holds it, as `admit: things/alder is in the working set already, and holds the key code T-Alder`. The docs now say a key names one article in its collection unless a source shares it, such as a Slack channel, and that a link relates articles without a shared key.
- **A record binds to an article by one shared key, even when a stronger key tells them apart.** Binding now follows the rule the admit check uses, so two things with one domain and two ids stay two. The first run's list and `cerebro review` count the records an admit would bind by the same rule, and count none by a key the admit leaves on the article that holds it.
- **A Salesforce task, event or email binds to a contact's article as if it were the contact.** Salesforce tasks, events and emails now only carry their parties' addresses, as Gmail does. Their facts still reach the people, but their fields land only on what they are logged on.
- **A curator or the first run's list files an article whose name or key holds a saved secret.** Such an admit is now refused, and so is a link whose key holds one, with a line that says what to change. A masked key would bind every record whose key masks alike.
- **The command line prints a secret whole when Cerebro kept it before you saved it.** `cerebro status`, `cerebro eval`, `cerebro tools`, and the lists of the first run and `cerebro review` now mask what they print with every secret you saved. They mask as an MCP or JSON API reply already does.
- **A secret you save after Cerebro kept it can reach a model partly shown.** What an agent reads now masks the whole value before any line is cut to fit, so no part of it reaches the model. This covers held records, the reasons on proposals and admits, quotes and titles.
- **`cerebro sources check` fails a working database source.** `cerebro sources check <name>` on a database source now opens it, read only, with a query that reads no table, and says `the database opens, read only`, or stops and says why it does not open. Once Cerebro reads a Postgres source's login, it masks each password in it wherever it appears, in facts and articles too. A password under 6 characters is never masked, so use a long one that is not a common word.
- **A failed model call keeps none of the provider's reply.** A failed call to the decision model now ends with what the provider replied, masked and cut at 300 characters, as `answered HTTP 400: check the model id and the request. The reply said: ...`. You can see why a request was refused.
- **A redirect from the facts layer's model fails as `factoid failed: 'data'`, with no advice.** The call now fails with a line that names the status and says to check `providers` in `settings.yaml`. Cerebro does not follow the redirect, so your key stays with its host, and the next pass tries again.
- **Near-match linking hides a failed decision call.** When the decision model fails to judge a near match, the pass now says so in one line, as `failed    facts: linking 2 facts by a near match failed: <why>`. Each fact keeps its other links.
- **A query on a field that no article fills says to check the field's name.** A `query` that filters on a field the articles have but none fills now says `owner on projects holds no value`, in place of `check its name`. A field no article has still says to check its name.
- **You cannot run a workspace as of a set day.** Set `CEREBRO_TODAY` to a date, as in `CEREBRO_TODAY=2026-11-20 cerebro serve`, to run a demo or a test as of that day. Time ranges such as `last_30_days`, the date writers and the judge are told, a first run's 14 days and `behind:` in a files source's `window:` count from it, while schedules, leases and the times Cerebro records keep the real clock. A value that is not a date stops the command with a line that says what to write.
- **The first run's screen leaves copies in your scrollback, loses headings and miscounts.** On a terminal, a resize no longer clears the screen into your scrollback, and a list you scroll shows each group under its heading. What the screen showed stays in place once you approve, and a stage's `complete` count counts only its own work.
- **A front matter value with parentheses comes out escaped.** A value such as `kind: Beagle (dog)` is now written as it reads, with no escapes. A character a renderer reads as markup, such as `<`, is still escaped.
- **A Gong call's title keeps its HTML escapes.** A title that Gong sends with escapes such as `&amp;` now reads as its characters in the record's title and text. So `R&amp;D sync` reads as `R&D sync`.
- **The docs leave four small questions open.** They now say that grounding does not check how long an article is, how to run `cerebro eval` on a suite from another folder, and how to check on a long `serve --once` from another shell. They also say that a scheduled run that fails tries once more on the next pass.

### Upgrading

- In a gtm workspace, copy three agent files from `<clone>/src/cerebro/templates/gtm/agents/` over the files of the same name in your workspace's `agents/`: `calls/article.md`, `opportunities/article.md` and `people/subagents/overview.md`. `<clone>` is the clone you installed 0.1.4 from. This replaces any edit you made to them.
- If you edited one of those files, keep yours and change its `- facts: { window: last_365_days }` line to `- facts: {}` instead.
- The next pass runs each of those agents again on its articles, since its file changed.
- Field facts Cerebro read before the upgrade keep the date it first read them. A field gets its record's date once its value changes.
- An app of your own that read `retracted`, `collections` or `recent` from a query of its kind finds them gone. A query of its kind and `Workspace.records` now leave out what a retract took back.
- A row of the `mcp-requests` log that an older Cerebro wrote for a tell keeps the tell's words after you take it back, since the row does not name the record the tell made.

## 0.1.3

- Grounding no longer cuts or rewrites what a writer wrote. The decision model scores each sentence from 0 to 1 against the facts it cites, and the writer gets the sentences under the floor back once, with each score and why, while it can still revise. A sentence still under the floor lands with the footnote `[^unsupported]: Not fully backed by the facts it cites.`
- The floor is 0.6. Set `min_grounding` in `settings.yaml` for every agent, or in an agent's front matter for that agent. A heading is read as context and never marked, a mark never lands inside code, and a Chinese or Japanese sentence ends at its full-width stop.
- A run's line counts what grounding marked, as `grounding projects/atlas: marked 1 sentence not fully backed`, and each sentence's score and why stay on the run's row of the `agent-runs` log. `cerebro compile --article` prints that line too, and `cerebro status` counts from each agent's latest run. With no decision model, nothing is scored or marked, and the run says how many sentences it left unscored.
- When you take a fact or a record back, or a source removes the record, Cerebro takes out the lines whose every cited fact was taken back, from text its writer did not rewrite in that run. Text a writer just handed in is never cut, and a take-back by a curator, an agent or an app cuts nothing.
- A record an app keeps, such as a note, stays taken back once you retract it: a pass reads no facts from it, and a later save of it by an app or an agent stays taken back too. A version you write after the retract is read again, unless you write it in the same second.
- A retract that stops partway, of a record or a fact, is finished by the next pass. `retract` and a tell say when one is filed but stopped partway, and `cerebro review --accept` exits 1 when a retract it accepted is left unfinished.
- A query of an app's kind says which records it lists a retract took back, as `record <id> was retracted`, and gives an app their ids in `retracted`. A Notes session ends such a note's line in its list of the newest notes with `, retracted`.
- A writer is told which article it writes, so one whose evidence holds the facts of many articles writes about the right one. It is also told of each bracketed number, such as `[1]`, that cites nothing, and asked to cite by id, take it out, or keep it when it is no citation.
- When a second record states a fact again, the footnote shows each record's words under that record's name, as `a.md "..." · b.md "..."`, so no footnote quotes words its record does not hold. A writer, the judge, `read` over MCP and the JSON API show a fact the same way.
- A writer whose model hands in no text and gives no reason, even when asked again, now fails its run, and a later pass tries it again. A subagent that does this keeps the part it had. An agent that says it has nothing to write still shows `wrote nothing` and is no failure.
- When a run fails, is cut or stops after a writer's first hand-in, that text still lands. When the run failed, a `warning` line says why, in plain words.
- An agent's replies stream, so a long reply that keeps coming finishes. A reply may take 10 minutes to start, as a model that thinks first can be silent, and then times out only after a minute with nothing new.
- `retries` on a model, in `settings.yaml` or in an agent's `model:`, sets how many times a timeout, a rate limit or a server error is tried again. It is 3 by default, and a refused key is never tried again. Each try is checked against your cap before it starts, and each failed try counts in what its run spent.
- A run's `ran` line splits its cost into writing and checks once the checks cost anything, as `$0.0155 (writing $0.0150, checks $0.0005)`. Its row in the `agent-runs` log keeps `input_tokens` and `output_tokens`.
- Through a gateway, only a 401, 402 or 403 stops the pass. A 400 fails that one call, and the pass goes on.
- A failed call to the decision or extraction model, and the line that stops a pass at a gateway, say what to do for the status. A refused key points at the key, or at `providers:` in `settings.yaml` through a gateway. A 402 says payment is due at the provider, a busy or failing provider is named as busy or down, and any other status points at the model id and the request.
- A first run is quicker. Each curator runs once, side by side, from what your sources hold of the last 14 days, and proposes what clearly matters. Later passes fill in the rest, and a curator that fails runs again on a later pass.
- What you approve is written once, from those 14 days, from any older line you tick, and from the older records of its own collection that its keys bind. On the list, an older record reads `not weighed yet: older than 14 days`. When older records still wait once every build has run, a `notice` line says how many, and `cerebro serve` reads them on its next passes.
- The first run no longer asks what you want to see first, and `cerebro serve --see-first` is gone.
- The first run's list counts under an article the records it would bind, as `4 records`. An article one curator proposes in another collection, such as what an item hangs off, is a line you can tick, joined with that collection's own proposal of it. A line you tick again on its own lands on its own.
- A record that shares only its name with an article no longer lands on it when its `email`, `domain` or another key a source weighs above 0 differs. The first run's list no longer counts it there.
- `cerebro review --accept-from` decides each file it names on its own, and says which had nothing waiting. It also takes a curator's first list that a later pass filed.
- A curator that carries out an approved admit by the article's path keeps the name you approved, and can bring back an archived article that way.
- `cerebro agents new <collection>/curator` writes a `held: {}` line, so the new curator sees the records your sources hold for its collection.
- On a first run, a curator's `held` line no longer leaves out a record that links only to articles nobody has made or proposed yet.
- A field's fact keeps the value as your source gives it. A value that is another record's key, such as a parent's id, is no longer shown as that article's title and path.
- A row of a files source's csv, jsonl or json file leaves a column with no value, or only spaces, out of its text, so the facts layer no longer reads the next column's name as its value.
- Each `sql` line's rows get ids of their own, so two `sql` lines on one source no longer drop each other's rows. A row's footnote quotes the row, and the same query spaced apart keeps its ids.
- With Factoid 0.1.30, when you edit a record, the sentences you left alone keep their facts.
- Salesforce reads each account, contact, user and deal by its own id once it is admitted, with the tasks, events and emails logged on it. An account's contacts, deals and owner are no longer read with it. So `opportunities.closed_since` goes: delete it if your `sources/salesforce.yaml` sets it, or the source stops with a line that names it.
- A Salesforce source answers two new questions a curator asks with `fetch`: `opportunities_past_due`, an account's open deals past their close date, and `opportunities_closed`, its deals closed in the last `days`, 90 by default.
- A Salesforce record admitted and then deleted before a pass read it is removed on the next pass, and its article archived.
- A `query` line on facts takes a list for `classes` and `kind`, as a `facts` line does. A collection query says how many articles it left out for lacking a field it filters on.
- After a pass is killed, the next pass takes over every lease it held, not only the first, so no agent waits for one to lapse.
- The table in the `AGENTS.md` that `cerebro init` writes into a new workspace renders as a table.
- The gtm template's curators say what clearly matters first. Its calls, opportunities and people curators propose an item's account beside it when nobody has, and the opportunities and people curators follow a deal or a person that moved to another account. The opportunities curator also asks for an account's past-due deals and those closed in the last year, and the people curator for the contacts of each account the wiki keeps.
- The docs say which article fields Cerebro keeps beside a source's own, where a one-article agent's title comes from, how two collections that read each other compile, and who may take a fact back.
- `sql` row ids changed in 0.1.3, and so did the evidence line of a fact a second record restates or whose record id holds a colon, as Slack's and Granola's do. After an upgrade, every agent whose evidence holds one runs once more, on the first pass its cooldown allows. Nothing is doubled or lost.
- A fact a 0.1.2 workspace tied to an article by a shared name alone comes off that article when its keys next change. If the record takes that name from a field rather than a key, the fact comes off at the first key change after the record changes at its source and `cerebro distill` reads it.
- A record not read since 0.1.2, such as a note carrying a party's email, has its facts taken off the article it names when that article's keys change, and not linked to a later article that holds another email or domain, until the record changes at its source and `cerebro distill` runs.
- A subagent with no `model:` of its own is now charged at the model it runs on, the compilation model in `settings.yaml`, not at its composer's. If its composer names a cheaper model, a pass counts more toward your cap than before, and `cerebro status` and the `agent-runs` log name the model it ran on.
- `repair` goes from `compile:` in `settings.yaml`, and from the gateway's `{call}` values, since grounding rewrites nothing. If your `settings.yaml` sets `compile: { repair: ... }`, delete it, or every command stops on it. If you copied `prompts/repair.md`, delete it too: nothing reads it now, and `cerebro status` says so.
- A prompt you copied into `prompts/` with `cerebro prompts eject` keeps the words it had, so a copy of `rules` or `unwritten` still tells writers a sentence is cut. Delete the copy, run `cerebro prompts eject rules` or `cerebro prompts eject unwritten` for the new words, then make your edits again.
- A gtm workspace made before 0.1.3 keeps its old agent files, and no command updates them. Their curators do not ask for the contacts of each account the wiki keeps, or for its late or closed deals, which Salesforce no longer reads with the account. Their deal and people writers look for an account path in brackets that no fact gives now. First copy your agents aside with `cp -R agents agents-0.1.2`, since the next step replaces every file of the same name. From your workspace folder, run `cp -R <clone>/src/cerebro/templates/gtm/agents/. agents/`, where `<clone>` is the clone you installed 0.1.3 from, so the files match the version you run. Then bring back your edits from `agents-0.1.2`, and delete again any file you had removed.

## 0.1.2

- Salesforce email is cleaned the way Gmail's is, so quoted replies, forwarded headers and signatures no longer become facts. In Gmail and Salesforce alike, a forward with nothing written above it is kept whole, since it may be the only copy of a customer's words.
- Salesforce tasks logged from an email are cleaned the same way.
- Links and inline images in email lose their markup, so an address or a number reads as written, and an image line no longer makes a short reply or a forward disappear.
- A sentence written under a short sign-off such as "Thanks!" is kept.
- Grounding keeps a short label over a list, such as "Your side (Dana Wu):", when the facts under it hold its names and figures.
- A run cut short by its budget keeps the fields it set only when some of its text stands, for a composed article's agents as for a writer.
- Key names in an admit or a link are read as your sources write them, whatever their letter case or spacing, and a link decision you made holds under any spelling of its key.
- A curator carrying out your yes is recorded as its own act, citing your decision.
- Over MCP, a find, a facts query, or a log or collection query that matches nothing says why. The waiting note shows only on replies that succeed, and it counts the proposals that wait for a person, as `cerebro status` does.
- A run's warnings are kept for what you must act on. On a terminal its last line names what waits for you, a source's note is said once a pass, and the safety edits made to an article are one count on its line, kept in full in the run's log.
- A pass's plain output leaves out counts of zero, but still says when a source listed from the start holds nothing. Under `cerebro serve`, the daily-cap stop line is said once.
- A first run numbers its discovery rounds, and guided init says the full run can take an hour or more on a busy workspace.
- The gtm template writes an account's stakeholders as sentences with working links, its calls article reads a call's account and attendees whole, and its agents look up facts in the query tool's own shape.
- Three tests that failed now and then are steady.

## 0.1.1

- The README's Try it is four lines: clone, install, and a guided `cerebro init` that sets up the rest.
- The README says what an update before 1.0 can do to a workspace, and what carries over.
- The test suite passes on a tagged release.

## 0.1.0, first release

- Cerebro builds a wiki from your sources, such as notes, mail, calls and tickets, and keeps it current in a workspace of plain files.
- Agents you write in markdown write the articles, and every sentence cites the fact behind it.
- Claude, Cursor or any MCP client can read the wiki and tell it what changed.
