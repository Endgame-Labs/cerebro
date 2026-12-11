"""What `status` shows of what went wrong: each daily cap the day's spend reached
and what the last passes left waiting for it, or when its calls resume, the agents whose last run failed, the runs
held after failing and when each runs again, the records that failed on their last try, the models the catalog
has no price for while a cap is set, and the agents whose own model has no key. Also the plain reads shown
beside them: the workspace's id and time zone, the hit and miss counts of the requests, and the articles
archived. Each is read from what a pass keeps; nothing here runs or writes anything. `check` is what the last line
names to check, in order."""

from __future__ import annotations

from datetime import datetime, timedelta, tzinfo
from typing import TYPE_CHECKING, Any

from .article import holds_text_of
from .budget import Spend, spent_words, stop_line
from .clock import stamp
from .compile import FAILED_WAIT, FAILED_WAIT_MOST
from .lookup import REQUESTS
from .models import ModelSpec, price_of
from .project import zone_of
from .records import CLAIMED, RETRY, TRIED, told_extracting
from .run import WROTE_NOTHING
from .runner import KEPT_FAILED, STOPPED

if TYPE_CHECKING:
    from .agent import Agent
    from .app import Cerebro

__all__ = ["cap_line", "gather", "price_line"]


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}" + ("" if n == 1 else "s")


def _when(at: str) -> datetime:
    return datetime.fromisoformat(at)


def _clock(at: datetime, zone: tzinfo) -> str:
    return at.astimezone(zone).strftime("%H:%M %Z")


def caps_reached(workspace: Cerebro, now: datetime, spend: Spend, stopped: Any) -> list[dict[str, Any]]:
    """Each cap today's spend reached: the setting, the layer, the cap, what the day spent so far, past the cap too, as
    an approved run spends, when the cap was met, and when calls resume, at midnight. With them, what the last passes
    left waiting for it, `records` and `agent_runs`, by `stopped`, the state a pass keeps, while the cap stands
    reached on the day they counted, by the same call or a later one, as after a raise to less than the day's spend."""
    kept = {stop.get("cap"): stop for stop in (stopped or {}).get("stops") or []}
    out, day = [], workspace.ledger.day
    for crossing in spend.reached():
        stop = kept.get(crossing["cap"]) or {}
        if stop and day(_when(stop["at"])) == day(now):  # kept today: a later crossing keeps it
            crossing |= {kind: stop[kind] for kind in ("records", "agent_runs") if stop.get(kind) is not None}
        out.append(crossing | {"spent": round(spend.spent(crossing["layer"]), 6)})
    return out


def cap_line(reached: dict[str, Any], zone: tzinfo) -> str:
    """The line `status` leads with for a cap reached, the stop line in the workspace's zone: what waits
    for it, by the counts a pass kept, or when calls resume, with none kept."""
    return stop_line(reached, zone)


def cap_check(reached: dict[str, Any], zone: tzinfo) -> str:
    layer = reached["layer"]
    return (f"{spent_words(layer)}: {layer} calls resume at {_clock(_when(reached['resumes']), zone)}, "
            f"or raise budget.{reached['cap']} in settings.yaml")


def runs_by_agent(workspace: Cerebro) -> dict[str, list[dict[str, Any]]]:
    """Every row of the `agent-runs` log, by agent, oldest first, read in one go: the log can be long."""
    out: dict[str, list[dict[str, Any]]] = {}
    for row in workspace.store.rows("agent-runs"):
        out.setdefault(str(row.data.get("agent")), []).append(row.data)
    return out


def grounding(workspace: Cerebro, runs: dict[str, list[dict[str, Any]]]) -> dict[str, dict[str, int]]:
    """What grounding did on each article, by its path, over the latest run that landed text of each agent with a part
    on it now, as the run's line in the `agent-runs` log keeps it: the counts `status` adds up. A clean article is
    left out."""
    latest: dict[tuple[str, str], dict[str, int]] = {}
    for agent, rows in runs.items():
        for row in rows:
            if "article" in row:  # a run whose text landed, with no `grounding` when it was clean
                latest[(agent, str(row["article"]))] = row.get("grounding") or {}
    read = {a.identity.id: a for collection in {article.rpartition("/")[0] for _, article in latest}
            for a in workspace.store.query(collection)}  # one read per collection, not one per (agent, article)
    out: dict[str, dict[str, int]] = {}
    for (agent, article), tally in latest.items():
        if not holds_text_of(read.get(article), [agent]):
            continue  # its text is no longer on the article
        for kind, n in tally.items():
            kept = out.setdefault(article, {})
            kept[kind] = kept.get(kind, 0) + int(n)
    return out


def failing(workspace: Cerebro, runs: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Each loaded agent whose last run failed: when it last failed, since when its runs fail, and why."""
    out = []
    for agent in workspace.agents:
        rows = runs.get(agent.id) or []
        if not rows or rows[-1].get("status") != "failed":
            continue
        since = rows[-1]
        for row in reversed(rows):
            if row.get("status") != "failed":
                break
            since = row
        last = rows[-1]
        out.append({"agent": agent.id, "at": str(last.get("ended_at") or ""), "since": str(since.get("ended_at") or ""),
                    "reason": str(last.get("note") or "")})
    return out


GOOD = ("done", WROTE_NOTHING, "budget spent")  # the ends of a run that compile does not count as failing


def _reason(rows: list[dict[str, Any]], article: str, target: str) -> str:
    """Why an agent's run on `article` failed last, from its rows of the `agent-runs` log: a run is kept with the
    article it ran on as its target, and a row with its file's own target stands in where none names the article."""
    for wanted in (article, target):
        for row in reversed(rows):
            if row.get("target") == wanted and row.get("status") not in GOOD:
                return str(row.get("note") or row.get("status") or "")
    return ""


def runs_on(workspace: Cerebro, agents: list[Agent]) -> dict[tuple[str, str], list[str]]:
    """The articles each of `agents` runs on, by its id and target: its target, each article of it when it is a
    collection, and a subagent's composers' articles too."""
    collections = set(workspace.store.collections())

    def articles_of(target: str) -> list[str]:
        return [target, *(a.identity.id for a in workspace.store.query(target))] if target in collections else [target]

    composers: dict[str, list[str]] = {}
    for agent in workspace.agents:
        for sub in agent.subagent_ids:
            composers.setdefault(sub, []).append(agent.target)
    return {(agent.id, agent.target): list(dict.fromkeys(a for target in [agent.target, *composers.get(agent.id, [])]
                                                         for a in articles_of(target))) for agent in agents}


def held_runs(waiting: dict[str, tuple[str, str, str]], states: dict[str, Any], runs: dict[str, list[dict[str, Any]]],
              now: datetime) -> list[dict[str, Any]]:
    """Each agent's run on an article that waits after failing on the same evidence, as compile backs it off, until
    when, and why its last run there failed, of `waiting`, each wait's state key with its agent, article and the
    agent's target, as `states` holds them. One whose wait has ended runs when next due, and is not held."""
    out = []
    for key, (agent, article, target) in waiting.items():
        kept = states.get(key)
        if not isinstance(kept, dict) or not kept.get("at"):
            continue
        times = int(kept.get("times", 1))
        until = _when(str(kept["at"])) + timedelta(seconds=min(FAILED_WAIT * 2 ** (times - 1), FAILED_WAIT_MOST))
        if now >= until:
            continue
        out.append({"agent": agent, "article": article, "times": times, "at": str(kept["at"]),
                    "until": stamp(until), "reason": _reason(runs.get(agent) or [], article, target)})
    return out


def failed_records(workspace: Cerebro, states: dict[str, Any]) -> list[dict[str, Any]]:
    """The records each pass tries again because they failed on their last try, as `states` holds them: each
    source's, by its name, the kept records of an app's kinds, by their kind, and the told records, as `told`."""
    kept = states.get(STOPPED) or {}
    waits, failed = kept.get("waiting") or {}, kept.get("failed") or {}

    def tried(key: str) -> list[str]:  # a record that waits for a daily cap, with no failure of its own before it
        hidden = set(waits.get(key) or []) - set(failed.get(key) or [])
        return [str(id) for id in states.get(key) or [] if id not in hidden]

    out = []
    for name in sorted(workspace.connectors):
        out += [{"source": name, "id": id} for id in tried(f"failed:{name}")]
    for id in tried(KEPT_FAILED):
        record = workspace.store.record(id)
        out.append({"source": record.source if record is not None else "kept", "id": id})
    extracting = told_extracting(states.get(CLAIMED), workspace.clock())  # a tell's own, after its reply, or a pass's
    failed_told = set(states.get(TRIED) or [])  # a tell's own try that did not end is no failure: a pass's is
    out += [{"source": "told", "id": id} for id in tried(RETRY) if id in failed_told and id not in extracting]
    return out


ALWAYS = ("evaluation", "rerank")  # layers whose cap takes a default when its key is left out, so it is always set


def _layers(job: str, rerank: bool) -> list[str]:
    """The layers a job's calls are held to: a decision call counts toward the layer that asked it."""
    if job == "decision":
        return ["compilation", "extraction", *(["rerank"] if rerank else []), "evaluation"]
    return [job]


def _refused_under(caps: Any, job: str, rerank: bool) -> list[tuple[str, str]]:
    """Every layer of `job`, and its setting, under which a call on a model with no price is refused: the ledger
    refuses it under each layer's cap that is set, so each must go to lift it."""
    return [(layer, f"{layer}_daily_usd") for layer in _layers(job, rerank) if caps.of(layer) is not None]


def unpriced(workspace: Cerebro, rerank: bool) -> list[dict[str, Any]]:
    """Each model job, then each agent's own model, the catalog has no price for while a cap that would refuse its
    calls stands: the layer and the setting the line names, a cap that is always set first, and every setting that
    refuses it. Rerank counts only while it is on."""
    caps = workspace.ledger.caps
    found: list[tuple[str, ModelSpec, str]] = [(f"models.{job}", spec, job) for job, spec in workspace.models.items()]
    found += [(f"agents/{agent.id}.md", workspace.model_of(agent), "compilation") for agent in workspace.agents if agent.model]
    out = []
    for who, spec, job in found:
        if price_of(spec.provider, spec.model) is not None or not (under := _refused_under(caps, job, rerank)):
            continue
        layer, cap = next(((layer, key) for layer in ALWAYS for at, key in under if at == layer), under[0])
        out.append({"who": who, "provider": spec.provider, "model": spec.model, "layer": layer, "cap": cap,
                    "caps": list(dict.fromkeys(key for _, key in under))})
    return out


def price_line(model: dict[str, Any], caps: Any) -> str:
    """What `status` says of a model with no price: what refuses its calls, and what truly lifts that, so that once
    a person does it the ledger refuses none of its calls. The evaluation and rerank caps take a default, so they are
    always set: a model one of them refuses runs only once it is priced. Otherwise its one layer's cap refuses it, and
    removing that lifts it."""
    said = f"{model['who']} runs on {model['provider']} {model['model']}, which the model catalog has no price for, "
    layer, key = model["layer"], model["cap"]
    if layer in ALWAYS:
        return said + (f"so no {layer} call runs on it under budget.{key}, ${caps.of(layer):,.2f} a day, a cap that "
                       "is always set: pick a priced model")
    return said + f"so no {layer} call runs on it while budget.{key} is set: pick a priced model, or remove the cap"


def agent_keys(workspace: Cerebro, named: list[str]) -> list[dict[str, Any]]:
    """Each agent whose own model's key neither the secrets store nor the environment holds, and that no key line
    names already, by `named`, the variables `status` names. Names only."""
    out = []
    for agent in workspace.agents:
        if not agent.model:
            continue
        spec = workspace.model_of(agent)
        if spec.variable not in named and not workspace.model_key(spec)().strip():
            out.append({"agent": agent.id, "provider": spec.provider, "model": spec.model, "variable": spec.variable})
    return out


def requests(workspace: Cerebro) -> dict[str, int]:
    rows = workspace.store.rows(REQUESTS)
    hits = sum(1 for row in rows if row.data.get("result") == "hit")
    return {"total": len(rows), "hits": hits, "misses": len(rows) - hits}


def archived(workspace: Cerebro) -> int:
    return sum(1 for c in workspace.store.collections() for a in workspace.store.query(c) if a.identity.status == "archived")


def gather(workspace: Cerebro, status: dict[str, Any], spend: Spend) -> dict[str, Any]:
    """What `status` adds to `status`, the app object's own status, with `check`, what its last line names. `spend` is
    the day's spend `status` read."""
    now = workspace.clock()
    zone = zone_of(workspace.settings)
    runs = runs_by_agent(workspace)
    # compile clears an agent's wait on an article when a run there does not fail, so only one that failed waits
    on = runs_on(workspace, [a for a in workspace.agents if any(r.get("status") == "failed" for r in runs.get(a.id) or [])])
    waiting = {f"failing:{agent}:{article}": (agent, article, target)  # where compile keeps a wait after a failure
               for (agent, target), articles in on.items() for article in articles}
    states = workspace.store.states([STOPPED, *waiting, *(f"failed:{n}" for n in workspace.connectors), KEPT_FAILED,
                                     RETRY, CLAIMED, TRIED])
    data: dict[str, Any] = {
        "id": str(workspace.settings.get("id") or ""),
        "timezone": str(workspace.settings.get("timezone") or "UTC"),
        "caps_reached": caps_reached(workspace, now, spend, states[STOPPED]),
        "failing": failing(workspace, runs),
        "held_runs": held_runs(waiting, states, runs, now),
        "failed_records": failed_records(workspace, states),
        "agent_keys": agent_keys(workspace, list(status.get("missing_keys") or [])),
        "unpriced": unpriced(workspace, bool((status.get("rerank") or {}).get("on"))),
        "requests": requests(workspace),
        "archived": archived(workspace),
        "grounding": grounding(workspace, runs),
    }
    # in this order, which matters: the last line of `status` names the first check and counts the rest
    check = [cap_check(reached, zone) for reached in data["caps_reached"]]
    if n := len(status.get("missing_keys") or []):
        check.append(f"{_count(n, 'model key')} not set: see the key lines")
    if n := len(data["agent_keys"]):
        check.append(f"{_count(n, 'agent')} {'lacks' if n == 1 else 'lack'} a key for {'its' if n == 1 else 'their'} "
                     "own model: see the key lines")
    if n := len(data["unpriced"]):
        check.append(f"{_count(n, 'model')} {'has' if n == 1 else 'have'} no price while a cap is set: see the price "
                     "lines")
    if n := len(data["failing"]):
        check.append(f"{_count(n, 'agent')} failed {'its' if n == 1 else 'their'} last run: see the failing line")
    if n := len(data["held_runs"]):
        check.append(f"{_count(n, 'agent run')} held after failing: see the held line")
    if n := len(data["failed_records"]):
        check.append(f"{_count(n, 'record')} failed on {'its' if n == 1 else 'their'} last try: see the failed line")
    if n := len(status.get("plans") or []):
        check.append(f"{_count(n, 'program')} the models run on {'is' if n == 1 else 'are'} not ready: see the plan "
                     "lines")
    if n := len(status.get("missing_logins") or []):
        check.append(f"{_count(n, 'source')} {'needs' if n == 1 else 'need'} a login: see the login lines")
    if n := len(status.get("refused") or []):
        check.append(f"{_count(n, 'file')} did not load: see the refused lines")
    data["check"] = check
    return data
