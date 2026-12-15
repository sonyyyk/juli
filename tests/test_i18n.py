"""The dictionaries of the interface: same keys and parameters, every stored value has a
word, every key used in the code exists, and the term is «інцидент»."""

from pathlib import Path
import re
from string import Formatter

import pytest

from app import i18n
from app.memory import models
from app.tools.registry import list_registered_tools

APP = Path(__file__).resolve().parent.parent / "app"
CYRILLIC = re.compile("[А-Яа-яІіЇїЄєҐґ]")


def forms(value):
    return value if isinstance(value, tuple) else (value,)


def parameters(value) -> set[str]:
    return {name for text in forms(value) for _, name, _, _ in Formatter().parse(text) if name}


def test_both_languages_have_the_same_keys_parameters_and_plurals():
    uk, en = i18n.CATALOGS["uk"], i18n.CATALOGS["en"]
    assert set(uk) == set(en)
    for key in uk:
        assert parameters(uk[key]) == parameters(en[key]), key
        assert isinstance(uk[key], tuple) == isinstance(en[key], tuple), key
        if isinstance(uk[key], tuple):
            assert (len(uk[key]), len(en[key])) == (3, 2), key
        assert all(text.strip() for text in forms(uk[key]) + forms(en[key])), key


def test_english_has_no_cyrillic():
    assert [key for key, value in i18n.CATALOGS["en"].items()
            if any(CYRILLIC.search(text) for text in forms(value))] == []


def test_the_term_is_incident_not_case():
    assert [key for key, value in i18n.CATALOGS["uk"].items()
            if any(re.search(r"\bсправ[аиуоі]", text, re.I) for text in forms(value))] == []


@pytest.mark.parametrize("group, values", [
    ("incident_status", models.INCIDENT_STATUSES),
    ("hypothesis_status", models.HYPOTHESIS_STATUSES),
    ("proposal_status", models.PROPOSAL_STATUSES),
    ("proposal_kind", models.PROPOSAL_KINDS),
    ("consistency", models.PROPOSAL_CONSISTENCY),
])
def test_every_stored_value_has_a_word(group, values):
    for lang in i18n.LANGUAGES:
        assert {f"{group}.{value}" for value in values} <= set(i18n.CATALOGS[lang])


def test_every_tool_has_a_name():
    assert {f"tool.{name}" for name in list_registered_tools()} <= set(i18n.CATALOGS["uk"])


def test_incident_statuses_are_masculine():
    assert [i18n.UK.word("incident_status", status) for status in models.INCIDENT_STATUSES] == [
        "відкритий", "розслідується", "розв'язаний", "не розв'язаний"]


def test_plurals_and_unknown_values():
    assert [i18n.UK.plural("memory.tile_incidents", n) for n in (1, 2, 5, 11, 21, 22)] == [
        "інцидент", "інциденти", "інцидентів", "інцидентів", "інцидент", "інциденти"]
    assert [i18n.EN.plural("memory.tile_incidents", n) for n in (1, 2)] == ["incident", "incidents"]
    assert i18n.UK.word("tool", "a_new_tool") == "a_new_tool"
    with pytest.raises(KeyError):
        i18n.UK("no.such.key")
    with pytest.raises(ValueError):
        i18n.Translator("de")


def test_every_key_used_in_the_code_exists():
    used = set()
    for path in APP.rglob("*.py"):
        used |= set(re.findall(r"\btr(?:\.plural)?\(\s*\"([a-z_]+\.[a-z0-9_.]+)\"",
                               path.read_text(encoding="utf-8")))
    assert used and used <= set(i18n.CATALOGS["uk"])
