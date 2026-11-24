from collections.abc import Callable
from pathlib import Path
from typing import cast

import pytest
from ConfigSpace import ConfigurationSpace, UniformIntegerHyperparameter
from smac import Scenario
from smac.runner.abstract_runner import AbstractRunner

from acclingo.tae.loader import load_tae_class


def test_load_tae_class_ignores_imported_classes_and_allows_helpers(tmp_path):
    plugin_path = tmp_path / "runner.py"
    plugin_path.write_text(
        "from acclingo.tae.clasp_tae import ClaspTAE\n"
        "def helper(): return 42\n"
        "class CustomRunner(ClaspTAE):\n"
        "    value = helper()\n",
        encoding="utf-8",
    )

    runner_class = load_tae_class(plugin_path)

    assert runner_class.__name__ == "CustomRunner"
    assert runner_class.__dict__["value"] == 42


@pytest.mark.parametrize(
    "source",
    [
        "def helper(): pass\n",
        "class First: pass\nclass Second: pass\n",
        "class First:\n    class Nested: pass\n",
        "def helper():\n    class Nested: pass\n",
    ],
)
def test_load_tae_class_requires_exactly_one_top_level_class(tmp_path, source):
    plugin_path = tmp_path / "runner.py"
    plugin_path.write_text(source, encoding="utf-8")

    with pytest.raises(ValueError, match="exactly one top-level class"):
        load_tae_class(plugin_path)


def test_load_tae_class_requires_runner_subclass(tmp_path):
    plugin_path = tmp_path / "runner.py"
    plugin_path.write_text("class NotARunner: pass\n", encoding="utf-8")

    with pytest.raises(TypeError, match="AbstractRunner subclass"):
        load_tae_class(plugin_path)


def test_load_tae_class_rejects_missing_and_non_python_files(tmp_path):
    with pytest.raises(ValueError, match="does not exist"):
        load_tae_class(tmp_path / "missing.py")
    plugin_path = tmp_path / "runner.txt"
    plugin_path.write_text("class Runner: pass\n", encoding="utf-8")
    with pytest.raises(ValueError, match="must be a Python file"):
        load_tae_class(plugin_path)


@pytest.mark.parametrize(
    ("filename", "class_name", "requires_bounds"),
    [
        ("clasp_tae.py", "ClaspTAE", False),
        ("clasp_opt_tae.py", "ClaspOptTAE", True),
        ("asprin_tae.py", "AsprinTAE", False),
    ],
)
def test_load_tae_class_accepts_builtin_runner_files(
    tmp_path, filename, class_name, requires_bounds
):
    runner_path = Path(__file__).resolve().parents[1] / "acclingo" / "tae" / filename
    runner_class = cast(Callable[..., AbstractRunner], load_tae_class(runner_path))
    bounds = tmp_path / "bounds.csv"
    bounds.write_text("fixture-instance,100\n", encoding="utf-8")
    options = {"best_known": str(bounds)} if requires_bounds else {}

    runner = runner_class(
        make_scenario(tmp_path),
        **{
            "ta_bin": "clingo",
            "runsolver_bin": "runsolver",
            "memlimit": 2048,
            "par_factor": 10,
            "misc": options,
        },
    )

    assert type(runner).__name__ == class_name


def make_scenario(tmp_path):
    parameter_space = ConfigurationSpace()
    parameter_space.add(UniformIntegerHyperparameter("x", 0, 1))
    return Scenario(
        parameter_space,
        instances=["fixture-instance"],
        objectives="runtime",
        runtime_cutoff=8,
        output_directory=tmp_path / "output",
    )


def test_load_tae_class_accepts_runner_template():
    runner_path = (
        Path(__file__).resolve().parents[1]
        / "acclingo"
        / "tae"
        / "template_tae.py"
    )
    assert load_tae_class(runner_path).__name__ == "TemplateTAE"