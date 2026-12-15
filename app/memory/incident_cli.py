"""``main.py incident ...`` — incidents from the terminal (memory steps M2-M4).

Lifecycle commands act as ``actor = user``: incidents are opened, started,
closed, and reopened by a person (D1). ``check`` (M3) is initiated by the user
and executed by the Tool Layer (``rule``): one read tool, its sanitized result
and the evidence it yields. ``hypothesis`` and ``link`` (M4): the user adds
hypotheses and links evidence to them; the hypothesis rules (``rule``) then set
``testing`` / ``supported`` / ``refuted``; only the user concludes a hypothesis
as ``inconclusive``, refutes a link, or retests a hypothesis. Only transitions
allowed by the specification are possible; each one is written to
``memory_events`` by the repository.

``chat`` (M5a) is the only command that asks the LLM: one turn of the incident
chat, whose proposals the user then accepts or rejects (``proposals``,
``accept``, ``reject``). The LLM never changes anything by itself.
"""

import argparse
from collections.abc import Callable
import json
import sys
from typing import Any

from app.core.database import ensure_schema, get_schema_version
from app.memory.claims import format_claim, parse_claim
from app.memory import monitoring_import
from app.memory.diagnostics import parse_parameter_pairs, read_tool_names, run_read_check
from app.memory.errors import InconsistentLink, InvalidTransition
from app.memory.host_context import collect_host_context
from app.memory.models import INCIDENT_STATUSES, Incident, parse_utc
from app.memory.repository import MemoryRepository

ACTOR = "user"
HOST_CONTEXT_KEYS = (
    "hostname", "os", "kernel", "architecture", "python", "juli_version", "schema_version",
    "collected_at",
)


def add_incident_parser(
    subparsers: argparse._SubParsersAction,
    repository_factory: Callable[[], MemoryRepository] = MemoryRepository,
) -> None:
    """Register ``incident`` and its subcommands on the main parser."""
    incident = subparsers.add_parser("incident", help="open, inspect and close incidents")
    commands = incident.add_subparsers(dest="incident_command", required=True,
                                       metavar="{open,start,list,show,close,mistake,reopen,check,observe,hypothesis,link,"
                                               "chat,proposals,accept,reject}")

    def command(name: str, help_text: str, handler) -> argparse.ArgumentParser:
        parser = commands.add_parser(name, help=help_text)
        parser.set_defaults(handler=lambda args: _run(handler, args, repository_factory))
        return parser

    opened = command("open", "open a new incident (status: open)", _open)
    opened.add_argument("title", help="short title")
    opened.add_argument("--symptom", required=True, help="the symptom in your own words")

    started = command("start", "start investigating an open incident", _start)
    started.add_argument("id", help="incident id or a unique prefix (8+ characters)")

    listed = command("list", "list incidents", _list)
    listed.add_argument("--status", choices=INCIDENT_STATUSES, help="show only this status")
    listed.add_argument("--all", action="store_true",
                        help="also the incidents closed as opened by mistake")

    shown = command("show", "show an incident with its records and event history", _show)
    shown.add_argument("id", help="incident id or a unique prefix (8+ characters)")

    closed = command("close", "close an incident under investigation", _close)
    closed.add_argument("id", help="incident id or a unique prefix (8+ characters)")
    outcome = closed.add_mutually_exclusive_group(required=True)
    outcome.add_argument("--resolved", dest="outcome", action="store_const", const="resolved",
                         help="the problem was resolved")
    outcome.add_argument("--unresolved", dest="outcome", action="store_const",
                         const="unresolved", help="the investigation ended without a resolution")
    closed.add_argument("--summary", required=True, help="what was found or done")

    mistaken = command("mistake", "close an open or investigating incident as opened by mistake; "
                       "it leaves the lists and statistics, nothing is deleted", _mistake)
    mistaken.add_argument("id", help="incident id or a unique prefix (8+ characters)")
    mistaken.add_argument("--reason", required=True, help="why it was a mistake")

    reopened = command("reopen", "reopen a closed incident (back to investigating)", _reopen)
    reopened.add_argument("id", help="incident id or a unique prefix (8+ characters)")
    reopened.add_argument("--reason", required=True, help="why the incident is reopened")

    checked = command("check", "run one read tool for an incident under investigation and "
                      "record the action, tool result and evidence", _check)
    checked.add_argument("id", help="incident id or a unique prefix (8+ characters)")
    checked.add_argument("tool_name", choices=read_tool_names(), metavar="tool_name",
                         help="read tool from the Tool Registry: " + ", ".join(read_tool_names()))
    checked.add_argument("--param", action="append", metavar="KEY=VALUE",
                         help="tool parameter, repeatable (for example --param pid=1234)")
    checked.add_argument("--hypothesis", metavar="HYPOTHESIS_ID",
                         help="hypothesis of this incident that the check tests "
                         "(id or a unique prefix)")
    checked.add_argument("--no-payload", action="store_true",
                         help="do not print the stored payload")

    hypothesis = commands.add_parser("hypothesis", help="add, list, conclude and retest "
                                     "hypotheses of an incident")
    hypothesis_commands = hypothesis.add_subparsers(dest="hypothesis_command", required=True,
                                                    metavar="{add,list,conclude,retest}")

    def hypothesis_command(name: str, help_text: str, handler) -> argparse.ArgumentParser:
        parser = hypothesis_commands.add_parser(name, help=help_text)
        parser.set_defaults(handler=lambda args: _run(handler, args, repository_factory))
        return parser

    added = hypothesis_command("add", "add a hypothesis (origin user, status proposed)",
                               _hypothesis_add)
    added.add_argument("id", help="incident id or a unique prefix (8+ characters)")
    added.add_argument("statement", help="the hypothesis, in English")
    added.add_argument("--reason", help="why you suggest it (optional)")
    added.add_argument("--claim", metavar="TYPE:RESOURCE:VALUE",
                       help="what it states, for the consistency guard: "
                            "top_process:cpu|memory:NAME or resource_above:cpu|memory|disk:N")

    hypotheses = hypothesis_command("list", "list the hypotheses of an incident",
                                    _hypothesis_list)
    hypotheses.add_argument("id", help="incident id or a unique prefix (8+ characters)")

    concluded = hypothesis_command("conclude", "end testing without a verdict "
                                   "(testing -> inconclusive)", _hypothesis_conclude)
    concluded.add_argument("hypothesis", help="hypothesis id or a unique prefix (8+ characters)")
    concluded.add_argument("verdict", choices=("inconclusive",),
                           help="only inconclusive: supported / refuted are set by the rules")
    concluded.add_argument("--reason", required=True, help="why the hypothesis is inconclusive")

    retested = hypothesis_command("retest", "return a supported / refuted / inconclusive "
                                  "hypothesis to testing; the rules then apply",
                                  _hypothesis_retest)
    retested.add_argument("hypothesis", help="hypothesis id or a unique prefix (8+ characters)")
    retested.add_argument("--reason", required=True, help="why it is tested again")

    link = command("link", "link evidence to a hypothesis, or refute such a link: "
                   "link <evidence> supports|contradicts <hypothesis> | "
                   "link refute <relation> --reason TEXT", _link)
    link.add_argument("items", nargs="+", metavar="ARG",
                      help="<evidence> supports|contradicts <hypothesis>, or refute <relation>")
    link.add_argument("--reason", help="why you link or refute (required)")
    link.add_argument("--override", action="store_true",
                      help="make a link the consistency guard refuses because it contradicts "
                           "the stored evidence; recorded as OVERRIDE with your reason")
    link.set_defaults(link_parser=link)

    chatted = command("chat", "ask JULI about an incident under investigation; JULI answers "
                      "and may propose hypotheses, checks and links (nothing is applied)", _chat)
    chatted.add_argument("id", help="incident id or a unique prefix (8+ characters)")
    chatted.add_argument("message", help="your message")

    listed_proposals = command("proposals", "list JULI's proposals for an incident", _proposals)
    listed_proposals.add_argument("id", nargs="?", help="incident id or a unique prefix (8+ "
                                  "characters); may be left out with --stats: all incidents")
    listed_proposals.add_argument("--all", action="store_true",
                                  help="all proposals, not only pending ones")
    listed_proposals.add_argument("--stats", action="store_true",
                                  help="counts: turns, parse results, "
                                       "proposals, shares, median latency")

    accepted = command("accept", "accept a pending proposal: the record is made now (a "
                       "proposed check runs its read tool now)", _accept)
    accepted.add_argument("proposal", help="proposal id or a unique prefix (8+ characters)")
    accepted.add_argument("--reason", help="why you agree (required for a link the evidence "
                                           "cannot confirm)")

    rejected = command("reject", "reject a pending proposal", _reject)
    rejected.add_argument("proposal", help="proposal id or a unique prefix (8+ characters)")
    rejected.add_argument("--reason", required=True, help="why you reject it")

    observe = command("observe", "add monitoring data to an incident under investigation as "
                      "observations (source snapshot)", _observe)
    observe.add_argument("id", help="incident id or a unique prefix (8+ characters)")
    source = observe.add_mutually_exclusive_group(required=True)
    source.add_argument("--snapshot", metavar="latest|SNAPSHOT_ID",
                        help="CPU, memory and disk usage of one stored snapshot")
    source.add_argument("--anomalies", action="store_true",
                        help="persistent series and the latest threshold anomaly per metric "
                        "from the recent monitoring window")
    observe.add_argument("--dry-run", action="store_true",
                         help="print what would be added without writing")


def _run(handler, args: argparse.Namespace, repository_factory) -> int:
    ensure_schema()
    return handler(args, repository_factory())


# --- commands --------------------------------------------------------------------------


def _open(args: argparse.Namespace, repository: MemoryRepository) -> int:
    incident = repository.open_incident(
        title=args.title,
        symptom_text=args.symptom,
        actor=ACTOR,
        opened_by="user",
        host_context=collect_host_context(schema_version=get_schema_version()),
    )
    print(f"Opened incident {incident.id}")
    print(f"Status: {incident.status}")
    print(f"Next: main.py incident start {_short(incident.id)}")
    return 0


def _start(args: argparse.Namespace, repository: MemoryRepository) -> int:
    return _change(repository, args.id, "investigating")


def _close(args: argparse.Namespace, repository: MemoryRepository) -> int:
    incident_id = repository.resolve_incident_id(args.id)
    incident = repository.get("incident", incident_id)
    if incident.status == "open":
        raise InvalidTransition(
            f"incident {incident_id} is still open; start the investigation first: "
            f"main.py incident start {_short(incident_id)}"
        )
    return _change(repository, incident_id, args.outcome, resolution_summary=_required(
        args.summary, "--summary"))


def _mistake(args: argparse.Namespace, repository: MemoryRepository) -> int:
    incident_id = repository.resolve_incident_id(args.id)
    before = repository.get("incident", incident_id)
    after = repository.close_as_mistake(incident_id, actor=ACTOR,
                                        reason=_required(args.reason, "--reason"))
    print(f"Incident {after.id}: {before.status} -> {after.status} (opened by mistake)")
    print("Hidden from the lists and statistics; nothing was deleted. "
          "See it with: main.py incident list --all")
    return 0


def _reopen(args: argparse.Namespace, repository: MemoryRepository) -> int:
    return _change(repository, args.id, "investigating", reason=_required(args.reason, "--reason"),
                   reopen=True)


def _change(
    repository: MemoryRepository, reference: str, new_status: str, reopen: bool = False,
    **changes: Any,
) -> int:
    incident_id = repository.resolve_incident_id(reference)
    before = repository.get("incident", incident_id)
    if reopen and before.status not in ("resolved", "unresolved"):
        raise InvalidTransition(f"incident {incident_id} is {before.status}, not closed; "
                                "only resolved or unresolved incidents can be reopened")
    if not reopen and new_status == "investigating" and before.status != "open":
        raise InvalidTransition(f"incident {incident_id} is {before.status}; only an open "
                                "incident can be started (closed ones are reopened)")
    after = repository.change_incident_status(incident_id, new_status, actor=ACTOR, **changes)
    print(f"Incident {after.id}: {before.status} -> {after.status}")
    return 0


def _check(args: argparse.Namespace, repository: MemoryRepository) -> int:
    parameters = parse_parameter_pairs(args.param)
    incident_id = repository.resolve_incident_id(args.id)
    hypothesis_id = (repository.resolve_id("hypothesis", args.hypothesis)
                     if args.hypothesis is not None else None)
    outcome = run_read_check(repository, incident_id, args.tool_name, parameters,
                             hypothesis_id=hypothesis_id)
    print(format_check(outcome, show_payload=not args.no_payload))
    return 0 if outcome.action.status == "succeeded" else 1


def _hypothesis_add(args: argparse.Namespace, repository: MemoryRepository) -> int:
    incident_id = repository.resolve_incident_id(args.id)
    incident = repository.get("incident", incident_id)
    if incident.status != "investigating":
        raise InvalidTransition(f"incident {incident_id} is {incident.status}; hypotheses are "
                                "added only while it is investigating")
    statement = _required(args.statement, "statement")
    reason = args.reason.strip() if args.reason and args.reason.strip() else None
    claim = parse_claim(args.claim) if args.claim is not None else None
    hypothesis = repository.propose_hypothesis(incident_id, statement, actor=ACTOR, reason=reason,
                                               claim=claim)
    print(f"Added hypothesis {hypothesis.id}")
    print(f"Status: {hypothesis.status}, origin {hypothesis.origin}")
    print(f"Claim: {format_claim(hypothesis.claim)}")
    print(f"Next: main.py incident check {_short(incident_id)} <tool_name> "
          f"--hypothesis {_short(hypothesis.id)}")
    return 0


def _hypothesis_list(args: argparse.Namespace, repository: MemoryRepository) -> int:
    incident_id = repository.resolve_incident_id(args.id)
    hypotheses = repository.list_for_incident("hypothesis", incident_id)
    if not hypotheses:
        print("No hypotheses.")
        return 0
    rows = []
    for item in hypotheses:
        live = [link for link in repository.list_relations("hypothesis", item.id)
                if link.relation in ("supports", "contradicts") and link.status != "refuted"]
        rows.append((item, sum(link.relation == "supports" for link in live),
                     sum(link.relation == "contradicts" for link in live)))
    width = max(len("ID"), *(len(item.id) for item, _, _ in rows))
    print(f"{'ID':<{width}}  {'STATUS':<12}  {'ORIGIN':<6}  {'+S':>2}  {'-C':>2}  STATEMENT")
    for item, supports, contradicts in rows:
        print(f"{item.id:<{width}}  {item.status:<12}  {item.origin:<6}  {supports:>2}  "
              f"{contradicts:>2}  {_line(item.statement)}")
        if item.claim:
            print(f"{'':<{width}}  claim: {format_claim(item.claim)}")
    return 0


def _hypothesis_conclude(args: argparse.Namespace, repository: MemoryRepository) -> int:
    hypothesis_id = repository.resolve_id("hypothesis", args.hypothesis)
    before = repository.get("hypothesis", hypothesis_id)
    after = repository.conclude_hypothesis(hypothesis_id, actor=ACTOR,
                                           reason=_required(args.reason, "--reason"))
    print(f"Hypothesis {after.id}: {before.status} -> {after.status}")
    return 0


def _hypothesis_retest(args: argparse.Namespace, repository: MemoryRepository) -> int:
    hypothesis_id = repository.resolve_id("hypothesis", args.hypothesis)
    outcome = repository.retest_hypothesis(hypothesis_id, actor=ACTOR,
                                           reason=_required(args.reason, "--reason"))
    print(format_rule_outcome(outcome))
    return 0


def _link(args: argparse.Namespace, repository: MemoryRepository) -> int:
    items = args.items
    if args.reason is None:
        args.link_parser.error("the --reason option is required: say why you link or refute "
                               "(it is shown as 'why:' in incident show)")
    reason = _required(args.reason, "--reason")
    if items[0] == "refute":
        if len(items) != 2:
            args.link_parser.error("use: link refute <relation> --reason TEXT")
        relation_id = repository.resolve_id("memory_relation", items[1])
        outcome = repository.refute_evidence_link(relation_id, actor=ACTOR, reason=reason)
        print(f"Link {relation_id}: asserted -> refuted")
        print(format_rule_outcome(outcome))
        return 0
    if len(items) != 3 or items[1] not in ("supports", "contradicts"):
        args.link_parser.error("use: link <evidence> supports|contradicts <hypothesis>")
    evidence_id = repository.resolve_id("evidence", items[0])
    hypothesis_id = repository.resolve_id("hypothesis", items[2])
    try:
        outcome = repository.link_evidence(evidence_id, items[1], hypothesis_id, actor=ACTOR,
                                           reason=reason, override=args.override)
    except InconsistentLink as error:
        print(f"Refused: {error}", file=sys.stderr)
        print("If you are sure, repeat with --override and say why in --reason.",
              file=sys.stderr)
        return 1
    print(f"Linked {outcome.relation.id}: {evidence_id} {items[1]} {hypothesis_id} "
          f"(evidential, asserted by user)")
    overridden = outcome.consistency is not None and outcome.consistency.result == "inconsistent"
    print(f"  why: {_line(reason)}{'  (OVERRIDE)' if overridden else ''}")
    if outcome.consistency is not None:
        print(f"  check: {outcome.consistency.result}: {_line(outcome.consistency.reason)}")
    print(format_rule_outcome(outcome))
    return 0


def _make_chat(repository: MemoryRepository):
    """The incident chat with the configured local model (replaced in tests)."""
    from app.agent.incident_chat import IncidentChat

    return IncidentChat(repository=repository)


def _chat(args: argparse.Namespace, repository: MemoryRepository) -> int:
    incident_id = repository.resolve_incident_id(args.id)
    message = _required(args.message, "message")
    print("JULI is thinking...", file=sys.stderr)
    turn = _make_chat(repository).handle(incident_id, message)
    latency = (turn.answer.usage or {}).get("latency_ms")
    print(f"JULI: {turn.answer.content}")
    if turn.answer.parse_status != "ok":
        print(f"  ({turn.answer.parse_status}; no proposals)")
    aliases = _aliases(repository, incident_id)
    for number, proposal in enumerate(turn.proposals, start=1):
        print(format_proposal(proposal, aliases, label=f"P{number}"))
    if any(p.status == "pending" for p in turn.proposals):
        print("Next: main.py incident accept <proposal> [--reason ...] | "
              "main.py incident reject <proposal> --reason ...")
    if latency is not None:
        print(f"({turn.answer.model}, {latency / 1000:.1f} s)")
    return 0


def _proposals(args: argparse.Namespace, repository: MemoryRepository) -> int:
    if args.id is None:
        if not args.stats:
            raise ValueError("give an incident id, or --stats for all incidents")
        print(format_stats(repository.proposal_stats(), overall=True))
        return 0
    incident_id = repository.resolve_incident_id(args.id)
    if args.stats:
        print(format_stats(repository.proposal_stats(incident_id)))
        return 0
    proposals = repository.list_proposals(incident_id, status=None if args.all else "pending")
    if not proposals:
        print("No proposals." if args.all else "No pending proposals.")
        return 0
    aliases = _aliases(repository, incident_id)
    for proposal in proposals:
        print(format_proposal(proposal, aliases))
    return 0


def _accept(args: argparse.Namespace, repository: MemoryRepository) -> int:
    proposal_id = repository.resolve_id("llm_proposal", args.proposal)
    try:
        outcome = repository.accept_proposal(proposal_id, actor=ACTOR, reason=args.reason)
    except InconsistentLink as error:
        print(f"Refused: {error}", file=sys.stderr)
        print(f"Reject it: main.py incident reject {proposal_id[:13]} --reason ...",
              file=sys.stderr)
        return 1
    proposal = outcome.proposal
    if outcome.record is None:
        print(f"Proposal {proposal.id}: {proposal.status} by {proposal.decided_by} "
              f"({_line(proposal.decision_reason or '')})")
        return 1
    print(f"Proposal {proposal.id}: accepted")
    if proposal.kind == "hypothesis":
        print(f"Added hypothesis {outcome.record.id} (origin llm, proposed)")
        print(f"Claim: {format_claim(outcome.record.claim)}")
    elif proposal.kind == "link":
        print(f"Linked {outcome.record.id}: {outcome.record.src_id} {outcome.record.relation} "
              f"{outcome.record.dst_id} (asserted by user)")
        print(format_rule_outcome(outcome.rules))
    elif outcome.check is not None:
        print(format_check(outcome.check, show_payload=False))
    else:
        print(f"Check {outcome.record.id} was already run for this proposal; not run again")
    return 0


def _reject(args: argparse.Namespace, repository: MemoryRepository) -> int:
    proposal_id = repository.resolve_id("llm_proposal", args.proposal)
    proposal = repository.reject_proposal(proposal_id, actor=ACTOR,
                                          reason=_required(args.reason, "--reason"))
    print(f"Proposal {proposal.id}: rejected ({_line(proposal.decision_reason or '')})")
    return 0


def _aliases(repository: MemoryRepository, incident_id: str) -> dict[str, str]:
    """id -> alias, as the model saw them."""
    from app.memory.proposals import build_alias_map

    mapping = build_alias_map(repository.list_for_incident("observation", incident_id),
                              repository.list_for_incident("hypothesis", incident_id),
                              repository.list_for_incident("diagnostic_action", incident_id),
                              repository.list_for_incident("evidence", incident_id))
    return {record_id: alias for alias, record_id in mapping.ids.items()}


CONSISTENCY_MARK = {"consistent": "[ok] consistent with the evidence",
                    "not_checkable": "[?] not checkable: needs your reason to accept",
                    "inconsistent": "[x] contradicts the evidence: can only be rejected"}


def format_proposal(proposal, aliases: dict[str, str], label: str | None = None) -> str:
    payload = proposal.payload

    def name(record_id):
        return aliases.get(record_id, record_id) if record_id else "?"

    head = f"{label + ' ' if label else ''}{proposal.id}  {proposal.kind:<10}  {proposal.status}"
    if proposal.status != "pending":
        head += f" by {proposal.decided_by}"
    lines = [head]
    if proposal.kind == "hypothesis":
        lines.append(f"    {json.dumps(payload.get('statement', ''), ensure_ascii=False)}")
        if payload.get("statement_uk"):
            lines.append(f"    uk (machine translation): {_line(payload['statement_uk'])}")
        lines.append(f"    claim: {format_claim(payload.get('claim'))}")
    elif proposal.kind == "check":
        tests = payload.get("hypothesis_id")
        lines.append(f"    {payload.get('tool')}{_params(payload.get('parameters') or {})}"
                     f"{'  tests ' + name(tests) if tests else ''}")
    else:
        written = payload.get("aliases") or {}  # what the model wrote, if it is unknown
        evidence = name(payload.get("evidence_id")) if payload.get("evidence_id") else (
            written.get("evidence") or "?")
        hypothesis = name(payload.get("hypothesis_id")) if payload.get("hypothesis_id") else (
            written.get("hypothesis") or "?")
        lines.append(f"    {evidence} {payload.get('relation') or '?'} {hypothesis}")
    if proposal.consistency:
        lines.append(f"    {CONSISTENCY_MARK[proposal.consistency]}: "
                     f"{_line(proposal.consistency_reason or '')}")
    if payload.get("based_on"):
        lines.append("    based on: " + ", ".join(name(item) for item in payload["based_on"]))
    if proposal.rationale:
        lines.append(f"    why: {_line(proposal.rationale)}")
    if proposal.status != "pending" and proposal.decision_reason:
        lines.append(f"    decision: {_line(proposal.decision_reason)}")
    if proposal.result_id:
        lines.append(f"    made: {proposal.result_id}")
    return "\n".join(lines)


def format_stats(stats: dict, overall: bool = False) -> str:
    def counts(values: dict) -> str:
        return ", ".join(f"{key} {value}" for key, value in values.items()) or "none"

    def share(value) -> str:
        return "n/a" if value is None else f"{value * 100:.0f}%"

    latency = stats["median_latency_ms"]
    lines = [
        f"Turns:        {stats['turns']} ({counts(stats['parse_status'])})",
        f"Proposals:    {stats['proposals']} ({counts(stats['by_kind'])})",
        f"Validation:   {counts(stats['validation'])}; valid {share(stats['valid_share'])}",
        f"Status:       {counts(stats['status'])}; accepted of valid "
        f"{share(stats['accepted_share_of_valid'])}",
        f"Consistency:  {counts(stats['consistency'])} (inconsistent links are caught by "
        "the guard)" if stats["consistency"] else "Consistency:  no link proposals",
        f"Median latency: {'n/a' if latency is None else f'{latency / 1000:.1f} s'}",
    ]
    if overall:
        lines.append(f"Opened by mistake: {stats['excluded_mistakes']} incident(s), not counted "
                     "above")
    elif stats["opened_by_mistake"]:
        lines.append("This incident was opened by mistake: it does not count in the overall "
                     "statistics.")
    return "\n".join(lines)


def _observe(args: argparse.Namespace, repository: MemoryRepository) -> int:
    incident_id = repository.resolve_incident_id(args.id)
    if args.anomalies:
        outcome = monitoring_import.from_anomalies(repository, incident_id, dry_run=args.dry_run)
    else:
        outcome = monitoring_import.from_snapshot(repository, incident_id, args.snapshot,
                                                  dry_run=args.dry_run)
    for warning in outcome.warnings:
        print(f"warning: {warning}", file=sys.stderr)
    if args.dry_run:
        print(f"Would add {len(outcome.planned)} observation(s):")
        lines = [f"  {item['freshness']:<7}  {item['statement']}  [snapshot: {item['source_ref']}]"
                 for item in outcome.planned]
    else:
        print(f"Added {len(outcome.created)} observation(s):")
        lines = [f"  {item.id}  {item.freshness:<7}  {_line(item.statement)}"
                 f"  [snapshot: {item.source_ref}]" for item in outcome.created]
    print("\n".join(lines) if lines else "  none")
    if outcome.skipped_duplicates:
        print(f"Skipped {len(outcome.skipped_duplicates)} already recorded.")
    return 0


def _list(args: argparse.Namespace, repository: MemoryRepository) -> int:
    found = repository.list_incidents(args.status)
    incidents = [item for item in found if args.all or not item.opened_by_mistake]
    hidden = len(found) - len(incidents)
    if hidden:
        print(f"{hidden} incident(s) opened by mistake not shown; add --all to see them.",
              file=sys.stderr)
    if not incidents:
        print("No incidents." if args.status is None else f"No incidents with status {args.status}.")
        return 0
    print(format_incident_table(incidents))
    return 0


def _show(args: argparse.Namespace, repository: MemoryRepository) -> int:
    incident_id = repository.resolve_incident_id(args.id)
    incident = repository.get("incident", incident_id)
    hypotheses = repository.list_for_incident("hypothesis", incident_id)
    print(format_incident(
        incident,
        observations=repository.list_for_incident("observation", incident_id),
        hypotheses=hypotheses,
        relations={item.id: repository.list_relations("hypothesis", item.id)
                   for item in hypotheses},
        assessments={item.id: repository.assess_hypothesis(item.id) for item in hypotheses},
        reasons=repository.relation_reasons([
            link.id for item in hypotheses for link in repository.list_relations(
                "hypothesis", item.id)]),
        actions=repository.list_for_incident("diagnostic_action", incident_id),
        evidence=repository.list_for_incident("evidence", incident_id),
        events=repository.list_incident_events(incident_id),
    ))
    return 0


# --- formatting ------------------------------------------------------------------------


def format_incident_table(incidents: list[Incident]) -> str:
    width = max(len("ID"), *(len(item.id) for item in incidents))
    lines = [f"{'ID':<{width}}  {'STATUS':<13}  {'OPENED (UTC)':<19}  TITLE"]
    lines += [
        f"{item.id:<{width}}  {item.status:<13}  {_time(item.created_at):<19}  {_line(item.title)}"
        + ("  [opened by mistake]" if item.opened_by_mistake else "")
        for item in incidents
    ]
    return "\n".join(lines)


def format_check(outcome, show_payload: bool = True) -> str:
    action, result, evidence = outcome.action, outcome.tool_result, outcome.evidence
    lines = [
        f"Action    {action.id}  {action.kind} {action.tool_name}{_params(action.parameters)}"
        f"  {action.status}",
        f"Result    {result.id}  {result.status}",
    ]
    if result.error:
        lines.append(f"Error     {_line(result.error.get('code', 'unknown'))}: "
                     f"{_line(result.error.get('message', ''))}")
    if evidence is not None:
        lines.append(f"Evidence  {evidence.id}  {evidence.quality}  {_line(evidence.summary)}")
    else:
        lines.append("Evidence  none (an error result is not evidence)")
    if action.hypothesis_id:
        status = outcome.hypothesis.status if outcome.hypothesis is not None else "unknown"
        lines.append(f"Tests     {action.hypothesis_id}  status {status}"
                     " (link the evidence to let the rules decide)")
    if show_payload:
        lines.append("Payload (sanitized, as stored):")
        lines.append(json.dumps(result.payload, ensure_ascii=False, indent=2, sort_keys=True))
    return "\n".join(lines)


def format_rule_outcome(outcome) -> str:
    """The status changes made by the hypothesis rules, or why there were none."""
    lines = [f"  {outcome.before.id}: {old} -> {new} by {actor} ({_line(reason)})"
             for old, new, actor, reason in outcome.changes]
    decision = outcome.decision
    if outcome.blocked:
        lines.append(f"  {outcome.after.id}: stays {outcome.after.status}; the rules now give "
                     f"{decision.target} ({_line(decision.reason)}). Only a new link or "
                     f"'main.py incident hypothesis retest' moves a final hypothesis back (C11)")
    elif not outcome.changes:
        lines.append(f"  {outcome.after.id}: status unchanged: {outcome.after.status} "
                     f"({decision.rule}: {_line(decision.reason)})")
    elif not any(actor == "rule" for _, _, actor, _ in outcome.changes):
        lines.append(f"  {outcome.after.id}: the rules keep {outcome.after.status} "
                     f"({decision.rule}: {_line(decision.reason)})")
    return "Rules:\n" + "\n".join(lines)


def format_incident(incident: Incident, observations: list, hypotheses: list,
                    events: list, actions: list | None = None,
                    evidence: list | None = None, relations: dict | None = None,
                    assessments: dict | None = None, reasons: dict | None = None) -> str:
    lines = [
        f"Incident {incident.id}",
        f"Title:      {_line(incident.title)}",
        f"Status:     {incident.status}"
        + (" (opened by mistake)" if incident.opened_by_mistake else ""),
        f"Opened by:  {incident.opened_by}",
        f"Created:    {_time(incident.created_at)} UTC",
        f"Updated:    {_time(incident.updated_at)} UTC",
        f"Closed:     {_time(incident.closed_at) + ' UTC' if incident.closed_at else 'not closed'}",
        f"Root cause: {incident.root_cause_hypothesis_id or 'none'}",
        "",
        "Symptom:",
        f"  {_line(incident.symptom_text)}",
        "",
        "Resolution summary:",
        f"  {_line(incident.resolution_summary) if incident.resolution_summary else 'none'}",
        "",
        "Host context:",
    ]
    context = incident.host_context
    keys = [key for key in HOST_CONTEXT_KEYS if key in context]
    keys += sorted(key for key in context if key not in HOST_CONTEXT_KEYS)
    lines += [f"  {key}: {_value(context[key])}" for key in keys] or ["  none"]

    lines += ["", f"Observations ({len(observations)}):"]
    lines += [
        f"  {item.id}  {item.kind:<11}  {item.freshness:<7}  {_line(item.statement)}"
        f"  [{item.source_type}{': ' + item.source_ref if item.source_ref else ''}]"
        for item in observations
    ] or ["  none"]

    relations = relations or {}
    assessments = assessments or {}
    evidence_by_id = {item.id: item for item in evidence or []}
    lines += ["", f"Hypotheses ({len(hypotheses)}):"]
    for item in hypotheses:
        lines.append(f"  {item.id}  {item.status:<12}  origin {item.origin:<6}  "
                     f"{_line(item.statement)}")
        if item.claim:
            lines.append(f"    claim: {format_claim(item.claim)}")
        if item.status_reason:
            lines.append(f"    reason: {_line(item.status_reason)}")
        decision = assessments.get(item.id)
        if decision is not None and decision.target != item.status:
            lines.append(f"    rules now: {decision.target} ({decision.rule}: "
                         f"{_line(decision.reason)})")
        links = [link for link in relations.get(item.id, [])
                 if link.relation in ("supports", "contradicts") and link.src_type == "evidence"]
        for link in links:
            source = evidence_by_id.get(link.src_id)
            summary = (f"{source.quality:<7}  {_line(source.summary)}" if source is not None
                       else "(evidence of another incident)")
            lines.append(f"    {link.relation:<11}  {link.src_id}  {summary}  "
                         f"[{link.id} {link.status} by {link.created_by}]")
            why = (reasons or {}).get(link.id, {})
            lines.append(f"    {'':<11}  why: "
                         f"{_line(why['why']) if why.get('why') else 'none recorded'}"
                         f"{'   refuted: ' + _line(why['refuted']) if why.get('refuted') else ''}")
        checks = [action for action in actions or [] if action.hypothesis_id == item.id]
        if checks:
            lines.append("    checks: " + ", ".join(
                f"{action.id} {action.tool_name}{_params(action.parameters)} {action.status}"
                for action in checks))
        if not links and not checks:
            lines.append("    no linked evidence or checks")
    if not hypotheses:
        lines.append("  none")

    actions = actions or []
    lines += ["", f"Diagnostic actions ({len(actions)}):"]
    lines += [
        f"  {item.id}  {item.kind:<10}  {item.status:<9}  {item.tool_name}{_params(item.parameters)}"
        f"  by {item.initiator}"
        f"{'  result ' + item.tool_result_id if item.tool_result_id else ''}"
        f"{'  tests ' + item.hypothesis_id if item.hypothesis_id else ''}"
        for item in actions
    ] or ["  none"]

    evidence = evidence or []
    live_links: dict[str, list[str]] = {}
    for hypothesis_links in relations.values():
        for link in hypothesis_links:
            if link.relation in ("supports", "contradicts") and link.status != "refuted":
                live_links.setdefault(link.src_id, []).append(f"{link.relation} {link.dst_id}")
    lines += ["", f"Evidence ({len(evidence)}):"]
    lines += [
        f"  {item.id}  {item.quality:<7}  by {item.assessed_by:<4}  {_line(item.summary)}"
        f"  [{item.source_type}{': ' + item.source_ref if item.source_ref else ''}]"
        f"{'  -> ' + ', '.join(live_links[item.id]) if item.id in live_links else ''}"
        for item in evidence
    ] or ["  none"]

    lines += ["", f"Events ({len(events)}):"]
    lines += [_event_line(event) for event in events] or ["  none"]
    return "\n".join(lines)


def _event_line(event) -> str:
    change = event.new_value or ""
    if event.old_value is not None:
        change = f"{event.old_value} -> {event.new_value}"
    line = f"  {_time(event.at)}  {event.entity_type:<17}  {event.entity_id}  {event.event:<14}"
    line += f"  {change:<28}  by {event.actor}"
    if event.reason:
        line += f"  reason: {_line(event.reason)}"
    return line.rstrip()


def _params(parameters: dict) -> str:
    if not parameters:
        return ""
    return "(" + ", ".join(f"{key}={value}" for key, value in sorted(parameters.items())) + ")"


def _short(incident_id: str) -> str:
    return incident_id[: len("inc_") + 8]


def _time(value: str | None) -> str:
    moment = parse_utc(value)
    return moment.strftime("%Y-%m-%d %H:%M:%S") if moment else "unknown"


def _line(text: str) -> str:
    return " ".join(str(text).split())


def _value(value: object) -> str:
    return "unknown" if value is None else _line(value)


def _required(value: str, option: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{option} must not be empty")
    return value.strip()
