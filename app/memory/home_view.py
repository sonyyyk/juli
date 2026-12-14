"""What the home page (v3) shows from memory, without any UI toolkit.

- the open incidents (``open`` / ``investigating``) for the "Інциденти N" list and counter;
- the cards of the memory graph: hypotheses (testing first) and knowledge, up to six,
  identical statements of several cases merged into one card ("×2 · 2 інциденти");
- a case's chronology: observations, hypotheses, checks -> results -> evidence;
- a case's chat with JULI and the cards of its proposals (M5b), and which actions the
  case offers (start, close, reopen).

Everything comes from records the page has read. Nothing here writes: the page calls
``MemoryRepository`` when the user presses a button.
"""

from dataclasses import dataclass, field
from datetime import datetime

from app.memory.map.reader import HypothesisDecision, IncidentRecords, IncidentSummary
from app.memory.models import Knowledge, parse_utc

OPEN_STATUSES = ("open", "investigating")
INCIDENT_STATUS_TEXT = {"open": "відкритий", "investigating": "розслідується",
                        "resolved": "вирішений", "unresolved": "не вирішений"}
HYPOTHESIS_STATUS_TEXT = {"proposed": "запропонована", "testing": "перевіряється",
                          "supported": "підтверджена", "refuted": "спростована",
                          "inconclusive": "без висновку"}
MONTHS = ("січня", "лютого", "березня", "квітня", "травня", "червня", "липня", "серпня",
          "вересня", "жовтня", "листопада", "грудня")
MAX_CARDS = 6
# Card order: the hypothesis being tested first, then what memory knows best.
PRIORITY = {"testing": 0, "supported": 1, "knowledge": 2, "refuted": 3, "proposed": 4,
            "inconclusive": 5}
STYLE = {"supported": "supported", "testing": "testing", "refuted": "refuted",
         "proposed": "neutral", "inconclusive": "neutral", "knowledge": "knowledge"}
MARK = {"supported": "✓", "testing": "?", "refuted": "✗", "inconclusive": "?"}
EMPTY_HINTS = (
    "Коли щось піде не так, відкрийте інцидент — тут з'являться гіпотези JULI.",
    "Перевірки й докази інциденту зберігаються в пам'яті і з'єднуються з цим знаком.",
    "Підтверджене знання з минулих інцидентів теж буде тут.",
)

# --- M5b: the case chat and its proposal cards ---------------------------------------------------
KIND_TEXT = {"hypothesis": "Гіпотеза", "check": "Перевірка", "link": "Зв'язок"}
# The consistency guard's verdict as a status badge of the palette (app.palette.HYPOTHESIS_STYLE):
# ? and ✗ differ in the fill too, not only in the mark.
CONSISTENCY_BADGE = {
    "consistent": ("supported", "✓", "узгоджено з доказом"),
    "not_checkable": ("testing", "?", "потрібне ваше пояснення"),
    "inconsistent": ("refuted", "✗", "суперечить доказу"),
}
PROPOSAL_STATUS_TEXT = {"pending": "чекає на вас", "accepted": "прийнято",
                        "rejected": "відхилено", "expired": "застаріла"}
RESULT_TEXT = {"hypothesis": "гіпотезу додано", "diagnostic_action": "перевірку виконано",
               "memory_relation": "зв'язок додано"}
TOOL_TEXT = {
    "get_cpu_usage": "Навантаження CPU",
    "get_memory_usage": "Використання пам'яті",
    "get_disk_usage": "Заповненість диска",
    "get_system_state": "CPU, пам'ять і диск разом",
    "get_system_pressure": "Тиск ресурсів (PSI)",
    "list_processes": "Список процесів",
    "list_top_processes": "Топ процесів",
    "get_process_info": "Відомості про процес",
    "get_network_io": "Мережевий трафік",
}
RESOURCE_TEXT = {"cpu": "CPU", "memory": "пам'яті", "disk": "диска"}
PARSE_NOTE = "Відповідь не вдалося перевірити, тому пропозицій немає."
CHAT_NOTE = {
    "open": "Почніть розслідування, щоб говорити з JULI про цю справу.",
    "resolved": "Справу закрито. Відкрийте її знову, щоб продовжити розмову.",
    "unresolved": "Справу закрито. Відкрийте її знову, щоб продовжити розмову.",
}
NO_ROOT_CAUSE_HINT = "Без причини M6 не створить перевіреного знання з цієї справи."


@dataclass(frozen=True)
class Case:
    id: str
    title: str
    status: str
    status_text: str
    testing: bool  # a hypothesis is being tested: the gold frame in the list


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
    incident_id: str | None = None   # the newest case of the card (click opens it)
    incident_ids: tuple[str, ...] = ()
    selected: bool = False
    dimmed: bool = False
    updated: str = ""

    @property
    def count_text(self) -> str:
        if self.count < 2:
            return ""
        return f"×{self.count} · {self.cases} {plural(self.cases, 'інцидент', 'інциденти', 'інцидентів')}"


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

def plural(number: int, one: str, few: str, many: str) -> str:
    if number % 10 == 1 and number % 100 != 11:
        return one
    if 2 <= number % 10 <= 4 and not 12 <= number % 100 <= 14:
        return few
    return many


def human_date(value: str | None) -> str:
    """``2026-12-08T12:56:30+00:00`` -> ``8 грудня`` (local time)."""
    if not value:
        return ""
    try:
        moment = parse_utc(value).astimezone()
    except (TypeError, ValueError):
        return ""
    return f"{moment.day} {MONTHS[moment.month - 1]}"


def decision_caption(status: str, actor: str, at: str) -> str:
    """Who and when decided, in plain words: «підтвердило правило · 8 грудня»."""
    day = human_date(at)
    if status == "testing":
        return f"перевіряється з {day}".strip()
    words = {
        "supported": {"rule": "підтвердило правило", "user": "ви підтвердили",
                      "llm": "підтвердила LLM"},
        "refuted": {"rule": "спростувало правило", "user": "ви спростували",
                    "llm": "спростувала LLM"},
        "proposed": {"rule": "з пам'яті", "user": "ви запропонували",
                     "llm": "запропонувала LLM"},
        "inconclusive": {"rule": "без висновку", "user": "ви лишили без висновку",
                         "llm": "без висновку (LLM)"},
    }.get(status, {})
    who = words.get(actor, HYPOTHESIS_STATUS_TEXT.get(status, status))
    return f"{who} · {day}" if day else who


def short(text: str, limit: int = 90) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


# --- cases ------------------------------------------------------------------------------------

def open_cases(summaries: list[IncidentSummary],
               decisions: list[HypothesisDecision]) -> list[Case]:
    """Open cases, newest first; ``testing`` when one of their hypotheses is tested."""
    tested = {item.hypothesis.incident_id for item in decisions
              if item.hypothesis.status == "testing"}
    cases = [Case(item.id, item.title, item.status, INCIDENT_STATUS_TEXT.get(item.status,
                                                                             item.status),
                  item.id in tested)
             for item in summaries if item.status in OPEN_STATUSES]
    order = {item.id: item.created_at for item in summaries}
    return sorted(cases, key=lambda case: order[case.id], reverse=True)


# --- graph cards ------------------------------------------------------------------------------

def graph_cards(decisions: list[HypothesisDecision], knowledge: list[Knowledge] = (),
                open_case: str | None = None, limit: int = MAX_CARDS) -> list[Card]:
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
            caption=decision_caption(status, newest.decided_by, newest.decided_at),
            mark=MARK.get(status, ""), count=len(items), cases=len(incidents),
            incident_id=incidents[0], incident_ids=tuple(incidents),
            updated=newest.hypothesis.updated_at))
    for item in knowledge:
        if item.status in ("failed", "deprecated"):
            continue
        times = item.times_confirmed
        caption = (f"знання · підтверджено {times} {plural(times, 'раз', 'рази', 'разів')}"
                   if times else "знання · ще не перевірене")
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

def case_timeline(records: IncidentRecords) -> list[Entry]:
    """Observations, hypotheses, checks, results and evidence in time order."""
    statements = {item.id: item.statement for item in records.hypotheses}
    results = {item.id: item for item in records.tool_results}
    entries = []
    for item in records.observations:
        entries.append(Entry("observation", item.observed_at, "спостереження",
                             short(item.statement, 140)))
    for item in records.hypotheses:
        entries.append(Entry("hypothesis", item.created_at, "гіпотеза",
                             f"{short(item.statement, 140)} — "
                             f"{HYPOTHESIS_STATUS_TEXT.get(item.status, item.status)}"))
    for item in records.actions:
        at = item.started_at or item.finished_at or ""
        target = f" для «{short(statements[item.hypothesis_id], 60)}»" \
            if item.hypothesis_id in statements else ""
        entries.append(Entry("check", at, "перевірка", f"{item.tool_name}{target}"))
        result = results.get(item.tool_result_id)
        if result is not None:
            entries.append(Entry("result", result.created_at, "результат",
                                 f"{result.tool_name}: {_result_word(result.status)}"))
    for item in records.evidence:
        tool = results[item.source_ref].tool_name if item.source_ref in results else \
            {"observation": "спостереження", "user": "ви"}.get(item.source_type, item.source_type)
        links = [f"{'підтримує' if rel.relation == 'supports' else 'спростовує'} гіпотезу "
                 f"«{short(statements.get(rel.dst_id, ''), 60)}»"
                 for rel in records.relations
                 if rel.src_type == "evidence" and rel.src_id == item.id
                 and rel.relation in ("supports", "contradicts") and rel.status != "refuted"]
        entries.append(Entry("evidence", item.created_at, "доказ",
                             f"{tool}: {short(item.summary, 110)}", links))
    order = {"observation": 0, "hypothesis": 1, "check": 2, "result": 3, "evidence": 4}
    entries.sort(key=lambda entry: (_moment(entry.at), order[entry.kind]))
    return entries


def evidence_line(entry: Entry) -> str:
    """«доказ · list_top_processes: … — підтримує гіпотезу «…»»."""
    tail = "; ".join(entry.links)
    return f"доказ · {entry.text}" + (f" — {tail}" if tail else "")


def _result_word(status: str) -> str:
    return {"success": "успішно", "partial": "частково", "error": "помилка"}.get(status, status)


def _moment(value: str) -> datetime:
    try:
        return parse_utc(value)
    except (TypeError, ValueError):
        return datetime.min.replace(tzinfo=parse_utc("2000-01-01T00:00:00+00:00").tzinfo)


# --- M5b: the case chat --------------------------------------------------------------------------

def case_actions(status: str, hypotheses: list, pending: int = 0) -> CaseActions:
    """The buttons of a case. Closing as resolved may name a supported hypothesis of this
    case as the cause (C14); when there is exactly one, it is the default."""
    supported = [(item.id, short(item.statement, 80)) for item in hypotheses
                 if item.status == "supported"]
    return CaseActions(
        start=status == "open", close=status == "investigating",
        reopen=status in ("resolved", "unresolved"), chat=status == "investigating",
        chat_note=CHAT_NOTE.get(status, ""), root_causes=supported,
        default_root_cause=supported[0][0] if len(supported) == 1 else None, pending=pending)


def chat_items(messages: list, proposals: list, hypotheses: list, evidence: list,
               observations: list = ()) -> list[ChatItem]:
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
        note = PARSE_NOTE if message.parse_status in ("invalid_json", "schema_error") else ""
        cards = [proposal_card(item, statements, summaries, sources)
                 for item in by_message.get(message.id, [])]
        items.append(ChatItem(message.role, message.content, note, cards))
    return items


def proposal_card(proposal, statements: dict[str, str], summaries: dict[str, str],
                  sources: dict[str, str] | None = None) -> ProposalCard:
    payload = proposal.payload
    card = ProposalCard(id=proposal.id, kind=proposal.kind,
                        kind_text=KIND_TEXT.get(proposal.kind, proposal.kind), text="",
                        why=proposal.rationale or "", status=proposal.status,
                        status_text=PROPOSAL_STATUS_TEXT.get(proposal.status, proposal.status))
    if proposal.kind == "hypothesis":
        english = payload.get("statement") or ""
        ukrainian = payload.get("statement_uk") or ""
        card.text, card.original = (ukrainian, english) if ukrainian else (english, "")
        claim = claim_text(payload.get("claim"))
        if claim:
            card.details.append(claim)
    elif proposal.kind == "check":
        tool = payload.get("tool") or "?"
        parameters = payload.get("parameters") or {}
        shown = ", ".join(f"{key}={value}" for key, value in parameters.items())
        card.text = TOOL_TEXT.get(tool, tool)
        card.original = f"{tool}({shown})"
        if payload.get("hypothesis_id") in statements:
            card.details.append(f"для гіпотези «{short(statements[payload['hypothesis_id']], 70)}»")
    else:
        evidence = summaries.get(payload.get("evidence_id"))
        statement = statements.get(payload.get("hypothesis_id"))
        verb = {"supports": "підтримує", "contradicts": "спростовує"}.get(
            payload.get("relation"), "?")
        card.text = (f"доказ «{short(evidence, 80) if evidence else '?'}» {verb} гіпотезу "
                     f"«{short(statement, 70) if statement else '?'}»")
        if proposal.consistency in CONSISTENCY_BADGE:
            card.badge = CONSISTENCY_BADGE[proposal.consistency]
            card.badge_reason = proposal.consistency_reason or ""
    based_on = [short(sources[item], 60) for item in payload.get("based_on") or []
                if sources and item in sources]
    if based_on:
        card.details.append("на основі: " + "; ".join(based_on))
    if proposal.status == "pending":
        inconsistent = proposal.consistency == "inconsistent"
        card.can_accept = not inconsistent
        card.needs_reason = proposal.consistency == "not_checkable"
        card.can_reject = True
    else:
        card.decision = decision_text(proposal)
    return card


def decision_text(proposal) -> str:
    """What happened to a decided proposal, in plain words."""
    reason = proposal.decision_reason or ""
    if proposal.status == "accepted":
        return f"прийнято · {RESULT_TEXT.get(proposal.result_type, 'зроблено')}"
    if proposal.status == "expired":
        return "застаріла: справу закрито"
    if proposal.decided_by == "rule":
        if reason.startswith("stale"):
            return "застаріла: справа змінилася, поки ви вирішували"
        return f"непридатна: {short(reason, 120)}"
    return f"відхилено: {short(reason, 120)}" if reason else "відхилено"


def claim_text(claim: dict | None) -> str:
    """«перевірне твердження: найбільше CPU використовує «yes»»."""
    if not claim:
        return ""
    resource = RESOURCE_TEXT.get(claim.get("resource"), claim.get("resource"))
    if claim.get("type") == "top_process":
        return f"перевірне твердження: найбільше {resource} використовує «{claim.get('process')}»"
    if claim.get("type") == "resource_above":
        threshold = claim.get("threshold")
        if isinstance(threshold, float) and threshold.is_integer():
            threshold = int(threshold)
        return f"перевірне твердження: використання {resource} ≥ {threshold}%"
    return ""
