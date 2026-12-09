"""What the home page (v3) shows from memory, without any UI toolkit.

- the open incidents (``open`` / ``investigating``) for the "Інциденти N" list and counter;
- the cards of the memory graph: hypotheses (testing first) and knowledge, up to six,
  identical statements of several cases merged into one card ("×2 · 2 інциденти");
- a case's chronology: observations, hypotheses, checks -> results -> evidence.

Everything comes from read-only records (``app.memory.map.reader``). Nothing here
writes, and LLM suggestions are not shown (that is M5).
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
CASE_CHAT_LATER = "Розмова в інциденті з'явиться в наступному етапі"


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
