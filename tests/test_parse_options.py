import pytest

from acclingo.configspace import parse_configuration_options


def test_flag():
    assert parse_configuration_options({"@0:F:backprop": "yes"}) == ["--backprop"]


@pytest.mark.parametrize(
    ("marker", "value", "expected"),
    [
        ("B", True, ["--feature"]),
        ("B", False, []),
        ("N", True, ["--feature"]),
        ("N", False, ["--no-feature"]),
    ],
)
def test_boolean_flag_types(marker, value, expected):
    assert parse_configuration_options({f"@0:{marker}:feature": value}) == expected


def test_boolean_and_literal_categorical_values():
    assert parse_configuration_options({"@0:boolean": False, "@0:literal": "no"}) == [
        "--boolean=false",
        "--literal=no",
    ]


def test_argument():
    assert parse_configuration_options({"@0:backprop": "yes"}) == ["--backprop=yes"]


def test_multiple_arguments():
    assert parse_configuration_options(
        {
            "@0:1:backprop": "yes",
            "@0:2:backprop": "no",
            "@0:3:backprop": "heh",
        }
    ) == ["--backprop=yes,no,heh"]
