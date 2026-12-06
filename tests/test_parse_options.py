from acclingo.configspace import parse_configuration_options


def test_flag():
    assert parse_configuration_options({"@0:F:backprop": "yes"}) == ["--backprop"]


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
