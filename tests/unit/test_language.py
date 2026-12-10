from __future__ import annotations

import pytest

from src.schemas.models import LanguageCode
from src.utils.language import detect_language, expand_fts_query, normalize_aliases

EXAMPLES_QUESTIONS: list[tuple[str, LanguageCode]] = [
    (
        "Where in Lime Connect can I set a chat to close automatically if there is no "
        "response within 10 minutes?",
        LanguageCode.EN,
    ),
    (
        "Ich möchte die Texte ändern, die unsere Kunden im Chat angezeigt bekommen, "
        "wenn wir nicht da sind. Wo kann ich das machen?",
        LanguageCode.DE,
    ),
    (
        "How can I test my website widget without putting it on my homepage?",
        LanguageCode.EN,
    ),
    (
        'What does the "NEW" status mean in the conversations in Lime Connect\'s Message Center?',
        LanguageCode.EN,
    ),
    (
        "Gibt es Video-Tutorials zu Lime Connect?",
        LanguageCode.DE,
    ),
    (
        "Wie groß dürfen Video- und PDF-Anhänge in einem WhatsApp-Newsletter "
        "(WhatsApp-Vorlage) maximal sein? Und gilt für Bilder wirklich ein Limit von 5 MB?",
        LanguageCode.DE,
    ),
    (
        "How big can files be that my customers send me in the chat? Is there a limit "
        "on how long voice messages can be?",
        LanguageCode.EN,
    ),
    (
        "what are the password rules for my team?",
        LanguageCode.EN,
    ),
    (
        "Can I cc a colleague when I answer a customer in the email channel?",
        LanguageCode.EN,
    ),
    (
        "I sent a WhatsApp message to the wrong customer, can I delete it?",
        LanguageCode.EN,
    ),
]


@pytest.mark.parametrize(("question", "expected"), EXAMPLES_QUESTIONS)
def test_detect_language_english_and_german(question: str, expected: LanguageCode) -> None:
    """Detect EN vs DE accurately across all 10 official examples.md questions."""
    assert detect_language(question) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", LanguageCode.EN),
        ("   ", LanguageCode.EN),
        ("Hi", LanguageCode.EN),
        ("Password?", LanguageCode.EN),
        ("Hallo!", LanguageCode.DE),
        ("Servus!", LanguageCode.DE),
        ("Moin!", LanguageCode.DE),
        ("Passwort?", LanguageCode.DE),
        ("Datenschutzerklärung", LanguageCode.DE),
        ("Über uns", LanguageCode.DE),
    ],
)
def test_detect_language_short_edge_cases(text: str, expected: LanguageCode) -> None:
    """Handle blank strings, single words, and German umlauts deterministically."""
    assert detect_language(text) == expected


def test_userlike_alias_normalization_and_fts_expansion() -> None:
    """Normalize legacy 'Userlike' brand mentions and build safe FTS5 queries."""
    assert normalize_aliases("How do I test my Userlike widget?") == (
        "How do I test my Lime Connect widget?"
    )
    assert normalize_aliases("USERLIKE und userlike") == "Lime Connect und Lime Connect"
    assert normalize_aliases("userlikeness stays intact") == "userlikeness stays intact"

    fts_from_userlike = expand_fts_query("Userlike widget timeout")
    assert fts_from_userlike == '"widget" OR "timeout"'

    fts_from_lime = expand_fts_query("Lime Connect password rules")
    assert fts_from_lime == '"password" OR "rules"'

    assert expand_fts_query("What is Userlike?") == '("userlike" OR ("lime" AND "connect"))'
    assert expand_fts_query("About Lime Connect") == '("userlike" OR ("lime" AND "connect"))'
    assert expand_fts_query("What is the timeout?") == '"timeout"'
    assert expand_fts_query("What is it?") == '"what" OR "is" OR "it"'
    assert expand_fts_query("   ?! ") == ""
