"""Parsing, aliases and validation of LLM proposals (M5 specification, sections 3-4)."""

import json

import pytest

from app.memory.proposals import (
    MAX_PROPOSALS, RAW_PREVIEW_BYTES, RESPONSE_SCHEMA, AliasMap, HypothesisInfo, IncidentState,
    normalize_statement, parse_model_output, raw_preview, review_proposals, validate_payload,
)

H1, H2, E1, E2 = "hyp_" + "1" * 32, "hyp_" + "2" * 32, "ev_" + "1" * 32, "ev_" + "2" * 32


@pytest.fixture
def aliases():
    mapping = AliasMap()
    mapping.add("H", H1)
    mapping.add("H", H2)
    mapping.add("E", E1)
    mapping.add("E", E2)
    return mapping


STATE = IncidentState(
    status="investigating",
    hypotheses=(HypothesisInfo(H1, "H1", "yes processes load the CPU", "testing"),
                HypothesisInfo(H2, "H2", "Chrome uses the most CPU.", "refuted")),
    live_links=frozenset({(E1, H1)}),
)


def review(*items, state=STATE, aliases=None):
    mapping = aliases or AliasMap({"H1": H1, "H2": H2, "E1": E1, "E2": E2})
    return review_proposals(list(items), mapping, state)


def codes(draft):
    return [error["code"] for error in draft.errors]


# --- aliases ---------------------------------------------------------------------------------


def test_aliases_are_numbered_per_letter_and_resolve(aliases):
    assert aliases.ids == {"H1": H1, "H2": H2, "E1": E1, "E2": E2}
    assert aliases.resolve("h2", "H") == H2
    assert aliases.resolve(" E1 ", "E") == E1
    assert aliases.resolve(H1, "H") == H1          # a full id of this incident is accepted
    assert aliases.resolve("E1", "H") is None      # wrong kind
    assert aliases.resolve("H9", "H") is None
    assert aliases.resolve(None, "H") is None
    assert aliases.alias_of(E2) == "E2"


# --- parsing ---------------------------------------------------------------------------------


def test_parse_ok():
    output = parse_model_output(json.dumps({"reply": " Привіт ", "proposals": []}))
    assert (output.parse_status, output.reply, output.items) == ("ok", "Привіт", [])


@pytest.mark.parametrize(("text", "status"), [
    ("Звичайний текст", "invalid_json"),
    ('{"reply": "обірвано', "invalid_json"),
    ("", "invalid_json"),
    ("[1, 2]", "schema_error"),
    ('{"proposals": []}', "schema_error"),
    ('{"reply": "  ", "proposals": []}', "schema_error"),
    ('{"reply": "ok", "proposals": {"kind": "link"}}', "schema_error"),
])
def test_parse_failures_never_raise(text, status):
    output = parse_model_output(text)
    assert output.parse_status == status and output.items == [] and output.problem


def test_missing_or_null_proposals_mean_none():
    assert parse_model_output('{"reply": "ok"}').items == []
    assert parse_model_output('{"reply": "ok", "proposals": null}').parse_status == "ok"


def test_raw_preview_is_cut_to_2_kib():
    preview = raw_preview("ї" * 5000)
    assert len(preview.encode("utf-8")) <= RAW_PREVIEW_BYTES and preview.startswith("ї")


def test_schema_lists_reply_first():
    assert list(RESPONSE_SCHEMA["properties"]) == ["reply", "proposals"]


# --- hypotheses -------------------------------------------------------------------------------


def test_valid_hypothesis_with_claim_and_translation():
    [draft], dropped = review({"kind": "hypothesis", "statement": "Docker builds load the CPU",
                               "statement_uk": "Збірка Docker навантажує CPU",
                               "claim": {"type": "top_process", "resource": "cpu",
                                         "process": "dockerd"},
                               "rationale": "Бо так"})
    assert dropped == [] and draft.validation == "valid" and draft.errors == []
    assert draft.payload == {"statement": "Docker builds load the CPU",
                             "statement_uk": "Збірка Docker навантажує CPU",
                             "claim": {"type": "top_process", "resource": "cpu",
                                       "process": "dockerd"}}
    assert draft.rationale == "Бо так"


@pytest.mark.parametrize(("item", "expected"), [
    ({"statement": "  "}, ["empty"]),
    ({}, ["empty"]),
    ({"statement": "Хром навантажує CPU"}, ["not_english"]),
    ({"statement": "x" * 201}, ["too_long"]),
    ({"statement": "Disk fills", "claim": {"type": "top_process", "resource": "disk",
                                           "process": "x"}}, ["bad_claim"]),
    ({"statement": "Disk fills", "claim": "chrome"}, ["bad_claim"]),
])
def test_invalid_hypotheses(item, expected):
    [draft], _ = review({"kind": "hypothesis", **item})
    assert draft.validation == "invalid" and codes(draft) == expected


def test_duplicate_of_any_hypothesis_names_alias_and_status():
    [draft], _ = review({"kind": "hypothesis", "statement": "  chrome USES the most cpu "})
    assert draft.validation == "duplicate"
    assert draft.errors == [{"code": "duplicate", "message": "already refuted: H2"}]


def test_duplicate_within_one_answer():
    first, second = review({"kind": "hypothesis", "statement": "Docker loads the CPU"},
                           {"kind": "hypothesis", "statement": "docker loads the cpu."})[0]
    assert (first.validation, second.validation) == ("valid", "duplicate")


def test_normalize_statement():
    assert normalize_statement("  Chrome   uses CPU. ") == "chrome uses cpu"


# --- checks --------------------------------------------------------------------------------


def test_valid_check_converts_parameters_and_resolves_the_hypothesis():
    [draft], _ = review({"kind": "check", "tool": "list_top_processes",
                         "parameters": {"sort_by": "cpu", "limit": "10"}, "hypothesis": "H2",
                         "rationale": "Хто зверху?"})
    assert draft.validation == "valid"
    assert draft.payload == {"tool": "list_top_processes",
                             "parameters": {"sort_by": "cpu", "limit": 10},
                             "hypothesis_id": H2, "aliases": {"hypothesis": "H2"}}


@pytest.mark.parametrize(("item", "expected"), [
    ({"tool": "kill_process", "parameters": {}}, ["unknown_tool"]),
    ({"tool": "list_top_processes", "parameters": {"sort_by": "gpu"}}, ["bad_parameters"]),
    ({"tool": "list_top_processes", "parameters": {"pid": 1}}, ["bad_parameters"]),
    ({"tool": "list_top_processes", "parameters": "cpu"}, ["bad_parameters"]),
    ({"tool": "get_cpu_usage", "hypothesis": "H7"}, ["unknown_alias"]),
    ({"tool": "get_cpu_usage", "hypothesis": "E1"}, ["unknown_alias"]),
])
def test_invalid_checks(item, expected):
    [draft], _ = review({"kind": "check", **item})
    assert draft.validation == "invalid" and codes(draft) == expected


def test_check_without_hypothesis_or_parameters_is_valid():
    [draft], _ = review({"kind": "check", "tool": "get_cpu_usage", "hypothesis": None})
    assert draft.validation == "valid"
    assert draft.payload == {"tool": "get_cpu_usage", "parameters": {}, "hypothesis_id": None}


# --- links ---------------------------------------------------------------------------------


def test_valid_link():
    [draft], _ = review({"kind": "link", "evidence": "E2", "relation": "supports",
                         "hypothesis": "H1"})
    assert draft.validation == "valid"
    assert draft.payload == {"evidence_id": E2, "relation": "supports", "hypothesis_id": H1,
                             "aliases": {"evidence": "E2", "hypothesis": "H1"}}


@pytest.mark.parametrize(("item", "expected", "validation"), [
    ({"evidence": "E9", "relation": "supports", "hypothesis": "H1"}, ["unknown_alias"],
     "invalid"),
    ({"evidence": "E1", "relation": "supports", "hypothesis": "H5"}, ["unknown_alias"],
     "invalid"),
    ({"evidence": "E2", "relation": "causes", "hypothesis": "H1"}, ["bad_relation"], "invalid"),
    ({"evidence": "E1", "relation": "contradicts", "hypothesis": "H1"}, ["duplicate"],
     "duplicate"),
])
def test_invalid_links(item, expected, validation):
    [draft], _ = review({"kind": "link", **item})
    assert codes(draft) == expected and draft.validation == validation


def test_same_link_twice_in_one_answer():
    item = {"kind": "link", "evidence": "E2", "relation": "supports", "hypothesis": "H2"}
    first, second = review(item, item)[0]
    assert (first.validation, second.validation) == ("valid", "duplicate")


# --- all kinds -------------------------------------------------------------------------------


@pytest.mark.parametrize("status", ["open", "resolved", "unresolved"])
def test_only_an_investigating_incident_takes_proposals(status):
    state = IncidentState(status=status, hypotheses=STATE.hypotheses)
    for item in ({"kind": "hypothesis", "statement": "Docker loads the CPU"},
                 {"kind": "check", "tool": "get_cpu_usage"},
                 {"kind": "link", "evidence": "E2", "relation": "supports", "hypothesis": "H1"}):
        [draft], _ = review(item, state=state)
        assert codes(draft) == ["incident_not_active"]


def test_more_than_three_are_rejected_as_too_many():
    items = [{"kind": "check", "tool": "get_cpu_usage"} for _ in range(MAX_PROPOSALS + 1)]
    drafts, _ = review(*items)
    assert [d.validation for d in drafts] == ["valid"] * MAX_PROPOSALS + ["invalid"]
    assert codes(drafts[-1]) == ["too_many"]


def test_items_without_a_known_kind_are_dropped():
    drafts, dropped = review("text", {"kind": "action", "tool": "kill"}, {"tool": "x"})
    assert drafts == [] and [item["code"] for item in dropped] == ["bad_kind"] * 3


def test_revalidation_of_a_stored_payload_sees_a_new_link():
    payload = {"evidence_id": E2, "relation": "supports", "hypothesis_id": H1}
    assert validate_payload("link", dict(payload), STATE) == []
    later = IncidentState(status="investigating", hypotheses=STATE.hypotheses,
                          live_links=frozenset({(E2, H1)}))
    assert [e["code"] for e in validate_payload("link", dict(payload), later)] == ["duplicate"]
    gone = IncidentState(status="investigating", hypotheses=STATE.hypotheses[1:])
    assert [e["code"] for e in validate_payload("link", dict(payload), gone)] == \
        ["unknown_alias"]


def test_schema_requires_the_fields_of_each_kind():
    variants = RESPONSE_SCHEMA["properties"]["proposals"]["items"]["anyOf"]
    required = {v["properties"]["kind"]["enum"][0]: set(v["required"]) for v in variants}
    assert required == {
        "hypothesis": {"kind", "statement_en", "statement_uk", "claim", "based_on", "rationale"},
        "check": {"kind", "tool", "parameters", "hypothesis", "based_on", "rationale"},
        "link": {"kind", "evidence", "relation", "hypothesis", "based_on", "rationale"},
    }


def test_runtime_schema_limits_the_tool_to_read_tools():
    from app.memory.proposals import response_schema

    schema = response_schema(["list_top_processes", "get_cpu_usage"])
    [check] = [v for v in schema["properties"]["proposals"]["items"]["anyOf"]
               if v["properties"]["kind"]["enum"] == ["check"]]
    assert check["properties"]["tool"] == {"type": "string",
                                           "enum": ["get_cpu_usage", "list_top_processes"]}
    assert "enum" not in str(RESPONSE_SCHEMA["properties"]["proposals"]["items"]["anyOf"][1]
                             ["properties"]["tool"])  # the base schema is not changed


# --- M5b: statement_en and based_on ----------------------------------------------------------------


def test_schema_puts_english_before_ukrainian_and_says_so():
    [hypothesis] = [v for v in RESPONSE_SCHEMA["properties"]["proposals"]["items"]["anyOf"]
                    if v["properties"]["kind"]["enum"] == ["hypothesis"]]
    fields = list(hypothesis["properties"])
    assert fields.index("statement_en") < fields.index("statement_uk")
    assert "statement" not in fields
    assert hypothesis["properties"]["statement_en"]["description"] == \
        "English only; Cyrillic is rejected"


def test_statement_en_becomes_the_payload_statement():
    [draft], _ = review({"kind": "hypothesis", "statement_en": "Docker loads the CPU",
                         "statement_uk": "Docker навантажує CPU", "claim": None})
    assert draft.validation == "valid"
    assert draft.payload["statement"] == "Docker loads the CPU"
    assert "statement_en" not in draft.payload
    [ukrainian], _ = review({"kind": "hypothesis", "statement_en": "Docker навантажує CPU"})
    assert codes(ukrainian) == ["not_english"]


O1, A1 = "obs_" + "1" * 32, "act_" + "1" * 32


def test_based_on_keeps_known_aliases_as_ids_and_warns_about_the_rest():
    mapping = AliasMap({"O1": O1, "H1": H1, "H2": H2, "E1": E1, "E2": E2, "A1": A1})
    [draft], _ = review({"kind": "check", "tool": "get_cpu_usage",
                         "based_on": ["O1", "e1", "O7", "X", "O1", 5]}, aliases=mapping)
    assert draft.validation == "valid" and draft.errors == []  # warnings never reject
    assert draft.payload["based_on"] == [O1, E1]
    assert draft.warnings == [{"code": "unknown_based_on", "level": "warning",
                               "message": "dropped unknown based_on: O7, X, 5"}]


def test_empty_or_missing_based_on():
    [empty], _ = review({"kind": "check", "tool": "get_cpu_usage", "based_on": []})
    assert empty.payload["based_on"] == [] and empty.warnings == []
    [missing], _ = review({"kind": "check", "tool": "get_cpu_usage"})
    assert "based_on" not in missing.payload
