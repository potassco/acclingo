import argparse
import math
import random
import shutil
from pathlib import Path
from typing import Any

import yaml


def add_job_generation_arguments(parser: argparse.ArgumentParser) -> None:
    parser.description = "Prepare normalized instance lists for generated jobs."
    parser.add_argument("--config", help="Base YAML configuration")
    parser.add_argument("--output-dir", help="New output directory")
    parser.add_argument("--training-list", help="Existing training instance list")
    parser.add_argument("--test-list", help="Optional paired test instance list")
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


def run_job_generation(arguments: argparse.Namespace) -> int:
    _validate_options(arguments)
    sets = _load_instance_sets(arguments)
    output_directory = Path(arguments.output_dir).expanduser().resolve()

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
    except Exception:
        if created_output:
            shutil.rmtree(output_directory)
        raise
    return 0


def _validate_options(arguments: argparse.Namespace) -> bool:
    if not arguments.config:
        raise ValueError("--config is required")
    if not arguments.output_dir:
        raise ValueError("--output-dir is required")

    splits = arguments.splits
    training_count = arguments.train_count
    training_percent = arguments.train_percent

    config_path = Path(arguments.config).expanduser().resolve()
    if not config_path.is_file():
        raise ValueError(f"Configuration file does not exist: {config_path}")
    try:
        configuration: Any = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as error:
        raise ValueError(f"Invalid YAML in {config_path}: {error}") from error
    if not isinstance(configuration, dict):
        raise TypeError("Run configuration must contain a YAML mapping")

    output_directory = Path(arguments.output_dir).expanduser().resolve()
    if output_directory.exists():
        raise FileExistsError(f"Output directory already exists: {output_directory}")

    if not arguments.suffix:
        raise ValueError("--suffix must not be empty")

    if arguments.training_list:
        if arguments.instance_dir or arguments.instance_list:
            raise ValueError("Use either --training-list or source inputs, not both")
        if arguments.all_instances or training_count is not None:
            raise ValueError("Training mode options cannot accompany --training-list")
        if training_percent is not None or splits != 1:
            raise ValueError("Sampling options cannot accompany --training-list")
        source_paths = [arguments.training_list]
        if arguments.test_list:
            source_paths.append(arguments.test_list)
        for value in source_paths:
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


def _load_instance_sets(
    arguments: argparse.Namespace,
) -> list[tuple[list[str], list[str] | None]]:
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
            str(path.resolve()) for path in sorted(directory.glob(f"*{suffix}"))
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
