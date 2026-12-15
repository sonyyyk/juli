"""What the home page (v3) shows from memory, without any UI toolkit.

- the open incidents (``open`` / ``investigating``) for the "Інциденти N" list and counter;
- the cards of the memory graph: hypotheses (testing first) and knowledge, up to six,
  identical statements of several cases merged into one card ("×2 · 2 інциденти");
- a case's chronology: observations, hypotheses, checks -> results -> evidence;
- a case's chat with JULI and the cards of its proposals (M5b), and which actions the
  case offers (start, close, reopen).

Everything comes from records the page has read. Nothing here writes: the page calls
``MemoryRepository`` when the user presses a button. The words come from ``app.i18n``: every
function that needs them takes ``tr``.
"""

from dataclasses import dataclass, field
from datetime import datetime

from app.i18n import UK, Translator
from app.memory.map.reader import HypothesisDecision, IncidentRecords, IncidentSummary
from app.memory.models import Knowledge, parse_utc

OPEN_STATUSES = ("open", "investigating")
CLOSED_STATUSES = ("resolved", "unresolved")
MAX_CLOSED = 20   # the newest closed incidents in the list on Home
MAX_CARDS = 6
# Card order: the hypothesis being tested first, then what memory knows best.
PRIORITY = {"testing": 0, "supported": 1, "knowledge": 2, "refuted": 3, "proposed": 4,
            "inconclusive": 5}
STYLE = {"supported": "supported", "testing": "testing", "refuted": "refuted",
         "proposed": "neutral", "inconclusive": "neutral", "knowledge": "knowledge"}
MARK = {"supported": "✓", "testing": "?", "refuted": "✗", "inconclusive": "?"}
EMPTY_HINTS = ("graph.hint_open", "graph.hint_stored", "graph.hint_knowledge")   # i18n keys

# --- M5b: the case chat and its proposal cards ---------------------------------------------------
# The consistency guard's verdict as a status badge of the palette (app.palette.HYPOTHESIS_STYLE):
# ? and ✗ differ in the fill too, not only in the mark.
CONSISTENCY_BADGE = {
    "consistent": ("supported", "✓"),
    "not_checkable": ("testing", "?"),
    "inconsistent": ("refuted", "✗"),
}

@dataclass(frozen=True)
class Case:
    id: str
    title: str
    status: str
    status_text: str
    testing: bool  # a hypothesis is being tested: the gold frame in the list

    @property
    def actions(self) -> "RowActions":
        return row_actions(self.status)


@dataclass(frozen=True)
class RowActions:
    """The buttons of one row of the incident list; the same rules as on the incident."""

    start: bool
    close: bool
    reopen: bool
    mistake: bool


def row_actions(status: str) -> RowActions:
    return RowActions(start=status == "open", close=status == "investigating",
                      reopen=status in CLOSED_STATUSES, mistake=status in OPEN_STATUSES)


@dataclass
class Card:
    key: str
    kind: str                 # "hypothesis" or "knowledge"
    status: str               # a hypothesis status, or "knowledge"
    style: str                # supported / testing / refuted / neutral / knowledge
    statement: str
    caption: str              # who and when, in plain words
    mark: str = ""
    count: int = 1
    cases: int = 0
    count_text: str = ""             # "×2 · 2 інциденти" for a repeated statement
    incident_id: str | None = None   # the newest case of the card (click opens it)
    incident_ids: tuple[str, ...] = ()
    selected: bool = False
    dimmed: bool = False
    updated: str = ""


@dataclass
class ProposalCard:
    """One proposal of JULI as the page shows it, with what the user may do now."""

    id: str
    kind: str
    kind_text: str                 # Гіпотеза / Перевірка / Зв'язок
    text: str                      # Ukrainian when there is a translation
    original: str = ""             # the English original under it, small
    details: list[str] = field(default_factory=list)
    why: str = ""
    badge: tuple[str, str, str] | None = None   # (palette status, mark, words) for links
    badge_reason: str = ""         # what the guard found (English, deterministic)
    status: str = "pending"
    status_text: str = ""
    decision: str = ""             # for a decided proposal
    can_accept: bool = False
    needs_reason: bool = False     # accept only with the user's reason (not checkable)
    can_reject: bool = False


@dataclass
class ChatItem:
    role: str                      # user / assistant
    text: str
    note: str = ""                 # e.g. the answer could not be checked
    cards: list[ProposalCard] = field(default_factory=list)


@dataclass
class CaseActions:
    """What a case offers in its current status (T5)."""

    start: bool = False
    close: bool = False
    mistake: bool = False
    reopen: bool = False
    chat: bool = False
    chat_note: str = ""
    root_causes: list[tuple[str, str]] = field(default_factory=list)  # supported: (id, text)
    default_root_cause: str | None = None
    pending: int = 0               # proposals that expire when the case closes


@dataclass
class Entry:
    kind: str     # observation / hypothesis / check / result / evidence
    at: str
    label: str    # the small word in front ("доказ")
    text: str
    links: list[str] = field(default_factory=list)  # "підтримує «…»" / "спростовує «…»"


# --- words ------------------------------------------------------------------------------------

def human_date(value: str | None, tr: Translator = UK) -> str:
    """``2026-12-08T12:56:30+00:00`` -> ``8 грудня`` (local time)."""
    if not value:
        return ""
    try:
        moment = parse_utc(value).astimezone()
    except (TypeError, ValueError):
        return ""
    return tr("common.date", day=moment.day, month=tr.word("month", str(moment.month)))


def decision_caption(status: str, actor: str, at: str, tr: Translator = UK) -> str:
    """Who and when decided, in plain words: «підтвердило правило · 8 грудня»."""
    day = human_date(at, tr)
    if status == "testing":
        return tr("decision.testing", day=day).strip()
    key = f"{status}.{actor}"
    who = tr.word("decision", key)
    if who == key:
        who = tr.word("hypothesis_status", status)
    return f"{who} · {day}" if day else who


def short(text: str, limit: int = 90) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


# --- cases ------------------------------------------------------------------------------------

def open_cases(summaries: list[IncidentSummary], decisions: list[HypothesisDecision],
               tr: Translator = UK) -> list[Case]:
    """Open cases, newest first; ``testing`` when one of their hypotheses is tested. Those
    opened by mistake are never listed."""
    return _cases(summaries, decisions, OPEN_STATUSES, tr)


def closed_cases(summaries: list[IncidentSummary], tr: Translator = UK) -> list[Case]:
    """Closed cases, newest first (for "reopen" in the list), without the mistaken ones."""
    return _cases(summaries, [], CLOSED_STATUSES, tr)


def _cases(summaries, decisions, statuses, tr: Translator) -> list[Case]:
    tested = {item.hypothesis.incident_id for item in decisions
              if item.hypothesis.status == "testing"}
    cases = [Case(item.id, item.title, item.status, tr.word("incident_status", item.status),
                  item.id in tested)
             for item in summaries if item.status in statuses and not item.opened_by_mistake]
    order = {item.id: item.created_at for item in summaries}
    return sorted(cases, key=lambda case: order[case.id], reverse=True)


# --- graph cards ------------------------------------------------------------------------------

def graph_cards(decisions: list[HypothesisDecision], knowledge: list[Knowledge] = (),
                open_case: str | None = None, limit: int = MAX_CARDS,
                tr: Translator = UK) -> list[Card]:
    """Up to ``limit`` cards, testing first; one card per statement ("×N" when repeated).
    With a case open, its card is selected and the others are dimmed."""
    groups: dict[str, list[HypothesisDecision]] = {}
    for item in decisions:
        groups.setdefault(" ".join(item.hypothesis.statement.casefold().split()), []).append(item)
    cards = []
    for items in groups.values():
        items.sort(key=lambda item: (parse_utc(item.hypothesis.updated_at),
                                     parse_utc(item.decided_at)))
        newest = items[-1]
        status = newest.hypothesis.status
        incidents = []
        for item in reversed(items):
            if item.hypothesis.incident_id not in incidents:
                incidents.append(item.hypothesis.incident_id)
        cards.append(Card(
            key=newest.hypothesis.id, kind="hypothesis", status=status, style=STYLE[status],
            statement=newest.hypothesis.statement,
            caption=decision_caption(status, newest.decided_by, newest.decided_at, tr),
            mark=MARK.get(status, ""), count=len(items), cases=len(incidents),
            count_text=(tr.plural("graph.repeated", len(incidents), times=len(items))
                        if len(items) > 1 else ""),
            incident_id=incidents[0], incident_ids=tuple(incidents),
            updated=newest.hypothesis.updated_at))
    for item in knowledge:
        if item.status in ("failed", "deprecated"):
            continue
        times = item.times_confirmed
        caption = (tr.plural("graph.knowledge_confirmed", times) if times
                   else tr("graph.knowledge_new"))
        cards.append(Card(key=item.id, kind="knowledge", status="knowledge", style="knowledge",
                          statement=item.statement, caption=caption, updated=item.updated_at))
    cards.sort(key=lambda card: parse_utc(card.updated), reverse=True)
    cards.sort(key=lambda card: PRIORITY.get(card.status, 9))
    cards = cards[:limit]
    if open_case:
        for card in cards:
            card.selected = open_case in card.incident_ids
            card.dimmed = not card.selected
    return cards


# --- a case's chronology ----------------------------------------------------------------------

def case_timeline(records: IncidentRecords, tr: Translator = UK) -> list[Entry]:
    """Observations, hypotheses, checks, results and evidence in time order."""
    statements = {item.id: item.statement for item in records.hypotheses}
    results = {item.id: item for item in records.tool_results}
    entries = []
    for item in records.observations:
        entries.append(Entry("observation", item.observed_at, tr("case.observation"),
                             short(item.statement, 140)))
    for item in records.hypotheses:
        entries.append(Entry("hypothesis", item.created_at, tr("case.hypothesis"),
                             f"{short(item.statement, 140)} — "
                             f"{tr.word('hypothesis_status', item.status)}"))
    for item in records.actions:
        at = item.started_at or item.finished_at or ""
        text = item.tool_name
        if item.hypothesis_id in statements:
            text = tr("case.check_for", tool=item.tool_name,
                      hypothesis=short(statements[item.hypothesis_id], 60))
        entries.append(Entry("check", at, tr("case.check"), text))
        result = results.get(item.tool_result_id)
        if result is not None:
            entries.append(Entry("result", result.created_at, tr("case.result"),
                                 f"{result.tool_name}: "
                                 f"{tr.word('result_status', result.status)}"))
    for item in records.evidence:
        tool = results[item.source_ref].tool_name if item.source_ref in results else \
            tr.word("source", item.source_type)
        links = [tr("case.link", relation=tr.word("relation", rel.relation),
                    hypothesis=short(statements.get(rel.dst_id, ""), 60))
                 for rel in records.relations
                 if rel.src_type == "evidence" and rel.src_id == item.id
                 and rel.relation in ("supports", "contradicts") and rel.status != "refuted"]
        entries.append(Entry("evidence", item.created_at, tr("case.evidence"),
                             f"{tool}: {short(item.summary, 110)}", links))
    order = {"observation": 0, "hypothesis": 1, "check": 2, "result": 3, "evidence": 4}
    entries.sort(key=lambda entry: (_moment(entry.at), order[entry.kind]))
    return entries


def evidence_line(entry: Entry) -> str:
    """«доказ · list_top_processes: … — підтримує гіпотезу «…»»."""
    tail = "; ".join(entry.links)
    return f"{entry.label} · {entry.text}" + (f" — {tail}" if tail else "")


def _moment(value: str) -> datetime:
    try:
        return parse_utc(value)
    except (TypeError, ValueError):
        return datetime.min.replace(tzinfo=parse_utc("2000-01-01T00:00:00+00:00").tzinfo)


# --- M5b: the case chat --------------------------------------------------------------------------

def case_actions(status: str, hypotheses: list, pending: int = 0,
                 tr: Translator = UK) -> CaseActions:
    """The buttons of a case. Closing as resolved may name a supported hypothesis of this
    case as the cause (C14); when there is exactly one, it is the default."""
    supported = [(item.id, short(item.statement, 80)) for item in hypotheses
                 if item.status == "supported"]
    row = row_actions(status)
    note = {"open": "case.chat_open", "resolved": "case.chat_closed",
            "unresolved": "case.chat_closed"}.get(status)
    return CaseActions(
        start=row.start, close=row.close, reopen=row.reopen, mistake=row.mistake,
        chat=status == "investigating", chat_note=tr(note) if note else "",
        root_causes=supported,
        default_root_cause=supported[0][0] if len(supported) == 1 else None, pending=pending)


def chat_items(messages: list, proposals: list, hypotheses: list, evidence: list,
               observations: list = (), tr: Translator = UK) -> list[ChatItem]:
    """The chat of a case, oldest first; each answer of JULI with the cards of its proposals."""
    by_message: dict[str, list] = {}
    for proposal in proposals:
        by_message.setdefault(proposal.message_id, []).append(proposal)
    statements = {item.id: item.statement for item in hypotheses}
    summaries = {item.id: item.summary for item in evidence}
    # what a proposal may be based on: observations, evidence, hypotheses, by id
    sources = {**{item.id: item.statement for item in observations}, **summaries, **statements}
    items = []
    for message in messages:
        note = (tr("case.parse_note")
                if message.parse_status in ("invalid_json", "schema_error") else "")
        cards = [proposal_card(item, statements, summaries, sources, tr)
                 for item in by_message.get(message.id, [])]
        items.append(ChatItem(message.role, message.content, note, cards))
    return items


def proposal_card(proposal, statements: dict[str, str], summaries: dict[str, str],
                  sources: dict[str, str] | None = None, tr: Translator = UK) -> ProposalCard:
    payload = proposal.payload
    card = ProposalCard(id=proposal.id, kind=proposal.kind,
                        kind_text=tr.word("proposal_kind", proposal.kind), text="",
                        why=proposal.rationale or "", status=proposal.status,
                        status_text=tr.word("proposal_status", proposal.status))
    if proposal.kind == "hypothesis":
        english = payload.get("statement") or ""
        ukrainian = payload.get("statement_uk") or ""
        card.text, card.original = (ukrainian, english) if ukrainian else (english, "")
        claim = claim_text(payload.get("claim"), tr)
        if claim:
            card.details.append(claim)
    elif proposal.kind == "check":
        tool = payload.get("tool") or "?"
        parameters = payload.get("parameters") or {}
        shown = ", ".join(f"{key}={value}" for key, value in parameters.items())
        card.text = tr.word("tool", tool)
        card.original = f"{tool}({shown})"
        if payload.get("hypothesis_id") in statements:
            card.details.append(tr(
                "proposal.for_hypothesis",
                hypothesis=short(statements[payload["hypothesis_id"]], 70)))
    else:
        evidence = summaries.get(payload.get("evidence_id"))
        statement = statements.get(payload.get("hypothesis_id"))
        card.text = tr("proposal.link", evidence=short(evidence, 80) if evidence else "?",
                       relation=tr.word("relation", payload.get("relation") or "?"),
                       hypothesis=short(statement, 70) if statement else "?")
        if proposal.consistency in CONSISTENCY_BADGE:
            card.badge = (*CONSISTENCY_BADGE[proposal.consistency],
                          tr.word("consistency", proposal.consistency))
            card.badge_reason = proposal.consistency_reason or ""
    based_on = [short(sources[item], 60) for item in payload.get("based_on") or []
                if sources and item in sources]
    if based_on:
        card.details.append(tr("proposal.based_on", items="; ".join(based_on)))
    if proposal.status == "pending":
        inconsistent = proposal.consistency == "inconsistent"
        card.can_accept = not inconsistent
        card.needs_reason = proposal.consistency == "not_checkable"
        card.can_reject = True
    else:
        card.decision = decision_text(proposal, tr)
    return card


def decision_text(proposal, tr: Translator = UK) -> str:
    """What happened to a decided proposal, in plain words."""
    reason = proposal.decision_reason or ""
    if proposal.status == "accepted":
        return tr("proposal.was_accepted", result=tr.word("proposal_result", proposal.result_type)
                  if proposal.result_type else tr("proposal.done"))
    if proposal.status == "expired":
        return tr("proposal.was_expired")
    if proposal.decided_by == "rule":
        if reason.startswith("stale"):
            return tr("proposal.was_stale")
        return tr("proposal.was_unfit", reason=short(reason, 120))
    return (tr("proposal.was_rejected", reason=short(reason, 120)) if reason
            else tr("proposal.was_rejected_plain"))


def claim_text(claim: dict | None, tr: Translator = UK) -> str:
    """«перевірне твердження: найбільше CPU використовує «yes»»."""
    if not claim:
        return ""
    resource = tr.word("resource", str(claim.get("resource")))
    if claim.get("type") == "top_process":
        return tr("claim.top_process", resource=resource, process=claim.get("process"))
    if claim.get("type") == "resource_above":
        threshold = claim.get("threshold")
        if isinstance(threshold, float) and threshold.is_integer():
            threshold = int(threshold)
        return tr("claim.resource_above", resource=resource, threshold=threshold)
    return ""
