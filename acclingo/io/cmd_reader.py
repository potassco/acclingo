import json
import logging
import os
import shutil
import sys
from argparse import SUPPRESS, ArgumentDefaultsHelpFormatter, ArgumentParser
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
    run_obj: str
    par_factor: float
    binary: str
    pcs_file: str | Path | None
    output_dir: Path
    runsolver: str
    tae_class: str | None
    seed: int
    verbose_level: int
    tae_args: dict[str, Any]


class CMDReader:
    """Parse and validate shared run settings from CLI and YAML sources."""

    def __init__(self) -> None:
        """Initialize the command reader's logger."""
        self.logger = logging.getLogger("CMDReader")

    def read_cmd(
        self,
        argv: Sequence[str] | None = None,
    ) -> tuple[RunConfiguration, list[str]]:
        """Read and validate shared run settings from CLI and optional YAML.

        Args:
            argv: Command-line arguments, or ``None`` to read ``sys.argv``.

        Returns:
            The validated run configuration and resolved instance paths.

        Raises:
            ValueError: For invalid or missing configuration values.
            TypeError: For invalid YAML or setting types.

        """
        argv = list(argv) if argv is not None else sys.argv[1:]
        pre_parser = ArgumentParser(add_help=False, allow_abbrev=False)
        pre_parser.add_argument("-c", "--config")
        config_args, _ = pre_parser.parse_known_args(argv)
        config_path = (
            Path(config_args.config).expanduser() if config_args.config else None
        )

        yaml_settings: dict[str, Any] = {}
        config_dir = Path.cwd()
        if config_path is not None:
            if not config_path.is_file():
                raise ValueError(f"Configuration file does not exist: {config_path}")
            try:
                loaded = yaml.safe_load(config_path.read_text(encoding="utf-8"))
            except yaml.YAMLError as error:
                raise ValueError(f"Invalid YAML in {config_path}: {error}") from error
            if loaded is None:
                loaded = {}
            if not isinstance(loaded, dict):
                raise TypeError("Run configuration must contain a YAML mapping")
            yaml_settings = loaded
            config_dir = config_path.resolve().parent

        general_keys = {
            "instance-dir",
            "instance-directory",
            "instance",
            "instance-list",
            "instances",
            "instance_dir",
            "fn-suffix",
            "filename-suffix",
            "suffix",
            "fn_suffix",
            "cutoff",
            "memlimit",
            "memory-limit",
            "ac-budget",
            "wall-clock-limit",
            "wallclock-limit",
            "ac_budget",
            "run-obj",
            "run-objective",
            "objective",
            "run_obj",
            "par-factor",
            "par_factor",
            "binary",
            "solver",
            "pcs-file",
            "parameter-space",
            "pcs_file",
            "output-dir",
            "output_dir",
            "runsolver",
            "tae-class",
            "tae_class",
            "seed",
            "verbose-level",
            "verbose",
            "verbose_level",
            "tae-args",
            "tae-options",
            "tae_args",
            "tae",
            "target-runner",
            "target_runner",
        }
        unknown = sorted(set(yaml_settings) - general_keys)
        if unknown:
            raise ValueError("Unknown general setting(s): " + ", ".join(unknown))

        parser = ArgumentParser(
            formatter_class=ArgumentDefaultsHelpFormatter,
            allow_abbrev=False,
        )
        parser.add_argument("-c", "--config")
        parser.add_argument(
            "-i",
            "--instance-dir",
            "--instance-directory",
            "--instance",
            "--instance-list",
            "--instances",
        )
        parser.add_argument(
            "-s",
            "--fn-suffix",
            "--filename-suffix",
            "--suffix",
            dest="fn_suffix",
        )
        parser.add_argument("--cutoff", type=int)
        parser.add_argument("-m", "--memlimit", "--memory-limit", type=int)
        parser.add_argument(
            "-b",
            "--ac-budget",
            "--wall-clock-limit",
            "--wallclock-limit",
            type=float,
        )
        parser.add_argument(
            "-o",
            "--run-obj",
            "--run-objective",
            "--objective",
            choices=["runtime", "quality"],
        )
        parser.add_argument("--par-factor", type=float)
        parser.add_argument("--binary", "--solver")
        parser.add_argument("-p", "--pcs-file", "--parameter-space")
        parser.add_argument("-O", "--output-dir", type=Path)
        parser.add_argument("-r", "--runsolver")
        parser.add_argument("--tae-class", "--tae")
        parser.add_argument("--seed", type=int)
        parser.add_argument("--verbose-level", "--verbose", choices=["INFO", "DEBUG"])
        parser.add_argument("--tae-args", "--tae-options", type=str)

        cli = parser.parse_args(argv)
        supplied = {key for key, value in vars(cli).items() if value is not None}

        def yaml_value(*names: str) -> Any:
            for name in names:
                if name in yaml_settings:
                    return yaml_settings[name]
            return SUPPRESS

        instance_value = yaml_value(
            "instance-dir",
            "instance-directory",
            "instance",
            "instance-list",
            "instances",
            "instance_dir",
        )
        tae_mapping = yaml_settings.get("tae")
        if tae_mapping is not None and not isinstance(tae_mapping, dict):
            raise TypeError("Setting 'tae' must be a mapping")
        tae_mapping = tae_mapping or {}

        tae_class_value = yaml_value("tae-class")
        if tae_class_value is SUPPRESS and isinstance(tae_mapping, dict):
            configured_class = tae_mapping.get("class") or tae_mapping.get("type")
            tae_class_value = (
                configured_class if configured_class is not None else SUPPRESS
            )

        tae_args_value = yaml_value("tae-args", "tae-options", "tae_args")
        if isinstance(tae_mapping, dict) and tae_args_value is SUPPRESS:
            tae_args_value = {
                key: value
                for key, value in tae_mapping.items()
                if key not in {"class", "type", "tae-class", "tae_class"}
            }
        elif isinstance(tae_args_value, dict) and isinstance(tae_mapping, dict):
            tae_args_value = {
                **{
                    key: value
                    for key, value in tae_mapping.items()
                    if key not in {"class", "type", "tae-class", "tae_class"}
                },
                **tae_args_value,
            }
        values: dict[str, Any] = {
            "instance_dir": instance_value
            if instance_value is not SUPPRESS
            else SUPPRESS,
            "fn_suffix": yaml_value(
                "fn-suffix",
                "filename-suffix",
                "suffix",
                "fn_suffix",
            )
            if "fn_suffix" not in supplied
            else SUPPRESS,
            "cutoff": yaml_value("cutoff") if "cutoff" not in supplied else SUPPRESS,
            "memlimit": yaml_value("memlimit", "memory-limit")
            if "memlimit" not in supplied
            else SUPPRESS,
            "ac_budget": yaml_value(
                "ac-budget", "wall-clock-limit", "wallclock-limit", "ac_budget"
            )
            if "ac_budget" not in supplied
            else SUPPRESS,
            "run_obj": yaml_value("run-obj", "run-objective", "objective", "run_obj")
            if "run_obj" not in supplied
            else SUPPRESS,
            "par_factor": yaml_value("par-factor")
            if "par_factor" not in supplied
            else SUPPRESS,
            "binary": yaml_value("binary", "solver")
            if "binary" not in supplied
            else SUPPRESS,
            "pcs_file": yaml_value("pcs-file", "parameter-space", "pcs_file")
            if "pcs_file" not in supplied
            else SUPPRESS,
            "output_dir": yaml_value("output-dir")
            if "output_dir" not in supplied
            else SUPPRESS,
            "runsolver": yaml_value("runsolver")
            if "runsolver" not in supplied
            else SUPPRESS,
            "tae_class": tae_class_value if "tae_class" not in supplied else SUPPRESS,
            "seed": yaml_value("seed") if "seed" not in supplied else SUPPRESS,
            "verbose_level": yaml_value("verbose-level")
            if "verbose_level" not in supplied
            else SUPPRESS,
            "tae_args": tae_args_value if "tae_args" not in supplied else SUPPRESS,
        }

        defaults = {
            "fn_suffix": ".*",
            "cutoff": 10,
            "memlimit": 2048,
            "ac_budget": 360.0,
            "run_obj": "runtime",
            "par_factor": 10.0,
            "binary": "clingo",
            "pcs_file": "pcs/all_params.pcs",
            "output_dir": Path("smac_output"),
            "runsolver": "runsolver",
            "tae_class": None,
            "seed": 12345,
            "verbose_level": "INFO",
            "tae_args": {},
        }

        merged: dict[str, Any] = {}
        for name, default in defaults.items():
            cli_name = name
            if cli_name in supplied:
                merged[name] = getattr(cli, cli_name)
            elif values[name] is not SUPPRESS:
                merged[name] = values[name]
            else:
                merged[name] = default

        for cli_name in (
            "instance_dir",
            "fn_suffix",
            "cutoff",
            "memlimit",
            "ac_budget",
            "run_obj",
            "par_factor",
            "binary",
            "pcs_file",
            "output_dir",
            "runsolver",
            "tae_class",
            "seed",
            "verbose_level",
            "tae_args",
        ):
            if cli_name in supplied:
                merged[cli_name] = getattr(cli, cli_name)
        if "instance_dir" not in supplied and instance_value is not SUPPRESS:
            merged["instance_dir"] = instance_value

        if not merged.get("instance_dir"):
            raise ValueError("Missing required setting: instance-dir")

        self._validate_types(merged)

        instance_source = (
            config_dir
            if instance_value is not SUPPRESS and "instance_dir" not in supplied
            else Path.cwd()
        )
        if not isinstance(merged["instance_dir"], list):
            merged["instance_dir"] = self._resolve_known_path(
                merged["instance_dir"],
                instance_source,
            )
        if merged["pcs_file"]:
            pcs_source = (
                config_dir
                if yaml_value("pcs-file") is not SUPPRESS and "pcs_file" not in supplied
                else Path.cwd()
            )
            merged["pcs_file"] = self._resolve_known_path(
                merged["pcs_file"],
                pcs_source,
            )
        if merged["output_dir"]:
            output_source = (
                config_dir
                if yaml_value("output-dir") is not SUPPRESS
                and "output_dir" not in supplied
                else Path.cwd()
            )
            merged["output_dir"] = self._resolve_known_path(
                merged["output_dir"],
                output_source,
            )
        if merged["tae_class"]:
            tae_class = str(merged["tae_class"])
            if not self._is_builtin_tae(tae_class):
                tae_source = (
                    config_dir
                    if yaml_value("tae-class", "tae") is not SUPPRESS
                    and "tae_class" not in supplied
                    else Path.cwd()
                )
                tae_class = str(self._resolve_known_path(tae_class, tae_source))
            merged["tae_class"] = tae_class

        for name in ("binary", "runsolver"):
            value = merged[name]
            if isinstance(value, str) and ("/" in value or Path(value).is_absolute()):
                source = (
                    config_dir
                    if yaml_value(name) is not SUPPRESS and name not in supplied
                    else Path.cwd()
                )
                merged[name] = str(self._resolve_known_path(value, source))
            is_explicit = name in supplied or yaml_value(name) is not SUPPRESS
            if is_explicit:
                self._validate_executable(merged[name], name)

        tae_args = merged["tae_args"]
        if isinstance(tae_args, str):
            try:
                tae_args = json.loads(tae_args)
            except json.JSONDecodeError as error:
                raise ValueError(
                    "TAE arguments must be a JSON object or YAML mapping",
                ) from error
        if isinstance(yaml_settings.get("tae"), dict) and merged["tae_args"] == {}:
            tae_args = {
                key: value
                for key, value in yaml_settings["tae"].items()
                if key not in {"class", "type", "tae-class", "tae_class"}
            }
        if not isinstance(tae_args, dict):
            raise TypeError("TAE arguments must be a mapping")
        if self._is_builtin_tae(merged["tae_class"]):
            tae_args = self._resolve_tae_paths(
                tae_args,
                config_dir
                if tae_args_value is not SUPPRESS and "tae_args" not in supplied
                else Path.cwd(),
            )
            self._validate_builtin_tae_settings(merged, tae_args)
        merged["tae_args"] = tae_args

        merged["verbose_level"] = {"INFO": logging.INFO, "DEBUG": logging.DEBUG}[
            merged["verbose_level"]
        ]
        args = RunConfiguration(**merged)
        if isinstance(args.instance_dir, list):
            instances = [
                str(self._resolve_known_path(entry, config_dir))
                for entry in args.instance_dir
            ]
        else:
            instances = self._find_files(dir_=args.instance_dir, suffix_=args.fn_suffix)
        if not instances:
            raise ValueError(f"No instances found for: {args.instance_dir}")
        return args, instances

    @staticmethod
    def _resolve_known_path(value: str | Path, base: Path) -> Path:
        path = Path(value).expanduser()
        if not path.is_absolute():
            path = base / path
        return path.resolve()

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
        if values["run_obj"] not in {"runtime", "quality"}:
            raise ValueError("Setting 'run-obj' must be 'runtime' or 'quality'")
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

    @staticmethod
    def _is_builtin_tae(tae_class: str | None) -> bool:
        if not tae_class:
            return True
        class_name = Path(tae_class).stem.lower()
        return class_name in {
            "clasp",
            "clasp_tae",
            "runtime",
            "clasp_opt_tae",
            "quality",
            "asprin",
            "asprin_tae",
        }

    def _resolve_tae_paths(self, options: dict[str, Any], base: Path) -> dict[str, Any]:
        resolved = dict(options)
        quality = resolved.get("quality")
        if isinstance(quality, dict):
            for name, value in quality.items():
                resolved.setdefault(name, value)

        for name in ("encoding", "best_known", "best-known"):
            if name in resolved:
                if not isinstance(resolved[name], str):
                    raise TypeError(f"TAE setting '{name}' must be a string path")
                resolved[name] = str(self._resolve_known_path(resolved[name], base))
        if "best-known" in resolved:
            resolved["best_known"] = resolved.pop("best-known")
        quality = resolved.get("quality")
        if isinstance(quality, dict):
            for name in ("encoding", "best_known", "best-known"):
                if name in quality:
                    if not isinstance(quality[name], str):
                        raise TypeError(f"TAE setting '{name}' must be a string path")
                    quality[name] = str(self._resolve_known_path(quality[name], base))
            if "best-known" in quality:
                quality["best_known"] = quality.pop("best-known")
        return resolved

    def _validate_builtin_tae_settings(
        self, values: dict[str, Any], options: dict[str, Any]
    ) -> None:
        tae_class = values["tae_class"]
        class_name = ""
        if isinstance(tae_class, str):
            class_name = Path(tae_class).stem.lower()

        if not self._is_builtin_tae(tae_class):
            return

        encoding = options.get("encoding")
        if encoding is not None:
            if not isinstance(encoding, str):
                raise TypeError("TAE setting 'encoding' must be a string path")
            if not Path(encoding).is_file():
                raise ValueError(f"Encoding file does not exist: {encoding}")

        if "mode" in options:
            if not isinstance(options["mode"], str):
                raise TypeError("TAE setting 'mode' must be a string")
            if options["mode"] not in {"clasp", "clingo"}:
                raise ValueError("TAE setting 'mode' must be 'clasp' or 'clingo'")

        if "extra_args" in options:
            extra_args = options["extra_args"]
            if not isinstance(extra_args, list) or not all(
                isinstance(argument, str) for argument in extra_args
            ):
                raise TypeError("extra_args must be a list of strings")

        cost_function = options.get("cost_function", options.get("cost-function"))
        if cost_function is not None and cost_function not in {"diverse", "deep"}:
            raise ValueError("cost_function must be either 'diverse' or 'deep'")
        if "cost-function" in options:
            options["cost_function"] = options.pop("cost-function")

        best_known = options.get("best_known")
        if "quality" in options and isinstance(options["quality"], dict):
            quality = options["quality"]
            cost_function = quality.get("cost_function", cost_function)
            best_known = quality.get(
                "best_known", quality.get("best-known", best_known)
            )

        is_asprin = class_name == "asprin_tae" or "asprin" in class_name
        is_quality = (
            class_name in {"clasp_opt_tae", "quality"} or values["run_obj"] == "quality"
        )
        is_builtin = (
            not tae_class
            or class_name
            in {
                "clasp",
                "clasp_tae",
                "runtime",
                "clasp_opt_tae",
                "quality",
                "asprin",
                "asprin_tae",
            }
            or "clasp_tae.py" in class_name
            or "clasp_opt_tae.py" in class_name
            or "asprin_tae.py" in class_name
        )
        if is_builtin:
            allowed = {
                "encoding",
                "mode",
                "extra_args",
                "cost_function",
                "cost-function",
                "best_known",
                "best-known",
                "quality",
            }
            unknown = sorted(set(options) - allowed)
            if unknown:
                raise ValueError(
                    "Unknown built-in TAE setting(s): " + ", ".join(unknown)
                )

        if is_asprin and values["run_obj"] != "runtime":
            raise ValueError("AsprinTAE only supports the 'runtime' objective")
        if (
            class_name in {"clasp_tae", "clingo", "runtime"}
            and values["run_obj"] != "runtime"
        ):
            raise ValueError("ClaspTAE only supports the 'runtime' objective")
        if (
            class_name in {"clasp_opt_tae", "quality"}
            and values["run_obj"] != "quality"
        ):
            raise ValueError("ClaspOptTAE only supports the 'quality' objective")

        if is_quality:
            if best_known is None:
                raise ValueError("ClaspOptTAE requires a 'best_known' CSV path")
            if not isinstance(best_known, str):
                raise TypeError("TAE setting 'best_known' must be a string path")
            if not Path(best_known).is_file():
                raise ValueError(
                    f"Best-known quality bounds file does not exist: {best_known}"
                )
        elif cost_function is not None or best_known is not None:
            raise ValueError("Quality TAE settings require the 'quality' objective")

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
                path = Path(entry).expanduser()
                if not path.is_absolute():
                    path = instance_path.parent / path
                insts.append(str(path.resolve()))
            self.logger.info("#Instances: %d", len(insts))
            return insts
        raise ValueError(f"Instance input does not exist: {instance_path}")
