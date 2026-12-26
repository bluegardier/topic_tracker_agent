import pytest

from tracker.topics import expand_queries


def test_expand_general_and_edition_terms():
    q = expand_queries(['"The Traitors"'], ["pt", "en"], [("pt", '"The Traitors" Brasil'), ("pt", '"The Traitors"')])
    assert q == [("pt", '"The Traitors"'), ("en", '"The Traitors"'), ("pt", '"The Traitors" Brasil')]


def test_expand_rejects_unknown_edition_and_empty():
    with pytest.raises(ValueError):
        expand_queries(["x"], ["xx"])
    with pytest.raises(ValueError):
        expand_queries([], ["pt"])
