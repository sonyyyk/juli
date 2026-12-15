"""The words of the interface in Ukrainian and English (no UI toolkit, no I/O).

``uk.py`` and ``en.py`` hold one flat dictionary each: ``"home.start" -> "Почати
розслідування"``. A tuple value is a plural: (1, 2-4, 5+) in Ukrainian, (1, other) in
English. The two dictionaries always have the same keys and the same ``{parameters}``
(``tests/test_i18n.py``).

A ``Translator`` is passed to the functions that need words; there is no global language,
because a Streamlit fragment reruns without the page's script and several sessions share one
process. Pages get theirs from ``app.ui.lang.current()``. Pure functions take ``tr`` with
the Ukrainian default.

Domain values that the database stores in English go through named groups:
``tr.word("incident_status", "open")`` -> «відкритий». A value without a word (a new tool)
is returned as it is, never hidden.
"""

from app.i18n import en, uk

LANGUAGES = ("uk", "en")
DEFAULT = "uk"
CATALOGS = {"uk": uk.TEXTS, "en": en.TEXTS}


def _form(lang: str, number: int) -> int:
    if lang == "en":
        return 0 if number == 1 else 1
    if number % 10 == 1 and number % 100 != 11:
        return 0
    if 2 <= number % 10 <= 4 and not 12 <= number % 100 <= 14:
        return 1
    return 2


class Translator:
    """The texts of one language; ``tr(key, **parameters)``. An unknown key raises."""

    def __init__(self, lang: str = DEFAULT) -> None:
        if lang not in CATALOGS:
            raise ValueError(f"lang must be one of {', '.join(LANGUAGES)}; got {lang!r}")
        self.lang = lang
        self._texts = CATALOGS[lang]

    def __call__(self, key: str, **parameters) -> str:
        text = self._texts[key]
        return text.format(**parameters) if parameters else text

    def plural(self, key: str, number: int, **parameters) -> str:
        """The form for ``number``; the text may use ``{n}``."""
        return self._texts[key][_form(self.lang, number)].format(n=number, **parameters)

    def word(self, group: str, value: str) -> str:
        """The word of a stored value (a status, a tool); the value itself if unknown."""
        return self._texts.get(f"{group}.{value}", value)


UK = Translator("uk")
EN = Translator("en")


def translator(lang: str) -> Translator:
    return EN if lang == "en" else UK
