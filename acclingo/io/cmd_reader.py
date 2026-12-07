import logging
import os
import shlex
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
    memlimit: int
    par_factor: float
    binary: str
    pcs_file: str | Path
    runsolver: str
    tae_class: str
    verbose_level: int
    tae_args: dict[str, Any]
    scenario: dict[str, Any]
    intensifier: str | None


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
            "memlimit": 2048,
            "par_factor": 10.0,
            "binary": "clingo",
            "runsolver": "runsolver",
            "verbose_level": "INFO",
        }
        yaml_names = {name: name.replace("_", "-") for name in defaults}
        general_keys = set(yaml_names.values()).union(
            {"instance-dir", "pcs-file", "scenario", "tae", "intensifier"}
        )
        unknown = sorted(set(yaml_settings) - general_keys)
        if unknown:
            raise ValueError("Unknown general setting(s): " + ", ".join(unknown))

        instance_dir = yaml_settings.get("instance-dir")
        if not instance_dir:
            raise ValueError("Missing required setting: instance-dir")

        scenario_mapping = yaml_settings.get("scenario", {})
        if not isinstance(scenario_mapping, dict):
            raise TypeError("Setting 'scenario' must be a mapping")
        scenario_mapping = {
            "seed": 12345,
            "walltime_limit": 360.0,
            "runtime_cutoff": 10,
            "output_directory": Path("smac_output").resolve(),
            **scenario_mapping,
        }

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

        pcs_file = yaml_settings.get("pcs-file")
        if pcs_file is None:
            raise ValueError("Missing required setting: pcs-file")
        if not isinstance(pcs_file, (str, Path)):
            raise TypeError("Setting 'pcs-file' must be a path string")
        if not str(pcs_file).strip():
            raise ValueError("Setting 'pcs-file' must not be empty")

        merged: dict[str, Any] = {
            name: yaml_settings.get(yaml_names[name], default)
            for name, default in defaults.items()
        }
        merged["pcs_file"] = pcs_file
        merged["tae_class"] = tae_class
        merged["intensifier"] = yaml_settings.get("intensifier")
        merged["tae_args"] = {
            key: value for key, value in tae_mapping.items() if key != "class"
        }
        merged["instance_dir"] = instance_dir
        merged["scenario"] = scenario_mapping

        self._validate_types(merged)

        if not isinstance(merged["instance_dir"], list):
            merged["instance_dir"] = self._resolve_known_path(merged["instance_dir"])
        if merged["pcs_file"]:
            merged["pcs_file"] = self._resolve_known_path(merged["pcs_file"])
        merged["tae_class"] = str(self._resolve_known_path(tae_class))

        for name in ("binary", "runsolver"):
            value = merged[name]
            if name == "binary":
                command = shlex.split(value)
                if not command:
                    raise ValueError("Setting 'binary' must not be empty")
                executable = command[0]
                if Path(executable).is_absolute() or "/" in executable:
                    command[0] = str(self._resolve_known_path(executable))
                    merged[name] = shlex.join(command)
                if name in yaml_settings:
                    self._validate_executable(command[0], name)
                continue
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
        integer_names = ("memlimit",)
        for name in integer_names:
            value = values[name]
            if isinstance(value, bool) or not isinstance(value, int):
                raise TypeError(f"Setting '{name}' must be an integer")
        float_names = ("par_factor",)
        for name in float_names:
            value = values[name]
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TypeError(f"Setting '{name}' must be a number")
        if values["memlimit"] < 1:
            raise ValueError("Setting 'memlimit' must be greater than zero")
        if values["par_factor"] < 1:
            raise ValueError("Setting 'par-factor' must be at least 1")
        if values["verbose_level"] not in {
            "INFO",
            "DEBUG",
            logging.INFO,
            logging.DEBUG,
        }:
            raise ValueError("Setting 'verbose-level' must be 'INFO' or 'DEBUG'")
        intensifier = values["intensifier"]
        if intensifier is not None and not isinstance(intensifier, str):
            raise TypeError("Setting 'intensifier' must be a string")
        if intensifier not in {None, "SuccessiveHalving"}:
            raise ValueError(
                "Setting 'intensifier' must be 'SuccessiveHalving' when specified"
            )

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
