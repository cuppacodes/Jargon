import pytest

from jargon.vocabulary import EXAMPLE, load, parse

V = parse(
    """
    # my words
    Kubernetes
    Anthropic
    Supabase
    PostgreSQL
    Jargon
    cube cuddle -> kubectl
    jay son -> JSON
    """
)


def test_parse():
    assert V.words == ["Kubernetes", "Anthropic", "Supabase", "PostgreSQL", "Jargon"]
    assert V.pairs == {"cube cuddle": "kubectl", "jay son": "JSON"}
    assert parse(EXAMPLE).words == [] and parse(EXAMPLE).pairs == {}  # all commented out


def test_missing_file_is_empty(tmp_path):
    assert load(tmp_path / "nope.txt").apply("left alone") == "left alone"


@pytest.mark.parametrize(
    ("said", "fixed"),
    [
        ("Run cube cuddle get pods.", "Run kubectl get pods."),
        ("Send it as Jay Son, please", "Send it as JSON, please"),
        ("We deploy on kubernetis now.", "We deploy on Kubernetes now."),
        ("I work at anthropic.", "I work at Anthropic."),
        ("Store it in super base.", "Store it in Supabase."),
        ("It runs on postgres QL", "It runs on PostgreSQL"),
        ("Try jargon, it's offline.", "Try Jargon, it's offline."),
    ],
)
def test_fixes(said, fixed):
    assert V.apply(said) == fixed


@pytest.mark.parametrize(
    "text",
    [
        "The government governs.",  # near "Kubernetes"? No.
        "There is a cuddle and a cube.",  # parts of a pair alone stay
        "Jason said hello.",  # a name, not "jay son"
        "I want to support this.",  # "support" isn't "Supabase"
        "We need a super based approach.",
        "Anthropology is a field.",  # close-ish to "Anthropic", but a different word
        "Post it to the group.",
        "Turn the page.",
    ],
)
def test_correct_text_is_left_alone(text):
    assert V.apply(text) == text


def test_common_words_are_never_replaced():
    v = parse("Thera\nWhen")  # look like "there" and "when"
    assert v.apply("there and then, when") == "there and then, when"
