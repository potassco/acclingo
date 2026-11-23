import logging
import os
import shutil
import sys
from argparse import ArgumentParser
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class RunConfiguration:
    """Validated shared settings for an ACClingo run."""

    instance_dir: str | Path | list[str]
    fn_suffix: str
    cutoff: int
    memlimit: int
    ac_budget: float
    par_factor: float
    binary: str
    pcs_file: str | Path | None
    output_dir: Path
    runsolver: str
    tae_class: str
    seed: int
    verbose_level: int
    tae_args: dict[str, Any]


class CMDReader:
    """Parse and validate shared run settings from YAML."""

    def __init__(self) -> None:
        """Initialize the command reader's logger."""
        self.logger = logging.getLogger("CMDReader")

    def read_cmd(
        self,
        argv: Sequence[str] | None = None,
    ) -> tuple[RunConfiguration, list[str]]:
        """Read and validate shared run settings from a YAML file.

        Args:
            argv: Command-line arguments, or ``None`` to read ``sys.argv``.

        Returns:
            The validated run configuration and resolved instance paths.

        Raises:
            ValueError: For invalid or missing configuration values.
            TypeError: For invalid YAML or setting types.

        """
        argv = list(argv) if argv is not None else sys.argv[1:]
        parser = ArgumentParser(allow_abbrev=False)
        parser.add_argument(
            "--config", required=True, help="Path to the YAML run configuration"
        )
        cli = parser.parse_args(argv)
        config_path = Path(cli.config).expanduser()
        if not config_path.is_file():
            raise ValueError(f"Configuration file does not exist: {config_path}")
        try:
            loaded = yaml.safe_load(config_path.read_text(encoding="utf-8"))
        except yaml.YAMLError as error:
            raise ValueError(f"Invalid YAML in {config_path}: {error}") from error
        if not isinstance(loaded, dict):
            raise TypeError("Run configuration must contain a YAML mapping")
        yaml_settings: dict[str, Any] = loaded

        defaults = {
            "fn_suffix": ".*",
            "cutoff": 10,
            "memlimit": 2048,
            "ac_budget": 360.0,
            "par_factor": 10.0,
            "binary": "clingo",
            "pcs_file": None,
            "output_dir": Path("smac_output"),
            "runsolver": "runsolver",
            "seed": 12345,
            "verbose_level": "INFO",
        }
        yaml_names = {name: name.replace("_", "-") for name in defaults}
        general_keys = set(yaml_names.values()).union({"instance-dir", "tae"})
        unknown = sorted(set(yaml_settings) - general_keys)
        if unknown:
            raise ValueError("Unknown general setting(s): " + ", ".join(unknown))

        instance_dir = yaml_settings.get("instance-dir")
        if not instance_dir:
            raise ValueError("Missing required setting: instance-dir")

        tae_mapping = yaml_settings.get("tae")
        if tae_mapping is None:
            raise ValueError("Missing required setting: tae")
        if not isinstance(tae_mapping, dict):
            raise TypeError("Setting 'tae' must be a mapping")
        tae_class = tae_mapping.get("class")
        if tae_class is None:
            raise ValueError("Missing required setting: tae.class")
        if not isinstance(tae_class, str):
            raise TypeError("Setting 'tae.class' must be a string")
        if not tae_class.strip():
            raise ValueError("Setting 'tae.class' must not be empty")

        merged: dict[str, Any] = {
            name: yaml_settings.get(yaml_names[name], default)
            for name, default in defaults.items()
        }
        merged["tae_class"] = tae_class
        merged["tae_args"] = {
            key: value for key, value in tae_mapping.items() if key != "class"
        }
        merged["instance_dir"] = instance_dir

        self._validate_types(merged)

        if not isinstance(merged["instance_dir"], list):
            merged["instance_dir"] = self._resolve_known_path(merged["instance_dir"])
        for name in ("pcs_file", "output_dir"):
            if merged[name]:
                merged[name] = self._resolve_known_path(merged[name])
        merged["tae_class"] = str(self._resolve_known_path(tae_class))

        for name in ("binary", "runsolver"):
            value = merged[name]
            if isinstance(value, str) and ("/" in value or Path(value).is_absolute()):
                merged[name] = str(self._resolve_known_path(value))
            if name in yaml_settings:
                self._validate_executable(merged[name], name)

        merged["verbose_level"] = {"INFO": logging.INFO, "DEBUG": logging.DEBUG}[
            merged["verbose_level"]
        ]
        args = RunConfiguration(**merged)
        if isinstance(args.instance_dir, list):
            instances = [
                str(self._resolve_known_path(entry)) for entry in args.instance_dir
            ]
        else:
            instances = self._find_files(dir_=args.instance_dir, suffix_=args.fn_suffix)
        if not instances:
            raise ValueError(f"No instances found for: {args.instance_dir}")
        return args, instances

    @staticmethod
    def _resolve_known_path(value: str | Path) -> Path:
        return Path(value).expanduser().resolve()

    def _validate_types(self, values: dict[str, Any]) -> None:
        integer_names = ("cutoff", "memlimit", "seed")
        for name in integer_names:
            value = values[name]
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"Setting '{name}' must be an integer")
        float_names = ("ac_budget", "par_factor")
        for name in float_names:
            value = values[name]
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TypeError(f"Setting '{name}' must be a number")
        if values["cutoff"] < 1:
            raise ValueError("Setting 'cutoff' must be greater than zero")
        if values["memlimit"] < 1:
            raise ValueError("Setting 'memlimit' must be greater than zero")
        if values["ac_budget"] < 0:
            raise ValueError("Setting 'ac-budget' must not be negative")
        if values["par_factor"] < 1:
            raise ValueError("Setting 'par-factor' must be at least 1")
        if values["verbose_level"] not in {
            "INFO",
            "DEBUG",
            logging.INFO,
            logging.DEBUG,
        }:
            raise ValueError("Setting 'verbose-level' must be 'INFO' or 'DEBUG'")

    def _validate_executable(self, value: str | Path, name: str) -> None:
        executable = str(value)
        if Path(executable).is_absolute() or "/" in executable:
            path = Path(executable)
            if not path.is_file():
                raise ValueError(f"Executable '{name}' does not exist: {path}")
            if not os.access(path, os.X_OK):
                raise ValueError(f"Executable '{name}' is not executable: {path}")
            return
        if shutil.which(executable) is None:
            raise ValueError(f"Executable '{name}' was not found on PATH: {executable}")

    def _find_files(self, dir_: str | Path, suffix_: str) -> list[str]:
        """Resolve a directory or instance-list file to instance paths."""
        instance_path = Path(dir_).expanduser().resolve()
        if instance_path.is_dir():
            insts = sorted(str(path) for path in instance_path.glob(f"*{suffix_}"))
            self.logger.debug("#Instances: %d", len(insts))
            return insts
        if instance_path.is_file():
            insts = []
            for line in instance_path.read_text(encoding="utf-8").splitlines():
                entry = line.strip()
                if not entry or entry.startswith("#"):
                    continue
                insts.append(str(self._resolve_known_path(entry)))
            self.logger.info("#Instances: %d", len(insts))
            return insts
        raise ValueError(f"Instance input does not exist: {instance_path}")
