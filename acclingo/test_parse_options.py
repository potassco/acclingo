import pytest

from acclingo import extract_configs, parse_options


def test_defaults_are_appended_without_corrupting_accumulated_configs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(extract_configs, "get_file_paths", lambda *_args: [])

    output = extract_configs.parse_options_from_folder(
        "unused",
        add_defaults=True,
        hydra=False,
    )

    assert "tweety ; --eq=3" in output
    assert "Heuristic-Domain ; --heuristic=Domain" in output


def test_flag():
    options = ["@0:F:backprop=yes"]

    assert parse_options.parse_options(options).strip() == "--backprop"


def test_skip():
    options = ["@0:F:backprop=yes", "@1:S:deletion=yes", "@1:S:Geo:aryrestarts=2"]

    assert parse_options.parse_options(options).strip() == "--backprop"


def test_argument():
    options = ["@0:backprop=yes", "@1:deletion=yes", "@1:aryrestarts=2"]

    assert (
        parse_options.parse_options(options).strip()
        == "--backprop=yes --deletion=yes --aryrestarts=2"
    )


def test_multiple_arguments():
    options = ["@0:1:backprop=yes", "@0:2:backprop=no", "@0:3:backprop=heh"]

    assert parse_options.parse_options(options).strip() == "--backprop=yes,no,heh"


def test_multiple_arguments_with_syntactic_sugar():
    options = [
        "@0:1:backprop=yes",
        "@0:2:sugar:backprop=no",
        "@0:4:somemoresugar:backprop=heh",
    ]

    assert parse_options.parse_options(options).strip() == "--backprop=yes,no,heh"


def test_special_no_arguments():
    options = ["@0:no:eq=0", "@1:No:contraction=no"]

    assert parse_options.parse_options(options).strip() == "--eq=0 --no-contraction"


def test_special_cases():
    options = ["@0:No:vsids-progress=no"]

    assert parse_options.parse_options(options).strip() == "--vsids-progress=no"
