import os
import subprocess
from pathlib import Path

import pytest
import yaml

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
    default_job = output / "jobs" / "split-01" / "run-01.yaml"
    default_configuration = yaml.safe_load(default_job.read_text(encoding="utf-8"))
    assert default_configuration["scenario"]["seed"] == 8
    assert len(list(default_job.parent.glob("run-*.yaml"))) == 1
    assert source_list.read_text(encoding="utf-8") == source_content
    assert instance.read_text(encoding="utf-8") == "instance"


def test_generate_jobs_uses_multiple_existing_train_test_pairs(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    instances = {
        name: tmp_path / name for name in ("train-a.lp", "test-a.lp", "train-b.lp")
    }
    for name, instance in instances.items():
        instance.write_text(name, encoding="utf-8")
    source_lists = {
        "training-a.txt": "train-a.lp\n",
        "test-a.txt": "test-a.lp\n",
        "training-b.txt": "train-b.lp\n",
    }
    for name, content in source_lists.items():
        (tmp_path / name).write_text(content, encoding="utf-8")
    config = tmp_path / "base.yaml"
    config.write_text("scenario:\n  seed: 8\n", encoding="utf-8")
    output = tmp_path / "generated"

    assert (
        main(
            [
                "generate-jobs",
                "--config",
                str(config),
                "--output-dir",
                str(output),
                "--train-test-set",
                "training-a.txt",
                "test-a.txt",
                "--train-test-set",
                "training-b.txt",
                "--runs",
                "2",
            ]
        )
        == 0
    )

    expected_training_sets = [
        [str(instances["train-a.lp"].resolve())],
        [str(instances["train-b.lp"].resolve())],
    ]
    expected_test_set = [str(instances["test-a.lp"].resolve())]
    assert [
        (output / f"training-set-{set_number:02}.txt")
        .read_text(encoding="utf-8")
        .splitlines()
        for set_number in (1, 2)
    ] == expected_training_sets
    assert (output / "test-set-01.txt").read_text(encoding="utf-8").splitlines() == (
        expected_test_set
    )
    assert not (output / "test-set-02.txt").exists()
    for name, content in source_lists.items():
        assert (tmp_path / name).read_text(encoding="utf-8") == content
    for name, instance in instances.items():
        assert instance.read_text(encoding="utf-8") == name

    output_directories = []
    for set_number in range(1, len(expected_training_sets) + 1):
        run_configs = [
            yaml.safe_load(
                (
                    output
                    / "jobs"
                    / f"split-{set_number:02}"
                    / f"run-{run_number:02}.yaml"
                ).read_text(encoding="utf-8")
            )
            for run_number in (1, 2)
        ]
        assert [config["scenario"]["seed"] for config in run_configs] == [8, 9]
        assert all(
            config["instance-dir"]
            == str((output / f"training-set-{set_number:02}.txt").resolve())
            for config in run_configs
        )
        assert all(
            config["instance-dir"] != str((output / "test-set-01.txt").resolve())
            for config in run_configs
        )
        output_directories.extend(
            config["scenario"]["output_directory"] for config in run_configs
        )
    assert len(set(output_directories)) == 4


@pytest.mark.parametrize(
    ("train_test_arguments", "message"),
    [
        (
            ["--train-test-set", "training.txt", "test.txt", "extra.txt"],
            "accepts a training list and optional test list",
        ),
        (
            ["--train-test-set", "training.txt", "--training-list", "legacy.txt"],
            "Use either --train-test-set",
        ),
    ],
)
def test_generate_jobs_rejects_invalid_train_test_set_options(
    tmp_path, train_test_arguments, message
):
    config = tmp_path / "base.yaml"
    config.write_text("scenario: {}\n", encoding="utf-8")
    output = tmp_path / "generated"

    with pytest.raises(ValueError, match=message):
        main(
            [
                "generate-jobs",
                "--config",
                str(config),
                "--output-dir",
                str(output),
                *train_test_arguments,
            ]
        )

    assert not output.exists()


def test_generate_jobs_validates_each_repeated_train_test_pair(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    for name in ("train-a.lp", "test-a.lp", "shared.lp"):
        (tmp_path / name).touch()
    lists = {
        "training-a.txt": "train-a.lp\n",
        "test-a.txt": "test-a.lp\n",
        "training-b.txt": "shared.lp\n",
        "test-b.txt": "shared.lp\n",
    }
    for name, content in lists.items():
        (tmp_path / name).write_text(content, encoding="utf-8")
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
                "--train-test-set",
                "training-a.txt",
                "test-a.txt",
                "--train-test-set",
                "training-b.txt",
                "test-b.txt",
            ]
        )

    assert not output.exists()


@pytest.mark.parametrize(
    ("base_seed", "run_seed", "expected_seeds"),
    [
        (8, None, [8, 9, 10]),
        (None, None, [12345, 12346]),
        (8, 41, [41, 42]),
    ],
)
def test_generate_jobs_writes_isolated_run_configs(
    monkeypatch, tmp_path, base_seed, run_seed, expected_seeds
):
    monkeypatch.chdir(tmp_path)
    instance = tmp_path / "one.lp"
    instance.touch()
    source_list = tmp_path / "training.txt"
    source_list.write_text("one.lp\n", encoding="utf-8")
    config = tmp_path / "base.yaml"
    base_configuration = {
        "instance-dir": "original-instances",
        "fn-suffix": ".lp",
        "binary": "solver --option",
        "pcs-file": "parameters.pcs",
        "intensifier": "SuccessiveHalving",
        "scenario": {
            "walltime_limit": 99,
            "runtime_cutoff": 7,
            "output_directory": "original-output",
            "objectives": "runtime",
        },
        "tae": {"class": "runtime", "custom": "preserved"},
    }
    if base_seed is not None:
        base_configuration["scenario"]["seed"] = base_seed
    config.write_text(yaml.safe_dump(base_configuration), encoding="utf-8")
    output = tmp_path / "generated"
    arguments = [
        "generate-jobs",
        "--config",
        str(config),
        "--output-dir",
        str(output),
        "--training-list",
        str(source_list),
        "--runs",
        str(len(expected_seeds)),
    ]
    if run_seed is not None:
        arguments.extend(["--run-seed", str(run_seed)])

    assert main(arguments) == 0

    generated_configs = [
        yaml.safe_load(
            (output / "jobs" / "split-01" / f"run-{run_number:02}.yaml").read_text(
                encoding="utf-8"
            )
        )
        for run_number in range(1, len(expected_seeds) + 1)
    ]
    assert [
        configuration["scenario"]["seed"] for configuration in generated_configs
    ] == (expected_seeds)
    assert all(
        configuration["instance-dir"] == str((output / "training-set-01.txt").resolve())
        for configuration in generated_configs
    )
    output_directories = [
        configuration["scenario"]["output_directory"]
        for configuration in generated_configs
    ]
    assert len(set(output_directories)) == len(expected_seeds)
    assert all(Path(path).is_absolute() for path in output_directories)
    submit_commands = (
        (output / "submit_all.sh").read_text(encoding="utf-8").splitlines()
    )
    assert len([line for line in submit_commands if line.startswith("sbatch ")]) == len(
        expected_seeds
    )
    for run_number in range(1, len(expected_seeds) + 1):
        assert (output / "jobs" / "split-01" / f"run-{run_number:02}.pbs").is_file()
    for configuration in generated_configs:
        assert configuration["fn-suffix"] == ".lp"
        assert configuration["binary"] == "solver --option"
        assert configuration["pcs-file"] == "parameters.pcs"
        assert configuration["intensifier"] == "SuccessiveHalving"
        assert configuration["scenario"]["walltime_limit"] == 99
        assert configuration["scenario"]["runtime_cutoff"] == 7
        assert configuration["scenario"]["objectives"] == "runtime"
        assert configuration["tae"] == {"class": "runtime", "custom": "preserved"}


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

    def generate(output: Path, run_seed: int) -> None:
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
                    "--runs",
                    "2",
                    "--run-seed",
                    str(run_seed),
                ]
            )
            == 0
        )

    output_one = tmp_path / "generated one"
    output_two = tmp_path / "generated two"
    generate(output_one, 41)
    generate(output_two, 900)

    output_directories = []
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
        for output, expected_seeds, training_list, test_list in (
            (output_one, [41, 42], training_one, test_one),
            (output_two, [900, 901], training_two, test_two),
        ):
            run_configs = [
                yaml.safe_load(
                    (
                        output
                        / "jobs"
                        / f"split-{split_number:02}"
                        / f"run-{run_number:02}.yaml"
                    ).read_text(encoding="utf-8")
                )
                for run_number in (1, 2)
            ]
            assert [config["scenario"]["seed"] for config in run_configs] == (
                expected_seeds
            )
            assert all(
                config["instance-dir"] == str(training_list.resolve())
                for config in run_configs
            )
            assert all(
                config["instance-dir"] != str(test_list.resolve())
                for config in run_configs
            )
            output_directories.extend(
                config["scenario"]["output_directory"] for config in run_configs
            )
    assert len(set(output_directories)) == 8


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
    instance.write_text("directory instance", encoding="utf-8")
    (source / "ignored.txt").touch()
    nested = source / "nested"
    nested.mkdir()
    (nested / "also-ignored.lp").touch()
    directory_with_instance_suffix = source / "directory.lp"
    directory_with_instance_suffix.mkdir()
    (directory_with_instance_suffix / "inside.lp").touch()
    list_instance = tmp_path / "listed.lp"
    list_instance.write_text("listed instance", encoding="utf-8")
    source_list = tmp_path / "source.txt"
    source_list_content = "listed.lp\n"
    source_list.write_text(source_list_content, encoding="utf-8")
    config = tmp_path / "base.yaml"
    config.write_text("scenario:\n  seed: 17\n", encoding="utf-8")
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
                "--instance-list",
                str(source_list),
                "--suffix",
                ".lp",
                "--all-instances",
                "--runs",
                "2",
            ]
        )
        == 0
    )

    assert (output / "training-set-01.txt").read_text(encoding="utf-8") == (
        f"{instance.resolve()}\n{list_instance.resolve()}\n"
    )
    assert not (output / "test-set-01.txt").exists()
    assert source_list.read_text(encoding="utf-8") == source_list_content
    assert instance.read_text(encoding="utf-8") == "directory instance"
    assert list_instance.read_text(encoding="utf-8") == "listed instance"

    run_configs = [
        yaml.safe_load(
            (output / "jobs" / "split-01" / f"run-{run_number:02}.yaml").read_text(
                encoding="utf-8"
            )
        )
        for run_number in (1, 2)
    ]
    assert [config["scenario"]["seed"] for config in run_configs] == [17, 18]
    assert all(
        config["instance-dir"] == str((output / "training-set-01.txt").resolve())
        for config in run_configs
    )
    assert len({config["scenario"]["output_directory"] for config in run_configs}) == 2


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


def test_generate_jobs_rejects_nonpositive_run_count(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    instance = tmp_path / "one.lp"
    instance.touch()
    source_list = tmp_path / "training.txt"
    source_list.write_text("one.lp\n", encoding="utf-8")
    config = tmp_path / "base.yaml"
    config.write_text("scenario: {}\n", encoding="utf-8")
    output = tmp_path / "generated"

    with pytest.raises(ValueError, match="--runs must be greater than zero"):
        main(
            [
                "generate-jobs",
                "--config",
                str(config),
                "--output-dir",
                str(output),
                "--training-list",
                str(source_list),
                "--runs",
                "0",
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


def test_generate_jobs_scripts_run_from_original_directory_and_submit_on_request(
    monkeypatch, tmp_path
):
    working_directory = tmp_path / "work directory"
    working_directory.mkdir()
    monkeypatch.chdir(working_directory)
    instance = working_directory / "one.lp"
    instance.touch()
    source_list = working_directory / "training list.txt"
    source_list.write_text("one.lp\n", encoding="utf-8")
    config = working_directory / "base config.yaml"
    config.write_text("scenario: {}\n", encoding="utf-8")
    output = working_directory / "generated jobs"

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

    job_script = output / "jobs" / "split-01" / "run-01.pbs"
    submit_script = output / "submit_all.sh"
    script_text = job_script.read_text(encoding="utf-8")
    assert "set -euo pipefail" in script_text
    assert f"--output='{output}/logs/split-01/run-01.out'" in script_text
    assert f"--error='{output}/logs/split-01/run-01.err'" in script_text
    assert script_text.count("#SBATCH --output=") == 1
    assert script_text.count("#SBATCH --error=") == 1
    assert not submit_script.read_text(encoding="utf-8").startswith("sbatch ")

    stub_directory = working_directory / "stub commands"
    stub_directory.mkdir()
    acclingo_capture = working_directory / "acclingo arguments.txt"
    acclingo_stub = stub_directory / "acclingo"
    acclingo_stub.write_text(
        '#!/usr/bin/env bash\nprintf \'%s\\n\' "$PWD" "$@" > "$ACCLINGO_CAPTURE"\n',
        encoding="utf-8",
    )
    acclingo_stub.chmod(0o755)
    sbatch_capture = working_directory / "sbatch arguments.txt"
    sbatch_stub = stub_directory / "sbatch"
    sbatch_stub.write_text(
        '#!/usr/bin/env bash\nprintf \'%s\\n\' "$@" >> "$SBATCH_CAPTURE"\n',
        encoding="utf-8",
    )
    sbatch_stub.chmod(0o755)
    environment = os.environ.copy()
    environment["PATH"] = f"{stub_directory}{os.pathsep}{environment['PATH']}"
    environment["ACCLINGO_CAPTURE"] = str(acclingo_capture)
    environment["SBATCH_CAPTURE"] = str(sbatch_capture)
    elsewhere = working_directory / "elsewhere"
    elsewhere.mkdir()

    subprocess.run(
        ["bash", str(job_script)],
        cwd=elsewhere,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )

    assert acclingo_capture.read_text(encoding="utf-8").splitlines() == [
        str(working_directory),
        "--config",
        str((output / "jobs" / "split-01" / "run-01.yaml").resolve()),
    ]
    assert not sbatch_capture.exists()

    subprocess.run(
        ["bash", str(submit_script)],
        cwd=elsewhere,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )
    assert sbatch_capture.read_text(encoding="utf-8").splitlines() == [
        str(job_script.resolve())
    ]


def test_generate_jobs_preserves_and_executes_custom_template(monkeypatch, tmp_path):
    working_directory = tmp_path / "work directory"
    working_directory.mkdir()
    monkeypatch.chdir(working_directory)
    instance = working_directory / "one.lp"
    instance.touch()
    source_list = working_directory / "training.txt"
    source_list.write_text("one.lp\n", encoding="utf-8")
    config = working_directory / "base.yaml"
    config.write_text("scenario: {}\n", encoding="utf-8")
    template = working_directory / "site template.sh"
    template.write_text(
        "#!/usr/bin/env bash\n#SBATCH --partition=short\n"
        "{{ACCLINGO_COMMAND}}\n# site footer\n",
        encoding="utf-8",
    )
    output = working_directory / "generated jobs"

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
                "--template",
                str(template),
            ]
        )
        == 0
    )

    script = (output / "jobs" / "split-01" / "run-01.pbs").read_text(encoding="utf-8")
    assert "#SBATCH --partition=short" in script
    assert "# site footer" in script
    assert "cd -- " in script
    assert "acclingo --config " in script
    assert "{{ACCLINGO_COMMAND}}" not in script

    stub_directory = working_directory / "stub commands"
    stub_directory.mkdir()
    acclingo_capture = working_directory / "acclingo arguments.txt"
    acclingo_stub = stub_directory / "acclingo"
    acclingo_stub.write_text(
        '#!/usr/bin/env bash\nprintf \'%s\\n\' "$PWD" "$@" > "$ACCLINGO_CAPTURE"\n',
        encoding="utf-8",
    )
    acclingo_stub.chmod(0o755)
    environment = os.environ.copy()
    environment["PATH"] = f"{stub_directory}{os.pathsep}{environment['PATH']}"
    environment["ACCLINGO_CAPTURE"] = str(acclingo_capture)
    elsewhere = working_directory / "elsewhere"
    elsewhere.mkdir()

    subprocess.run(
        ["bash", str((output / "jobs" / "split-01" / "run-01.pbs").resolve())],
        cwd=elsewhere,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
    )

    assert acclingo_capture.read_text(encoding="utf-8").splitlines() == [
        str(working_directory),
        "--config",
        str((output / "jobs" / "split-01" / "run-01.yaml").resolve()),
    ]


@pytest.mark.parametrize(
    "template_contents",
    ["#!/usr/bin/env bash\n", "{{ACCLINGO_COMMAND}}\n{{ACCLINGO_COMMAND}}\n"],
)
def test_generate_jobs_rejects_malformed_template_before_output(
    monkeypatch, tmp_path, template_contents
):
    monkeypatch.chdir(tmp_path)
    instance = tmp_path / "one.lp"
    instance.touch()
    source_list = tmp_path / "training.txt"
    source_list.write_text("one.lp\n", encoding="utf-8")
    config = tmp_path / "base.yaml"
    config.write_text("scenario: {}\n", encoding="utf-8")
    template = tmp_path / "site template.sh"
    template.write_text(template_contents, encoding="utf-8")
    output = tmp_path / "generated"

    with pytest.raises(ValueError, match="exactly one"):
        main(
            [
                "generate-jobs",
                "--config",
                str(config),
                "--output-dir",
                str(output),
                "--training-list",
                str(source_list),
                "--template",
                str(template),
            ]
        )

    assert not output.exists()
