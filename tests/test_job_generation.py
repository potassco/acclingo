from pathlib import Path

import pytest

from acclingo.cli import main


def test_generate_jobs_records_normalized_training_list(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    instance = tmp_path / "training data" / "one.lp"
    instance.parent.mkdir()
    instance.write_text("instance", encoding="utf-8")
    source_list = tmp_path / "source list.txt"
    source_content = "# training instances\ntraining data/one.lp\n\n"
    source_list.write_text(source_content, encoding="utf-8")
    config = tmp_path / "base.yaml"
    config.write_text("scenario:\n  seed: 8\n", encoding="utf-8")
    output = tmp_path / "generated jobs"

    assert (
        main(
            [
                "generate-jobs",
                "--config",
                str(config),
                "--output-dir",
                str(output),
                "--training-list",
                str(source_list),
            ]
        )
        == 0
    )

    assert (output / "training-set-01.txt").read_text(encoding="utf-8") == (
        f"{instance.resolve()}\n"
    )
    assert source_list.read_text(encoding="utf-8") == source_content
    assert instance.read_text(encoding="utf-8") == "instance"


def test_generate_jobs_rejects_duplicate_instances(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    instance = tmp_path / "one.lp"
    instance.touch()
    source_list = tmp_path / "training.txt"
    source_list.write_text("one.lp\n./one.lp\n", encoding="utf-8")
    config = tmp_path / "base.yaml"
    config.write_text("scenario: {}\n", encoding="utf-8")
    output = tmp_path / "generated"

    with pytest.raises(ValueError, match="Duplicate instance"):
        main(
            [
                "generate-jobs",
                "--config",
                str(config),
                "--output-dir",
                str(output),
                "--training-list",
                str(source_list),
            ]
        )

    assert not output.exists()


def test_generate_jobs_samples_pooled_sources_reproducibly(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    first_source = tmp_path / "first source"
    first_source.mkdir()
    instances = []
    for name in ("a.lp", "b.lp"):
        instance = first_source / name
        instance.touch()
        instances.append(instance.resolve())
    for name in ("c.lp", "d.lp"):
        instance = tmp_path / name
        instance.touch()
        instances.append(instance.resolve())
    source_list = tmp_path / "extra.txt"
    source_list.write_text("c.lp\nd.lp\n", encoding="utf-8")
    config = tmp_path / "base.yaml"
    config.write_text("scenario: {}\n", encoding="utf-8")

    def generate(output: Path) -> None:
        assert (
            main(
                [
                    "generate-jobs",
                    "--config",
                    str(config),
                    "--output-dir",
                    str(output),
                    "--instance-dir",
                    str(first_source),
                    "--instance-list",
                    str(source_list),
                    "--suffix",
                    ".lp",
                    "--train-count",
                    "2",
                    "--splits",
                    "2",
                    "--sampling-seed",
                    "77",
                ]
            )
            == 0
        )

    output_one = tmp_path / "generated one"
    output_two = tmp_path / "generated two"
    generate(output_one)
    generate(output_two)

    for split_number in (1, 2):
        training_one = output_one / f"training-set-{split_number:02}.txt"
        training_two = output_two / f"training-set-{split_number:02}.txt"
        test_one = output_one / f"test-set-{split_number:02}.txt"
        test_two = output_two / f"test-set-{split_number:02}.txt"
        training = training_one.read_text(encoding="utf-8").splitlines()
        test = test_one.read_text(encoding="utf-8").splitlines()
        assert training_one.read_text(encoding="utf-8") == training_two.read_text(
            encoding="utf-8"
        )
        assert test_one.read_text(encoding="utf-8") == test_two.read_text(
            encoding="utf-8"
        )
        assert len(training) == 2
        assert len(test) == 2
        assert set(training).isdisjoint(test)
        assert set(training + test) == {str(instance) for instance in instances}


def test_generate_jobs_percentage_rounds_down_and_filters_directory(
    monkeypatch, tmp_path
):
    monkeypatch.chdir(tmp_path)
    source = tmp_path / "instances"
    source.mkdir()
    expected_instances = []
    for name in ("one.lp", "two.lp", "three.lp"):
        instance = source / name
        instance.touch()
        expected_instances.append(str(instance.resolve()))
    (source / "ignored.txt").touch()
    nested = source / "nested"
    nested.mkdir()
    (nested / "also-ignored.lp").touch()
    config = tmp_path / "base.yaml"
    config.write_text("scenario: {}\n", encoding="utf-8")
    output = tmp_path / "generated"

    assert (
        main(
            [
                "generate-jobs",
                "--config",
                str(config),
                "--output-dir",
                str(output),
                "--instance-dir",
                str(source),
                "--suffix",
                ".lp",
                "--train-percent",
                "50",
            ]
        )
        == 0
    )

    training = (output / "training-set-01.txt").read_text(encoding="utf-8").splitlines()
    test = (output / "test-set-01.txt").read_text(encoding="utf-8").splitlines()
    assert len(training) == 1
    assert len(test) == 2
    assert set(training + test) == set(expected_instances)


def test_generate_jobs_all_instances_uses_nonrecursive_filtered_entries(
    monkeypatch, tmp_path
):
    monkeypatch.chdir(tmp_path)
    source = tmp_path / "instances"
    source.mkdir()
    instance = source / "one.lp"
    instance.touch()
    (source / "ignored.txt").touch()
    nested = source / "nested"
    nested.mkdir()
    (nested / "also-ignored.lp").touch()
    config = tmp_path / "base.yaml"
    config.write_text("scenario: {}\n", encoding="utf-8")
    output = tmp_path / "generated"

    assert (
        main(
            [
                "generate-jobs",
                "--config",
                str(config),
                "--output-dir",
                str(output),
                "--instance-dir",
                str(source),
                "--suffix",
                ".lp",
                "--all-instances",
            ]
        )
        == 0
    )

    assert (output / "training-set-01.txt").read_text(encoding="utf-8") == (
        f"{instance.resolve()}\n"
    )
    assert not (output / "test-set-01.txt").exists()


def test_generate_jobs_rejects_overlapping_paired_lists(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    instance = tmp_path / "one.lp"
    instance.touch()
    training_list = tmp_path / "training.txt"
    test_list = tmp_path / "test.txt"
    training_list.write_text("one.lp\n", encoding="utf-8")
    test_list.write_text("./one.lp\n", encoding="utf-8")
    config = tmp_path / "base.yaml"
    config.write_text("scenario: {}\n", encoding="utf-8")
    output = tmp_path / "generated"

    with pytest.raises(ValueError, match="overlap"):
        main(
            [
                "generate-jobs",
                "--config",
                str(config),
                "--output-dir",
                str(output),
                "--training-list",
                str(training_list),
                "--test-list",
                str(test_list),
            ]
        )

    assert not output.exists()


@pytest.mark.parametrize(
    ("option", "value"),
    [
        ("--train-count", "0"),
        ("--train-count", "2"),
        ("--train-percent", "0"),
        ("--train-percent", "100"),
    ],
)
def test_generate_jobs_rejects_invalid_split_boundaries(
    monkeypatch, tmp_path, option, value
):
    monkeypatch.chdir(tmp_path)
    source = tmp_path / "instances"
    source.mkdir()
    (source / "one.lp").touch()
    (source / "two.lp").touch()
    config = tmp_path / "base.yaml"
    config.write_text("scenario: {}\n", encoding="utf-8")
    output = tmp_path / "generated"

    with pytest.raises(ValueError):
        main(
            [
                "generate-jobs",
                "--config",
                str(config),
                "--output-dir",
                str(output),
                "--instance-dir",
                str(source),
                option,
                value,
            ]
        )

    assert not output.exists()


@pytest.mark.parametrize(
    ("option", "value"),
    [
        ("--train-count", "not-an-integer"),
        ("--train-percent", "not-a-number"),
        ("--splits", "not-an-integer"),
        ("--sampling-seed", "not-an-integer"),
    ],
)
def test_generate_jobs_rejects_malformed_numeric_options(option, value):
    with pytest.raises(SystemExit) as exit_info:
        main(["generate-jobs", option, value])

    assert exit_info.value.code == 2


def test_generate_jobs_rejects_missing_instance_before_output(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    source_list = tmp_path / "training.txt"
    source_list.write_text("missing.lp\n", encoding="utf-8")
    config = tmp_path / "base.yaml"
    config.write_text("scenario: {}\n", encoding="utf-8")
    output = tmp_path / "generated"

    with pytest.raises(ValueError, match="Missing instance"):
        main(
            [
                "generate-jobs",
                "--config",
                str(config),
                "--output-dir",
                str(output),
                "--training-list",
                str(source_list),
            ]
        )

    assert not output.exists()


def test_generate_jobs_refuses_existing_output_directory(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    instance = tmp_path / "one.lp"
    instance.touch()
    source_list = tmp_path / "training.txt"
    source_list.write_text("one.lp\n", encoding="utf-8")
    config = tmp_path / "base.yaml"
    config.write_text("scenario: {}\n", encoding="utf-8")
    output = tmp_path / "generated"
    output.mkdir()
    sentinel = output / "keep.txt"
    sentinel.write_text("preserve", encoding="utf-8")

    with pytest.raises(FileExistsError, match="already exists"):
        main(
            [
                "generate-jobs",
                "--config",
                str(config),
                "--output-dir",
                str(output),
                "--training-list",
                str(source_list),
            ]
        )

    assert sentinel.read_text(encoding="utf-8") == "preserve"


def test_generate_jobs_cleans_up_output_after_write_failure(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    source = tmp_path / "instances"
    source.mkdir()
    (source / "one.lp").touch()
    (source / "two.lp").touch()
    config = tmp_path / "base.yaml"
    config.write_text("scenario: {}\n", encoding="utf-8")
    output = tmp_path / "generated"
    original_write_text = Path.write_text

    def fail_test_list(path, data, *args, **kwargs):
        if path == output / "test-set-01.txt":
            raise OSError("simulated write failure")
        return original_write_text(path, data, *args, **kwargs)

    monkeypatch.setattr(Path, "write_text", fail_test_list)

    with pytest.raises(OSError, match="simulated write failure"):
        main(
            [
                "generate-jobs",
                "--config",
                str(config),
                "--output-dir",
                str(output),
                "--instance-dir",
                str(source),
                "--train-count",
                "1",
            ]
        )

    assert not output.exists()
