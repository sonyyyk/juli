"""Colours, shapes and service labels of the Memory Map (reference:
``docs/figures/JULI_case002_memory.png``). Record text (statements, summaries,
reasons) is never translated; only the service labels below are."""

FONT = "DejaVu Sans"

ACTOR_COLOR = {"user": "#7b3f9e", "rule": "#1f6f8b", "llm": "#c46a00"}
GREEN, RED, GREY, DARK = "#2e7d32", "#c62828", "#9a9a9a", "#4a4a4a"
TEAL = ACTOR_COLOR["rule"]

HYPOTHESIS_FILL = {
    "proposed": ("#f2f2f2", "#8a8a8a"),
    "testing": ("#e3eef8", "#3b6ea8"),
    "supported": ("#dff0dc", GREEN),
    "refuted": ("#f5dcdc", RED),
    "inconclusive": ("#f6efdc", "#9a7b2e"),
}
HYPOTHESIS_MARK = {"supported": "✓", "refuted": "✗", "inconclusive": "?", "testing": "…",
                   "proposed": ""}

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
            ("є «підтримує» і немає «спростовує» → ", "supported", GREEN),
            ("є «спростовує» і немає «підтримує» → ", "refuted", RED),
            ("є і те, і те → лишається testing (конфлікт)", "", None),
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
            ("supports and no contradicts → ", "supported", GREEN),
            ("contradicts and no supports → ", "refuted", RED),
            ("both → stays testing (conflict)", "", None),
        ],
        "step": "step {step} of {total}",
    },
}
