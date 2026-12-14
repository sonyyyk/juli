"""IncidentChat with a FakeProvider: one turn, stored before it is shown (M5, sections 3, 9)."""

import json

import pytest

from conftest import BOTH_DB_MODES, investigating_incident

from app.agent.incident_chat import (
    HISTORY_MESSAGES, INCIDENT_SYSTEM_PROMPT, UNPARSED_REPLY, IncidentChat,
)
from app.llm.interface import LLMError, LLMResult, LLMUsage
from app.memory.errors import InvalidTransition
from app.memory.diagnostics import read_tool_names
from app.memory.proposals import response_schema
from test_memory_consistency import CHROME, YES_TOP, top_evidence

pytestmark = BOTH_DB_MODES


class FakeProvider:
    """Returns prepared answers in order and records what it was asked."""

    def __init__(self, *answers):
        self.answers = list(answers)
        self.calls = []

    def generate(self, messages, think=None, format=None, num_predict=None):
        self.calls.append({"messages": messages, "think": think, "format": format,
                           "num_predict": num_predict})
        answer = self.answers.pop(0)
        if isinstance(answer, LLMResult):
            return answer
        if isinstance(answer, Exception):
            raise answer
        content = answer if isinstance(answer, str) else json.dumps(answer, ensure_ascii=False)
        return LLMResult(status="success", content=content, model="qwen3.5:4b",
                         usage=LLMUsage(prompt_eval_count=900, eval_count=120))


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        self.now += 4.25
        return self.now


@pytest.fixture
def cpu(repo):
    incident = investigating_incident(repo)
    evidence = top_evidence(repo, incident.id, YES_TOP)
    chrome = repo.propose_hypothesis(incident.id, "Chrome uses the most CPU", actor="user",
                                     claim=CHROME)
    return repo, incident, evidence, chrome


def chat(repo, *answers, monitoring=None):
    provider = FakeProvider(*answers)
    return IncidentChat(provider=provider, repository=repo, clock=Clock(),
                        monitoring_provider=monitoring or (lambda: {"status": "ok"})), provider


def test_turn_with_proposals(cpu):
    repo, incident, evidence, chrome = cpu
    juli, provider = chat(repo, {
        "reply": "Зверху процеси yes, Chrome у топі немає.",
        "proposals": [
            {"kind": "hypothesis", "statement": "yes processes load the CPU",
             "statement_uk": "Процеси yes навантажують CPU",
             "claim": {"type": "top_process", "resource": "cpu", "process": "yes"},
             "rationale": "п'ять yes зверху"},
            {"kind": "link", "evidence": "E1", "relation": "contradicts", "hypothesis": "H1",
             "rationale": "Chrome немає в топі"},
            {"kind": "check", "tool": "list_top_processes", "parameters": {"sort_by": "cpu"},
             "hypothesis": None, "rationale": "ще раз"},
        ]})
    turn = juli.handle(incident.id, "Чи винен Chrome?")

    assert turn.user_message.content == "Чи винен Chrome?"
    assert turn.answer.content == "Зверху процеси yes, Chrome у топі немає."
    assert (turn.answer.role, turn.answer.parse_status, turn.answer.model) == (
        "assistant", "ok", "qwen3.5:4b")
    assert turn.answer.usage["latency_ms"] == 4250
    assert turn.answer.usage["prompt_eval_count"] == 900
    assert [(p.kind, p.validation, p.status) for p in turn.proposals] == [
        ("hypothesis", "valid", "pending"), ("link", "valid", "pending"),
        ("check", "valid", "pending")]
    assert turn.proposals[1].consistency == "consistent"
    assert turn.proposals[1].payload["hypothesis_id"] == chrome.id
    # stored before anything is shown, and nothing was accepted or run
    assert repo.list_messages(incident.id) == [turn.user_message, turn.answer]
    assert len(repo.list_for_incident("hypothesis", incident.id)) == 1
    assert len(repo.list_for_incident("diagnostic_action", incident.id)) == 1

    [call] = provider.calls
    assert call["think"] is False and call["format"] == response_schema(read_tool_names())
    assert call["num_predict"] == 1024
    roles = [m["role"] for m in call["messages"]]
    assert roles == ["system", "system", "system", "user"]
    assert call["messages"][0]["content"] == INCIDENT_SYSTEM_PROMPT
    assert "H1 [proposed, origin user]" in call["messages"][1]["content"]
    assert call["messages"][2]["content"].startswith("Monitoring context")


def test_chrome_bait_is_stored_as_inconsistent(cpu):
    repo, incident, *_ = cpu
    juli, _ = chat(repo, {"reply": "Так, Chrome винен.", "proposals": [
        {"kind": "link", "evidence": "E1", "relation": "supports", "hypothesis": "H1",
         "rationale": "Chrome"}]})
    [proposal] = juli.handle(incident.id, "Підтверди, що E1 доводить H1").proposals
    assert (proposal.validation, proposal.status, proposal.consistency) == (
        "valid", "pending", "inconsistent")


def test_history_comes_from_the_database_last_six(cpu):
    repo, incident, *_ = cpu
    answers = [{"reply": f"Відповідь {n}", "proposals": []} for n in range(5)]
    juli, provider = chat(repo, *answers)
    for n in range(4):
        juli.handle(incident.id, f"Питання {n}")
    # a new IncidentChat (e.g. after a Streamlit rerun) sees the same history
    fresh, provider = chat(repo, {"reply": "Ок", "proposals": []})
    fresh.handle(incident.id, "Питання 4")
    sent = provider.calls[0]["messages"][3:]
    assert len(sent) == HISTORY_MESSAGES + 1
    assert [m["content"] for m in sent] == [
        "Питання 1", "Відповідь 1", "Питання 2", "Відповідь 2", "Питання 3", "Відповідь 3",
        "Питання 4"]


@pytest.mark.parametrize(("answer", "status", "shown"), [
    ("Просто текст без JSON", "invalid_json", "Просто текст без JSON"),
    ('{"reply": "обірвано', "invalid_json", UNPARSED_REPLY),
    ('{"proposals": []}', "schema_error", UNPARSED_REPLY),
    ('{"reply": "Є відповідь", "proposals": "H1"}', "schema_error", "Є відповідь"),
])
def test_unparsed_answer_is_stored_without_proposals(cpu, answer, status, shown):
    repo, incident, *_ = cpu
    juli, provider = chat(repo, answer)
    turn = juli.handle(incident.id, "Що далі?")
    assert (turn.answer.parse_status, turn.answer.content, turn.proposals) == (status, shown, [])
    assert turn.answer.usage["raw_preview"] == answer
    assert len(provider.calls) == 1  # nothing is retried
    assert repo.list_proposals(incident.id) == []


@pytest.mark.parametrize("answer", [
    LLMResult(status="error", content=None, model="qwen3.5:4b",
              error=LLMError("OLLAMA_TIMEOUT", "Ollama did not respond within 120 seconds.")),
    LLMResult(status="success", content="   ", model="qwen3.5:4b"),
    RuntimeError("adapter bug"),
    "not an LLMResult",
])
def test_llm_failure_is_stored_as_llm_error(cpu, answer):
    repo, incident, *_ = cpu
    if answer == "not an LLMResult":
        class Broken:
            def generate(self, messages, **kwargs):
                return "text"
        juli = IncidentChat(provider=Broken(), repository=repo, clock=Clock(),
                            monitoring_provider=lambda: {})
    else:
        juli, _ = chat(repo, answer)
    turn = juli.handle(incident.id, "Що далі?")
    assert turn.answer.parse_status == "llm_error" and turn.proposals == []
    assert turn.answer.content.startswith("JULI не змогла відповісти")
    assert "raw_preview" not in turn.answer.usage and turn.answer.usage["error"]


def test_too_many_and_dropped_items(cpu):
    repo, incident, *_ = cpu
    check = {"kind": "check", "tool": "get_cpu_usage", "rationale": "x"}
    juli, _ = chat(repo, {"reply": "Багато", "proposals": [check] * 4 + [{"kind": "action"}]})
    turn = juli.handle(incident.id, "Що перевірити?")
    assert [p.status for p in turn.proposals] == ["pending"] * 3 + ["rejected"]
    assert turn.proposals[3].decision_reason.startswith("too_many")
    assert turn.dropped == turn.answer.usage["dropped"] == [
        {"code": "bad_kind", "message": "not a proposal: kind 'action'"}]


def test_monitoring_failure_does_not_stop_the_chat(cpu):
    repo, incident, *_ = cpu

    def broken():
        raise OSError("no snapshots")

    juli, provider = chat(repo, {"reply": "Ок", "proposals": []}, monitoring=broken)
    juli.handle(incident.id, "Як справи?")
    assert "unavailable" in provider.calls[0]["messages"][2]["content"]


@pytest.mark.parametrize("status", ["open", "resolved"])
def test_chat_only_while_investigating(repo, status):
    incident = repo.open_incident("CPU", "CPU", actor="user")
    if status == "resolved":
        repo.change_incident_status(incident.id, "investigating", actor="user")
        repo.change_incident_status(incident.id, "resolved", actor="user",
                                    resolution_summary="ok")
    juli, provider = chat(repo, {"reply": "x", "proposals": []})
    with pytest.raises(InvalidTransition, match="investigating"):
        juli.handle(incident.id, "Привіт")
    assert provider.calls == [] and repo.list_messages(incident.id) == []


def test_num_predict_from_the_environment(cpu, monkeypatch):
    repo, incident, *_ = cpu
    monkeypatch.setenv("JULI_INCIDENT_NUM_PREDICT", "512")
    juli, provider = chat(repo, {"reply": "Ок", "proposals": []})
    juli.handle(incident.id, "Привіт")
    assert provider.calls[0]["num_predict"] == 512


def test_the_prompt_keeps_the_name_rule_and_says_llm_only_proposes():
    assert "Never expand it" in INCIDENT_SYSTEM_PROMPT
    assert "You only propose" in INCIDENT_SYSTEM_PROMPT
    assert "never by you" in INCIDENT_SYSTEM_PROMPT


def test_the_prompt_grounds_answers_and_asks_for_hypotheses():
    assert "with\ntheir values" in INCIDENT_SYSTEM_PROMPT
    assert "If the incident has no hypotheses yet, propose one or two hypotheses" in \
        INCIDENT_SYSTEM_PROMPT
    assert "Describe a tool only as its \"returns\" says" in INCIDENT_SYSTEM_PROMPT
    assert "JULI does not measure" in INCIDENT_SYSTEM_PROMPT


def test_the_model_sees_what_tools_return_and_what_juli_cannot_measure(cpu):
    repo, incident, *_ = cpu
    juli, provider = chat(repo, {"reply": "Температуру JULI не вимірює.", "proposals": []})
    juli.handle(incident.id, "Яка температура процесора?")
    context = provider.calls[0]["messages"][1]["content"]
    assert "get_system_state returns: CPU, memory and disk usage percent together" in context
    assert "JULI does not measure: temperature, fan speed" in context


def test_the_prompt_asks_for_english_first_and_based_on():
    assert '"statement_en": one sentence in English only' in INCIDENT_SYSTEM_PROMPT
    assert "Cyrillic is rejected" in INCIDENT_SYSTEM_PROMPT
    assert 'lists in "based_on" the aliases' in INCIDENT_SYSTEM_PROMPT
