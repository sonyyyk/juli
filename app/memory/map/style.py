"""Colours, shapes and service labels of the Memory Map (reference:
``docs/figures/JULI_case002_memory.png``). Record text (statements, summaries,
reasons) is never translated; only the service labels below are."""

from app import palette

FONT = "DejaVu Sans"

# Colours come from the JULI palette (UI brief); see app/palette.py for the contrast rules.
ACTOR_COLOR = {"user": palette.USER, "rule": palette.RULE, "llm": palette.LLM}  # as text
ACTOR_ITALIC = palette.ACTOR_ITALIC  # actors also set in italics (the third actor)
RULE_LINE = palette.STRUCTURE_LINE
INK, MUTED_TEXT, MUTED_LINE = palette.INK, palette.MUTED_TEXT, palette.MUTED_LINE
DARK = palette.NEUTRAL_LINE  # neutral edges and their words ("tests")
SUPPORTS_LINE, SUPPORTS_TEXT = palette.SUPPORTS_LINE, palette.STATUS_TEXT["supported"]
CONTRADICTS_LINE, CONTRADICTS_TEXT = palette.CONTRADICTS_LINE, palette.STATUS_TEXT["refuted"]
HYPOTHESIS_STYLE = palette.HYPOTHESIS_STYLE
STATUS_TEXT = palette.STATUS_TEXT
FILL = {
    "incident": palette.NODE_FILL, "action": palette.NODE_FILL,
    "tool_result": palette.NODE_FILL, "rules": palette.NODE_FILL,
    "evidence": palette.EVIDENCE_FILL, "observation": palette.OBSERVATION_FILL,
}
OBSERVATION_BORDER = palette.SECONDARY
BACKGROUND = {"board": palette.PAGE, "export": palette.PAPER}

LABELS = {
    "uk": {
        "title": "Пам'ять JULI: «{title}» ({date})",
        "who": "хто зробив крок:",
        "actor": {"user": "ви (user)", "rule": "код JULI (rule)", "llm": "LLM (llm)"},
        "incident": "Інцидент", "observation": "Спостереження", "hypothesis": "Гіпотеза",
        "observation_group": "Спостереження",
        "resource": {"cpu": "CPU", "memory": "пам'ять", "disk": "диск"},
        "action": "Перевірка", "tool_result": "Результат", "evidence": "Доказ",
        "rules": "Правила пам'яті (код)",
        "tool": "інструмент",
        "by": {  # what an actor did to a kind of record
            "incident_open": {"user": "відкрили ви", "rule": "відкрив код", "llm": "відкрила LLM"},
            "incident_close": {"user": "закрили ви", "rule": "закрив код", "llm": "закрила LLM"},
            "incident_both": {"user": "відкрили й закрили ви"},
            "hypothesis": {"user": "додали ви", "rule": "з пам'яті (код)",
                           "llm": "запропонувала LLM"},
            "action_start": {"user": "запустили ви", "rule": "запустив код",
                             "llm": "запропонувала LLM"},
            "action_run": {"user": "виконали ви", "rule": "виконав код", "llm": "виконала LLM"},
            "created": {"user": "додали ви", "rule": "записав код", "llm": "записала LLM"},
            "evidence": {"user": "додали ви", "rule": "створив код", "llm": "створила LLM"},
            "link": {"user": "сказали ви", "rule": "вирішив код", "llm": "припустила LLM"},
        },
        "supports": "підтримує", "contradicts": "спростовує", "tests": "перевіряє",
        "has": "має", "sets_status": "ставить статус",
        "why": "чому", "why_none": "не записано", "withdrawn": "відкликано",
        "rules_lines": [
            ("є «підтримує» і немає «спростовує» → ", "supported"),
            ("є «спростовує» і немає «підтримує» → ", "refuted"),
            ("є і те, і те → лишається testing (конфлікт)", ""),
        ],
        "step": "крок {step} з {total}",
    },
    "en": {
        "title": "JULI memory: “{title}” ({date})",
        "who": "who made the step:",
        "actor": {"user": "you (user)", "rule": "JULI code (rule)", "llm": "LLM (llm)"},
        "incident": "Incident", "observation": "Observation", "hypothesis": "Hypothesis",
        "observation_group": "Observations",
        "resource": {"cpu": "CPU", "memory": "memory", "disk": "disk"},
        "action": "Check", "tool_result": "Result", "evidence": "Evidence",
        "rules": "Memory rules (code)",
        "tool": "tool",
        "by": {
            "incident_open": {"user": "opened by you", "rule": "opened by code",
                              "llm": "opened by the LLM"},
            "incident_close": {"user": "closed by you", "rule": "closed by code",
                               "llm": "closed by the LLM"},
            "incident_both": {"user": "opened and closed by you"},
            "hypothesis": {"user": "added by you", "rule": "from memory (code)",
                           "llm": "proposed by the LLM"},
            "action_start": {"user": "started by you", "rule": "started by code",
                             "llm": "proposed by the LLM"},
            "action_run": {"user": "run by you", "rule": "run by code", "llm": "run by the LLM"},
            "created": {"user": "added by you", "rule": "recorded by code",
                        "llm": "recorded by the LLM"},
            "evidence": {"user": "added by you", "rule": "created by code",
                         "llm": "created by the LLM"},
            "link": {"user": "said by you", "rule": "decided by code", "llm": "assumed by the LLM"},
        },
        "supports": "supports", "contradicts": "contradicts", "tests": "tests",
        "has": "has", "sets_status": "sets the status",
        "why": "why", "why_none": "not recorded", "withdrawn": "withdrawn",
        "rules_lines": [
            ("supports and no contradicts → ", "supported"),
            ("contradicts and no supports → ", "refuted"),
            ("both → stays testing (conflict)", ""),
        ],
        "step": "step {step} of {total}",
    },
}
