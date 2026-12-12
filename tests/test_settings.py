import pytest

from jargon.config import Config
from jargon.settings import AUTO_TYPE, HISTORY, KEYS, PHRASE_MODE, START_AT_LOGIN, Settings


@pytest.fixture
def s():
    applied, login, saved = [], [], {}
    settings = Settings(Config(), applied.append, login.append, saved.update)
    settings.applied, settings.login, settings.saved = applied, login, saved
    return settings


def test_defaults(s):
    assert {key: s.is_on(key) for key in KEYS} == {
        AUTO_TYPE: False,
        PHRASE_MODE: False,
        HISTORY: False,
        START_AT_LOGIN: False,  # only once ticked in the menu
    }


def test_auto_type_applies_and_saves(s):
    s.flip(AUTO_TYPE)
    assert s.is_on(AUTO_TYPE)
    assert s.applied[-1].output == "type"
    assert s.saved == {"output": "type"}
    s.flip(AUTO_TYPE)
    assert s.saved == {"output": "clipboard"}


def test_phrase_mode_needs_auto_type(s):
    assert not s.is_available(PHRASE_MODE)
    s.flip(PHRASE_MODE)
    assert (s.applied, s.saved) == ([], {})
    s.flip(AUTO_TYPE)
    assert s.is_available(PHRASE_MODE)
    s.flip(PHRASE_MODE)
    assert s.is_on(PHRASE_MODE)
    assert s.applied[-1].types_phrases


def test_phrase_mode_pauses_with_auto_type_and_comes_back(s):
    s.flip(AUTO_TYPE)
    s.flip(PHRASE_MODE)
    s.flip(AUTO_TYPE)
    assert not s.is_on(PHRASE_MODE)
    assert not s.applied[-1].types_phrases
    s.flip(AUTO_TYPE)
    assert s.is_on(PHRASE_MODE)


def test_start_at_login(s):
    s.flip(START_AT_LOGIN)
    assert (s.login, s.saved) == ([True], {"start_at_login": True})
    assert s.applied[-1].start_at_login


def test_start_at_login_stays_put_if_the_system_refuses(s):
    def refuse(on):
        raise OSError("no")

    s.set_start_at_login = refuse
    s.flip(START_AT_LOGIN)
    assert not s.is_on(START_AT_LOGIN)
    assert s.saved == {}


def test_history_applies_and_saves(s):
    s.flip(HISTORY)
    assert s.is_on(HISTORY)
    assert s.applied[-1].history is True
    assert s.saved == {"history": True}
