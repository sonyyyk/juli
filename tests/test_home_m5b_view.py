"""Home (M5b) without Streamlit: the case chat, proposal cards and case actions."""

import pytest

from conftest import BOTH_DB_MODES, investigating_incident

from app import palette
from app.i18n import UK
from app.memory import home_view
from test_memory_consistency import CHROME, YES, YES_TOP, top_evidence
from test_memory_proposal_repo import turn

pytestmark = BOTH_DB_MODES


@pytest.fixture
def cpu(repo):
    incident = investigating_incident(repo)
    evidence = top_evidence(repo, incident.id, YES_TOP)
    chrome = repo.propose_hypothesis(incident.id, "Chrome uses the most CPU", actor="user",
                                     claim=CHROME)
    plain = repo.propose_hypothesis(incident.id, "Something loads the CPU", actor="user")
    return repo, incident, evidence, chrome, plain


def items(repo, incident_id):
    return home_view.chat_items(repo.list_messages(incident_id),
                                repo.list_proposals(incident_id),
                                repo.list_for_incident("hypothesis", incident_id),
                                repo.list_for_incident("evidence", incident_id),
                                repo.list_for_incident("observation", incident_id))


def test_chat_items_pair_answers_with_their_cards(cpu):
    repo, incident, *_ = cpu
    repo.add_message(incident.id, "Чи винен Chrome?")
    turn(repo, incident.id, {"kind": "check", "tool": "get_cpu_usage"}, content="Перевірмо CPU")
    chat = items(repo, incident.id)
    assert [(item.role, item.text, len(item.cards)) for item in chat] == [
        ("user", "Чи винен Chrome?", 0), ("assistant", "Перевірмо CPU", 1)]


def test_hypothesis_card_shows_ukrainian_with_english_under_it(cpu):
    repo, incident, *_ = cpu
    turn(repo, incident.id, {"kind": "hypothesis", "statement": "yes processes load the CPU",
                             "statement_uk": "Процеси yes навантажують CPU", "claim": YES,
                             "rationale": "п'ять yes зверху"})
    [card] = items(repo, incident.id)[0].cards
    assert (card.kind_text, card.text, card.original, card.why) == (
        "Гіпотеза", "Процеси yes навантажують CPU", "yes processes load the CPU",
        "п'ять yes зверху")
    assert card.details == ["перевірне твердження: найбільше CPU використовує «yes»"]
    assert (card.status_text, card.can_accept, card.needs_reason, card.can_reject) == (
        "чекає на вас", True, False, True)
    assert card.badge is None


def test_hypothesis_without_translation_is_english_only(cpu):
    repo, incident, *_ = cpu
    turn(repo, incident.id, {"kind": "hypothesis", "statement": "Docker loads the CPU",
                             "claim": {"type": "resource_above", "resource": "cpu",
                                       "threshold": 90.0}})
    [card] = items(repo, incident.id)[0].cards
    assert (card.text, card.original) == ("Docker loads the CPU", "")
    assert card.details == ["перевірне твердження: використання CPU ≥ 90%"]


def test_check_card_names_the_tool_in_ukrainian(cpu):
    repo, incident, *_ = cpu
    turn(repo, incident.id, {"kind": "check", "tool": "list_top_processes",
                             "parameters": {"sort_by": "cpu", "limit": 5}, "hypothesis": "H1"})
    [card] = items(repo, incident.id)[0].cards
    assert (card.kind_text, card.text) == ("Перевірка", "Топ процесів")
    assert card.original == "list_top_processes(limit=5, sort_by=cpu)"  # stored sorted
    assert card.details == ["для гіпотези «Chrome uses the most CPU»"]


@pytest.mark.parametrize(("hypothesis", "relation", "badge", "accept", "reason"), [
    ("H1", "contradicts", ("supported", "✓", "узгоджено з доказом"), True, False),
    ("H2", "supports", ("testing", "?", "потрібне ваше пояснення"), True, True),
    ("H1", "supports", ("refuted", "✗", "суперечить доказу"), False, False),
])
def test_link_cards_carry_the_guard_badge_and_the_buttons(cpu, hypothesis, relation, badge,
                                                          accept, reason):
    repo, incident, *_ = cpu
    turn(repo, incident.id, {"kind": "link", "evidence": "E1", "relation": relation,
                             "hypothesis": hypothesis})
    [card] = items(repo, incident.id)[0].cards
    assert card.badge == badge
    assert (card.can_accept, card.needs_reason, card.can_reject) == (accept, reason, True)
    assert card.text.startswith("доказ «Top 5 of 496 processes by CPU")
    assert "гіпотезу «" in card.text and ("підтримує" if relation == "supports"
                                          else "спростовує") in card.text
    assert card.badge_reason


def test_badges_are_palette_status_badges_that_differ_by_fill():
    fills = {key: palette.HYPOTHESIS_STYLE[style][0]
             for key, (style, _) in home_view.CONSISTENCY_BADGE.items()}
    assert len(set(fills.values())) == 3
    assert fills["not_checkable"] == palette.GOLD and fills["inconsistent"] == palette.BORDER


def test_decided_cards_have_no_buttons_and_say_what_happened(cpu):
    repo, incident, *_ = cpu
    _, stored = turn(repo, incident.id,
                     {"kind": "hypothesis", "statement": "Docker loads the CPU"},
                     {"kind": "hypothesis", "statement": "Snap updates load the CPU"},
                     {"kind": "check", "tool": "rm_rf"})
    repo.accept_proposal(stored[0].id, actor="user")
    repo.reject_proposal(stored[1].id, actor="user", reason="No snaps here")
    cards = items(repo, incident.id)[0].cards
    assert [(c.status_text, c.decision) for c in cards] == [
        ("прийнято", "прийнято · гіпотезу додано"),
        ("відхилено", "відхилено: No snaps here"),
        ("відхилено", "непридатна: unknown_tool: 'rm_rf' is not a read tool"),
    ]
    assert not any(c.can_accept or c.can_reject for c in cards)


def test_stale_and_expired_cards(cpu):
    repo, incident, *_ = cpu
    _, [stale, left] = turn(repo, incident.id,
                            {"kind": "hypothesis", "statement": "Docker loads the CPU"},
                            {"kind": "check", "tool": "get_cpu_usage"})
    repo.propose_hypothesis(incident.id, "Docker loads the CPU", actor="user")
    repo.accept_proposal(stale.id, actor="user")
    repo.change_incident_status(incident.id, "unresolved", actor="user",
                                resolution_summary="gone")
    cards = items(repo, incident.id)[0].cards
    assert [c.decision for c in cards] == ["застаріла: інцидент змінився, поки ви вирішували",
                                           "застаріла: інцидент закрито"]


def test_an_unchecked_answer_has_a_note(cpu):
    repo, incident, *_ = cpu
    repo.record_turn(incident.id, "Просто текст", "m", "invalid_json", {"latency_ms": 1}, [])
    [item] = items(repo, incident.id)
    assert item.note == UK("case.parse_note") and item.cards == []


# --- case actions ---------------------------------------------------------------------------------


@pytest.mark.parametrize(("status", "start", "close", "reopen", "chat"), [
    ("open", True, False, False, False),
    ("investigating", False, True, False, True),
    ("resolved", False, False, True, False),
    ("unresolved", False, False, True, False),
])
def test_case_actions_follow_the_status(status, start, close, reopen, chat):
    actions = home_view.case_actions(status, [])
    assert (actions.start, actions.close, actions.reopen, actions.chat) == (
        start, close, reopen, chat)
    assert bool(actions.chat_note) is not chat


def test_root_cause_choices_are_the_supported_hypotheses(cpu):
    repo, incident, evidence, chrome, plain = cpu
    yes = repo.propose_hypothesis(incident.id, "yes processes load the CPU", actor="user",
                                  claim=YES)
    repo.link_evidence(evidence.id, "supports", yes.id, actor="user", reason="top-5")
    hypotheses = repo.list_for_incident("hypothesis", incident.id)
    actions = home_view.case_actions("investigating", hypotheses, pending=2)
    assert actions.root_causes == [(yes.id, "yes processes load the CPU")]
    assert actions.default_root_cause == yes.id and actions.pending == 2

    repo.link_evidence(evidence.id, "supports", plain.id, actor="user", reason="load")
    two = home_view.case_actions("investigating",
                                 repo.list_for_incident("hypothesis", incident.id))
    assert len(two.root_causes) == 2 and two.default_root_cause is None
    assert home_view.case_actions("investigating", []).root_causes == []


def test_card_says_what_the_proposal_is_based_on(cpu):
    repo, incident, *_ = cpu
    repo.add_observation(incident.id, "metric", "cpu usage 0.7% (snapshot 6160)",
                         "2026-12-14T10:00:00+00:00", "fresh", "user", actor="user")
    turn(repo, incident.id, {"kind": "check", "tool": "get_cpu_usage", "based_on": ["O1", "E1"]},
         {"kind": "check", "tool": "get_memory_usage", "based_on": []})
    with_sources, without = items(repo, incident.id)[0].cards
    [line] = [d for d in with_sources.details if d.startswith("на основі: ")]
    assert line.startswith("на основі: cpu usage 0.7% (snapshot 6160); Top 5 of 496 processes")
    assert not [d for d in without.details if d.startswith("на основі")]
