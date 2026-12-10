"""Unit tests of parsing the text of the credentials file and the CLI config file."""

from pragma_sdk.config import parse_credentials_token, parse_current_context


def test_credentials_entry_naming_context_gives_token():
    """The entry naming the context gives its token, past comments, blank lines, other contexts and non-entries."""
    credentials = "# Pragmatiks tokens\n\ndefault = token-1\nnot an entry\n  staging = c3RhZ2luZw==  \n"

    assert parse_credentials_token(credentials, "staging") == "c3RhZ2luZw=="


def test_credentials_without_context_entry_give_no_token():
    """Credentials without an entry naming the context give no token."""
    assert parse_credentials_token("default = token-1\n", "staging") is None


def test_config_text_names_current_context():
    """The current context is what the config's mapping sets, and none when the text sets none."""
    assert {
        config_text: parse_current_context(config_text)
        for config_text in ("current_context: staging\n", "theme: dark\n", "")
    } == {
        "current_context: staging\n": "staging",
        "theme: dark\n": None,
        "": None,
    }


def test_malformed_config_text_has_no_current_context():
    """Config text that is not valid YAML sets no current context."""
    assert parse_current_context("current_context: [staging\n") is None
