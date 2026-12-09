import argparse
import math
import random
import shlex
import shutil
from importlib.resources import files
from pathlib import Path
from typing import Any

import yaml


def add_job_generation_arguments(parser: argparse.ArgumentParser) -> None:
    parser.description = "Prepare normalized instance lists for generated jobs."
    parser.add_argument("--config", required=True, help="Base YAML configuration")
    parser.add_argument("--output-dir", help="New output directory")
    parser.add_argument("--training-list", help="Existing training instance list")
    parser.add_argument("--test-list", help="Optional paired test instance list")
    parser.add_argument(
        "--train-test-set",
        action="append",
        nargs="+",
        metavar="PATH",
        default=[],
        help="Training list and optional paired test list; may be repeated",
    )
    parser.add_argument(
        "--instance-dir", action="append", default=[], help="Instance directory"
    )
    parser.add_argument(
        "--instance-list", action="append", default=[], help="Instance list source"
    )
    parser.add_argument("--suffix", default=".*", help="Directory entry suffix")
    parser.add_argument(
        "--all-instances", action="store_true", help="Use every source instance"
    )
    parser.add_argument(
        "--train-count", type=int, help="Instances in each training set"
    )
    parser.add_argument(
        "--train-percent", type=float, help="Training percentage from 0 to 100"
    )
    parser.add_argument("--splits", type=int, default=1, help="Number of sampled sets")
    parser.add_argument(
        "--sampling-seed", type=int, default=12345, help="Seed for split sampling"
    )
    parser.add_argument("--runs", type=int, default=1, help="Runs per training set")
    parser.add_argument(
        "--run-seed", type=int, help="Starting seed for optimization runs"
    )
    parser.add_argument("--template", help="Custom Slurm job template")


def run_job_generation(arguments: argparse.Namespace) -> int:
    base_configuration = _load_base_configuration(arguments.config)
    _validate_options(arguments, base_configuration)
    sets = _load_instance_sets(arguments)
    output_directory = Path(arguments.output_dir).expanduser().resolve()
    base_scenario = base_configuration.get("scenario", {})
    starting_seed = (
        arguments.run_seed
        if arguments.run_seed is not None
        else base_scenario.get("seed", 12345)
    )
    template = _load_job_template(arguments.template)

    created_output = False
    try:
        output_directory.mkdir(parents=True)
        created_output = True
        for split_number, (training, test) in enumerate(sets, start=1):
            suffix = f"{split_number:02}"
            _write_instance_list(
                output_directory / f"training-set-{suffix}.txt", training
            )
            if test is not None:
                _write_instance_list(output_directory / f"test-set-{suffix}.txt", test)
            _write_run_configs(
                output_directory,
                base_configuration,
                split_number,
                arguments.runs,
                starting_seed,
            )
            _write_slurm_scripts(
                output_directory,
                split_number,
                arguments.runs,
                template,
                Path.cwd(),
            )
        _write_submission_script(output_directory, len(sets), arguments.runs)
    except Exception:
        if created_output:
            shutil.rmtree(output_directory)
        raise
    return 0


def _validate_options(
    arguments: argparse.Namespace, configuration: dict[str, Any]
) -> bool:
    if not arguments.output_dir:
        raise ValueError("--output-dir is required")

    splits = arguments.splits
    training_count = arguments.train_count
    training_percent = arguments.train_percent

    scenario = configuration.get("scenario", {})
    if not isinstance(scenario, dict):
        raise TypeError("Setting 'scenario' must be a mapping")
    if arguments.run_seed is None:
        base_seed = scenario.get("seed", 12345)
        if isinstance(base_seed, bool) or not isinstance(base_seed, int):
            raise TypeError("Setting 'scenario.seed' must be an integer")

    output_directory = Path(arguments.output_dir).expanduser().resolve()
    if output_directory.exists():
        raise FileExistsError(f"Output directory already exists: {output_directory}")

    if not arguments.suffix:
        raise ValueError("--suffix must not be empty")
    if arguments.runs < 1:
        raise ValueError("--runs must be greater than zero")
    if arguments.template:
        template_path = Path(arguments.template).expanduser().resolve()
        if not template_path.is_file():
            raise ValueError(f"Slurm template does not exist: {template_path}")

    if arguments.train_test_set and (arguments.training_list or arguments.test_list):
        raise ValueError(
            "Use either --train-test-set or --training-list/--test-list, not both"
        )

    if arguments.training_list or arguments.train_test_set:
        if arguments.instance_dir or arguments.instance_list:
            raise ValueError("Use either --training-list or source inputs, not both")
        if arguments.all_instances or training_count is not None:
            raise ValueError("Training mode options cannot accompany --training-list")
        if training_percent is not None or splits != 1:
            raise ValueError("Sampling options cannot accompany --training-list")
        if arguments.train_test_set:
            source_groups = arguments.train_test_set
        else:
            legacy_group = [arguments.training_list]
            if arguments.test_list:
                legacy_group.append(arguments.test_list)
            source_groups = [legacy_group]
        for group in source_groups:
            if len(group) > 2:
                raise ValueError(
                    "--train-test-set accepts a training list and optional test list"
                )
            for value in group:
                source_path = Path(value).expanduser().resolve()
                if not source_path.is_file():
                    raise ValueError(f"Instance list does not exist: {source_path}")
    else:
        if arguments.test_list:
            raise ValueError("--test-list requires --training-list")
        if not arguments.instance_dir and not arguments.instance_list:
            raise ValueError("Provide --training-list or at least one source input")
        selected_modes = sum(
            (
                arguments.all_instances,
                training_count is not None,
                training_percent is not None,
            )
        )
        if selected_modes != 1:
            raise ValueError(
                "Choose exactly one of --all-instances, --train-count, or --train-percent"
            )
        if splits < 1:
            raise ValueError("--splits must be greater than zero")
        for value in arguments.instance_dir:
            directory = Path(value).expanduser().resolve()
            if not directory.is_dir():
                raise ValueError(f"Instance directory does not exist: {directory}")
        for value in arguments.instance_list:
            source_path = Path(value).expanduser().resolve()
            if not source_path.is_file():
                raise ValueError(f"Instance list does not exist: {source_path}")
        if arguments.all_instances and splits != 1:
            raise ValueError("--all-instances supports exactly one set")
        if training_count is not None and training_count < 1:
            raise ValueError("--train-count must be greater than zero")
        if training_percent is not None and (
            not math.isfinite(training_percent) or not 0 < training_percent < 100
        ):
            raise ValueError("--train-percent must be greater than 0 and less than 100")
    return True


def _load_base_configuration(config_value: str) -> dict[str, Any]:
    config_path = Path(config_value).expanduser().resolve()
    if not config_path.is_file():
        raise ValueError(f"Configuration file does not exist: {config_path}")
    try:
        configuration: Any = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise ValueError(f"Invalid YAML in {config_path}: {error}") from error
    if not isinstance(configuration, dict):
        raise TypeError("Run configuration must contain a YAML mapping")
    return configuration


def _load_instance_sets(
    arguments: argparse.Namespace,
) -> list[tuple[list[str], list[str] | None]]:
    if arguments.train_test_set:
        return [
            _load_supplied_instance_set(group[0], group[1] if len(group) == 2 else None)
            for group in arguments.train_test_set
        ]
    if arguments.training_list:
        return [
            _load_supplied_instance_set(arguments.training_list, arguments.test_list)
        ]

    pool = _load_instance_pool(
        arguments.instance_dir, arguments.instance_list, arguments.suffix
    )
    if arguments.all_instances:
        return [(pool, None)]
    return _sample_instance_sets(
        pool,
        arguments.splits,
        arguments.train_count,
        arguments.train_percent,
        arguments.sampling_seed,
    )


def _load_supplied_instance_set(
    training_list: str,
    test_list: str | None,
) -> tuple[list[str], list[str] | None]:
    training = _read_instance_list(training_list, "training")
    test = _read_instance_list(test_list, "test") if test_list else None
    if test is not None:
        overlap = set(training).intersection(test)
        if overlap:
            raise ValueError(
                "Training and test lists overlap: " + ", ".join(sorted(overlap))
            )
    return training, test


def _load_instance_pool(
    instance_dirs: list[str], instance_lists: list[str], suffix: str
) -> list[str]:
    pool: list[str] = []
    for value in instance_dirs:
        directory = Path(value).expanduser().resolve()
        pool.extend(
            str(path.resolve())
            for path in sorted(directory.glob(f"*{suffix}"))
            if path.is_file()
        )
    for value in instance_lists:
        pool.extend(_read_instance_list(value, "source"))
    return _validate_instances(pool, "source")


def _sample_instance_sets(
    pool: list[str],
    splits: int,
    training_count: int | None,
    training_percent: float | None,
    sampling_seed: int,
) -> list[tuple[list[str], list[str] | None]]:
    if training_count is None:
        assert training_percent is not None
        training_count = int(len(pool) * training_percent / 100)
    if not 0 < training_count < len(pool):
        raise ValueError("Training size must leave non-empty training and test sets")

    generator = random.Random(sampling_seed)
    sets: list[tuple[list[str], list[str] | None]] = []
    for _ in range(splits):
        training = generator.sample(pool, training_count)
        training_set = set(training)
        test = [instance for instance in pool if instance not in training_set]
        sets.append((training, test))
    return sets


def _read_instance_list(value: str, label: str) -> list[str]:
    source_path = Path(value).expanduser().resolve()
    if not source_path.is_file():
        raise ValueError(f"{label.capitalize()} list does not exist: {source_path}")

    instances: list[str] = []
    for line in source_path.read_text(encoding="utf-8").splitlines():
        entry = line.strip()
        if not entry or entry.startswith("#"):
            continue
        instances.append(str(Path(entry).expanduser().resolve()))
    return _validate_instances(instances, label)


def _validate_instances(instances: list[str], label: str) -> list[str]:
    seen: set[str] = set()
    for instance in instances:
        if instance in seen:
            raise ValueError(f"Duplicate instance in {label} input: {instance}")
        if not Path(instance).is_file():
            raise ValueError(f"Missing instance in {label} input: {instance}")
        seen.add(instance)
    if not instances:
        raise ValueError(
            f"{label.capitalize()} list must contain at least one instance"
        )
    return instances


def _write_instance_list(path: Path, instances: list[str]) -> None:
    path.write_text(
        "".join(f"{instance}\n" for instance in instances), encoding="utf-8"
    )


def _write_run_configs(
    output_directory: Path,
    base_configuration: dict[str, Any],
    split_number: int,
    runs: int,
    starting_seed: int,
) -> None:
    split_name = f"split-{split_number:02}"
    training_list = output_directory / f"training-set-{split_number:02}.txt"
    jobs_directory = output_directory / "jobs" / split_name
    jobs_directory.mkdir(parents=True, exist_ok=True)
    for run_number in range(1, runs + 1):
        configuration = dict(base_configuration)
        scenario = dict(base_configuration.get("scenario", {}))
        scenario.update(
            seed=starting_seed + run_number - 1,
            output_directory=str(
                output_directory / "smac_output" / split_name / f"run-{run_number:02}"
            ),
        )
        configuration["scenario"] = scenario
        configuration["instance-dir"] = str(training_list.resolve())
        job_config = jobs_directory / f"run-{run_number:02}.yaml"
        job_config.write_text(
            yaml.safe_dump(configuration, sort_keys=False), encoding="utf-8"
        )


def _load_job_template(template_path: str | None) -> str:
    if template_path:
        template = (
            Path(template_path).expanduser().resolve().read_text(encoding="utf-8")
        )
    else:
        template = (
            files("acclingo.resources")
            .joinpath("slurm_job_template.sh")
            .read_text(encoding="utf-8")
        )
    if template.count("{{ACCLINGO_COMMAND}}") != 1:
        raise ValueError("Slurm template must contain exactly one {{ACCLINGO_COMMAND}}")
    return template


def _write_slurm_scripts(
    output_directory: Path,
    split_number: int,
    runs: int,
    template: str,
    working_directory: Path,
) -> None:
    split_name = f"split-{split_number:02}"
    log_directory = output_directory / "logs" / split_name
    log_directory.mkdir(parents=True, exist_ok=True)
    jobs_directory = output_directory / "jobs" / split_name
    for run_number in range(1, runs + 1):
        run_name = f"run-{run_number:02}"
        job_config = jobs_directory / f"{run_name}.yaml"
        command = "\n".join(
            (
                f"cd -- {shlex.quote(str(working_directory))}",
                f"acclingo --config {shlex.quote(str(job_config.resolve()))}",
            )
        )
        script = template.replace("{{ACCLINGO_COMMAND}}", command)
        script = script.replace(
            "{{STDOUT_LOG}}",
            shlex.quote(str((log_directory / f"{run_name}.out").resolve())),
        )
        script = script.replace(
            "{{STDERR_LOG}}",
            shlex.quote(str((log_directory / f"{run_name}.err").resolve())),
        )
        (jobs_directory / f"{run_name}.pbs").write_text(script, encoding="utf-8")


def _write_submission_script(output_directory: Path, splits: int, runs: int) -> None:
    lines = ["#!/usr/bin/env bash", "set -euo pipefail", ""]
    for split_number in range(1, splits + 1):
        split_name = f"split-{split_number:02}"
        for run_number in range(1, runs + 1):
            run_name = f"run-{run_number:02}"
            job_script = output_directory / "jobs" / split_name / f"{run_name}.pbs"
            lines.append(f"sbatch {shlex.quote(str(job_script.resolve()))}")
    submit_script = output_directory / "submit_all.sh"
    submit_script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    submit_script.chmod(0o755)
