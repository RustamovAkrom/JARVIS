import pytest

from tools.release_version import decide


@pytest.mark.parametrize(
    ("project", "tags", "version"),
    [
        ("2.0.0", ["v1.7.0", "v1.8.0"], "2.0.0"),
        ("2.0.0", ["v1.8.0", "v2.0.0"], "2.0.1"),
        ("2.0.0", ["v2.0.9", "v2.0.10", "v2.0.2"], "2.0.11"),
        ("2.1.0", ["v2.0.11", "v3-beta", "nightly"], "2.1.0"),
        ("0.0.1", [], "0.0.1"),
    ],
)
def test_every_change_gets_the_next_number(project, tags, version):
    assert decide(project, tags, []) == (version, True)


def test_the_same_commit_does_not_come_out_twice():
    assert decide("2.0.0", ["v1.8.0", "v2.0.4"], ["v2.0.4"]) == ("2.0.4", False)


def test_only_plain_versions():
    with pytest.raises(ValueError):
        decide("2.0", [], [])
