<!--
Thanks for the pull request. A reviewer should see what changed and why in under a minute.
Write in plain words for a technical lead. No file lists, and no account of how you built it.
Delete what doesn't apply. AGENTS.md has the rules this checks against.
This template is for a change: a fix, a feature, docs. Releases are cut by the maintainer and follow their own shape.
-->

## What and why

<!-- One to three sentences: what a person can do now, or what was wrong and is now right, and why it matters. -->

Closes #

## Changes

<!-- One bullet per change a person or a caller can see. End with lines added and removed. -->

-

## Proof

<!--
- A bug fix: the test that failed before the fix.
- A change to what a model is asked, or to what lands: the result on real models, before and after, with the models and dollars.
- Tests added and removed, and the break each new test catches.
-->

## Upgrading

<!-- What a person must do after upgrading, output a script may read that changed, and any change to how a workspace is stored. Write "None" if none. -->

## Not verified

<!-- What you did not check, as plainly as what you did. Say when a claim is someone else's. -->

## Checklist

- [ ] The change keeps AGENTS.md's five rules: the core knows no domain, a model decides and code guards, an article is free text, an app is not the core, and Cerebro mints no facts.
- [ ] Any new key, flag, construct or word a person sees was agreed with a maintainer first.
- [ ] Docs and output are true of the code, and the words tests cover any new line.
- [ ] `uv run pytest -n 3` passes, and `uv run ruff check src tests checks apps` is clean.
