import pytest

from jargon import styles
from jargon.styles import DEFAULT, EXAMPLE, Style, load, without_fillers


@pytest.mark.parametrize(
    ("said", "clean"),
    [
        ("Um, so we ship it today.", "So we ship it today."),
        ("We ship it, uh, today.", "We ship it, today."),
        ("We, um, ship it.", "We, ship it."),
        ("Erm we ship it. Uh, today.", "We ship it. Today."),
        ("You know, it works.", "It works."),
        ("It works, you know, mostly.", "It works, mostly."),
        ("I know you know the answer.", "I know you know the answer."),  # not a filler here
        ("The umbrella and the erratic hummingbird.", "The umbrella and the erratic hummingbird."),
        ("Hmm.", ""),
    ],
)
def test_remove_fillers(said, clean):
    assert without_fillers(said) == clean


def test_rules_and_their_order():
    style = Style(
        remove_fillers=True,
        capitalise=True,
        full_stop=True,
        bullets=True,
        replace={"gonna": "going to"},
    )
    said = "um, we're gonna ship it. then we test it"
    assert style.apply(said) == "- We're going to ship it.\n- Then we test it."
    assert Style(lowercase=True, capitalise=True).apply("HELLO THERE. BYE") == "Hello there. Bye"
    assert Style(full_stop=True).apply("Done!") == "Done!"
    assert Style(full_stop=True).apply("Done,") == "Done."
    assert Style().apply("left alone") == "left alone"


def test_example_file_is_valid_and_plain(tmp_path):
    path = tmp_path / "styles.toml"
    path.write_text(EXAMPLE)
    loaded = load(path)
    assert loaded.problem == ""
    assert loaded.get(DEFAULT) == Style()


def test_styles_and_hotkeys(tmp_path):
    path = tmp_path / "styles.toml"
    path.write_text(
        """
        [default]
        remove_fillers = true
        instruction = "Use British spelling."

        [email]
        hotkey = "ctrl+alt+e"
        full_stop = true

        [bullets]
        hotkey = "<ctrl>+<alt>+b"
        bullets = true

        [formal]
        hotkey = "double ctrl+alt+j"
        """
    )
    loaded = load(path, taken=("<ctrl>+<alt>+j",))
    assert loaded.problem == ""
    assert loaded.get(DEFAULT).remove_fillers and loaded.get(DEFAULT).instruction
    assert loaded.hotkeys() == {
        "<ctrl>+<alt>+e": "email",
        "<ctrl>+<alt>+b": "bullets",
        "double <ctrl>+<alt>+j": "formal",  # the dictate keys, tapped twice
    }
    assert loaded.get("gone") == loaded.get(DEFAULT)  # a style removed since: the default


@pytest.mark.parametrize(
    ("toml", "problem"),
    [
        ("[email]\nshout = true", "unknown setting 'shout'"),
        ("[email]\nbullets = 'yes'", "bullets must be true or false"),
        ("[email]\nhotkey = 'ctrl+alt+j'", "already used"),
        ("[a]\nhotkey = 'ctrl+alt+e'\n[b]\nhotkey = 'ctrl+alt+e'", "already used"),
        ("[email]\nhotkey = 'hyper+e'", "Unknown modifier"),
        ("[default]\nhotkey = 'ctrl+alt+d'", "dictate hotkey"),
        ('["Email Style"]\nbullets = true', "style names"),
        ("[email\nbullets = true", "styles.toml"),
        ("[email]\nreplace = 'x'", "replace must"),
        ("[email]\nreplace = { gonna = 1 }", "replace must"),
        ("[email]\ninstruction = 3", "instruction must be text"),
        ("[email]\ntranslate = { fr = 1 }", "translate must be one of"),
        ("[email]\nhotkey = 5", "[email] hotkey:"),
    ],
)
def test_mistakes_are_explained_and_give_plain_text(tmp_path, toml, problem):
    path = tmp_path / "styles.toml"
    path.write_text(toml)
    loaded = load(path, taken=("<ctrl>+<alt>+j",))
    assert problem in loaded.problem
    assert loaded.get("email") == Style() and loaded.hotkeys() == {}


def test_no_file_is_plain(tmp_path):
    assert load(tmp_path / "none.toml") == styles.Styles()


def test_translate_takes_a_known_language(tmp_path):
    path = tmp_path / "styles.toml"
    path.write_text("[french]\ntranslate = 'fr'\n")
    assert load(path).get("french").translate == "fr"
    path.write_text("[klingon]\ntranslate = 'tlh'\n")
    assert "translate must be one of" in load(path).problem
