# acclingo

> Automatic algorithm configuration for `clingo`

# Licence

This program is free software: you can redistribute it and/or modify it under the terms of the 3-clause BSD license (please see the LICENSE file).

This program is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.

You should have received a copy of the 3-clause BSD license along with this program (see LICENSE file). If not, see https://opensource.org/licenses/BSD-3-Clause.

# Overview

`acclingo` relies on `SMAC3` to automatically optimize parameter configurations of `clingo` and `clingo`-based systems given a set of instances and a performance measure.

# Installation

`acclingo` only requires `SMAC3` to be installed, sources and documentation can be found here: https://github.com/automl/SMAC3. 

# Development

With [uv](https://docs.astral.sh/uv/) installed, create the development environment:

```sh
make install
```

Run the test suite or all repository checks from the root:

```sh
make test
make check
```

`make check` runs Ruff formatting and lint checks, ty type checking, and the pytest suite.
Ruff uses a focused correctness and modern-syntax policy rather than every available rule.
Test assertions and third-party typing limitations are handled with narrow, documented exceptions.

## Supported environments

Python 3.12 is the minimum supported version. Linux CI also tests Python 3.13; SMAC 2.4.1,
ConfigSpace 1.2.2, and PyYAML 6 declare compatibility with these runtimes. Newer Python
versions are not claimed until the project dependencies and the test suite verify them.

Use `uv run pytest -q` for the suite, `uv run ruff format --check .` and
`uv run ruff check .` for style checks, and `uv run ty check --python "$(uv run python -c 'import sys; print(sys.executable)')"`
for type checking.

# Usage

Install ACClingo and expose the `acclingo` command:

```
python -m pip install .
acclingo --help
```

All run settings are read from a YAML file. Pass its location when starting optimization:

```sh
acclingo --config run.yaml
```

`--config` is the only run configuration option; `--help` displays usage information. TAE settings are grouped under `tae`, with the runner file path in `tae.class`.

## Configuration

| YAML key | Default | Description |
| --- | --- | --- |
| `instance-dir` | Required | Directory, instance-list file, or YAML list of instance paths. |
| `fn-suffix` | `.*` | Glob suffix for files in an instance directory, for example `.lp`. |
| `cutoff` | `10` | Per-trial time limit in seconds, a positive integer. |
| `memlimit` | `2048` | Per-trial memory limit in MB, a positive integer. |
| `ac-budget` | `360` | Overall wall-clock budget in seconds, nonnegative. |
| `par-factor` | `10` | Penalty factor for unsuccessful runs, at least 1. |
| `binary` | `clingo` | Solver executable name or path. |
| `pcs-file` | packaged space | Path to an alternative parameter-space file. |
| `output-dir` | `smac_output` | SMAC output directory. |
| `runsolver` | `runsolver` | Resource-monitor executable name or path. |
| `seed` | `12345` | Integer optimization seed. |
| `verbose-level` | `INFO` | `INFO` or `DEBUG`. |
| `tae` | Required | Runner selection and options; `class` must be a Python file path. |

The packaged parameter space targets clingo 5. Relative shared paths, including instance-list entries, are resolved from the working directory where ACClingo is called, not from the YAML file's directory. TAE options are passed through unchanged; the shipped TAEs resolve `encoding` and `best_known` from the working directory when the runner is initialized. Explicit `binary` and `runsolver` settings are checked for executable availability. We recommend using absolute paths.

## External dependencies

`clingo` and `runsolver` are external executables. They are not bundled with ACClingo. Select them with the YAML `binary` and `runsolver` settings using paths or executable names available in the caller's environment. ACClingo uses `runsolver` to enforce resource limits and measure time; it is not a solver.

# Simple Example
This example assumes `clingo` and `runsolver` are installed. From the repository root, use the following configuration in `run.yaml` to optimize solving time with a 10-second cutoff and 180-second total budget:

```yaml
instance-dir: test-domain/instances
cutoff: 10
ac-budget: 180
tae:
  class: acclingo/tae/clasp_tae.py
  encoding: test-domain/blocks-encoding.lp
```

Run `acclingo --config run.yaml` from the repository root.

When acclingo finishes running it will print out the best configuration it found. Keep in mind that this configuration might still be the base configuration given by the pcs file.

# Advanced Example

We provide the following example enabling algorithm configuration for instances with optimization statements.
Instead of runtime, we optimize a cost function taking into account runtime and quality of solution relative to a best known bound.

```yaml
instance-dir: <directory>
fn-suffix: .gz
binary: <solver>
cutoff: <timeout>
ac-budget: <timeout>
tae:
  class: acclingo/tae/clasp_opt_tae.py
  best_known: <csv file>
```

The `quality` TAE expects a clingo-compatible solver and instances with optimization statements. It calculates cost using runtime and the best-known bound.

The `tae.best_known` CSV file should have instance names without extensions in the first column and best-known bounds in the second.

# Built-in TAE configuration

Configure built-in runner settings in the nested `tae` mapping:

```yaml
instance-dir: instances
tae:
  class: acclingo/tae/clasp_tae.py
  encoding: encodings/problem.lp
  mode: clingo
  extra_args:
    - --heuristic=domain
```

For quality optimization, select `clasp_opt_tae.py` and provide the best-known bounds CSV:

```yaml
instance-dir: instances
tae:
  class: acclingo/tae/clasp_opt_tae.py
  cost_function: deep
  best_known: bounds.csv
```

`tae.class` must point to a Python file defining exactly one top-level class, which must be an SMAC `AbstractRunner` subclass. Imported classes and helper functions are allowed. Paths are resolved from the working directory. For an installed package, use the absolute path to the desired built-in runner file in the installed `acclingo/tae` directory, or provide a custom runner file. Other TAE options may be omitted when the selected runner does not require them. Built-in runners accept `encoding`, `mode` (`clingo` or `clasp`, default `clingo`), and `extra_args` (a list of strings). The quality runner requires `best_known` and accepts `cost_function`, either `diverse` (default) or `deep`. Custom runner options are passed through unchanged. See [TAE configuration](acclingo/tae/README.md) for the constructor contract.

# Real-solver baseline

The real-solver smoke tests verify clingo 5 and runsolver together on Linux. Provision
clingo 5 and runsolver, then set:

```bash
export ACCLINGO_CLINGO_BIN=/absolute/path/to/clingo
export ACCLINGO_RUNSOLVER_BIN=/absolute/path/to/runsolver
uv run pytest -q acclingo/test_real_solver.py
```

`ACCLINGO_CLINGO_BIN` may be omitted when `clingo` is on `PATH`; the same applies to
`runsolver` and `ACCLINGO_RUNSOLVER_BIN`. The smoke test uses a 5-second runsolver cutoff
and a 10-second Python subprocess limit. Missing prerequisites produce a pytest skip
naming the required variable or executable.
