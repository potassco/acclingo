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

The instance directory is required when starting optimization:

```
acclingo --instance-dir <directory> [options]
```

The package includes a verified clingo 5 parameter space and uses it when `--pcs-file` is omitted. Supply `--pcs-file <path>` to use another parameter-space file; ACClingo does not detect solver versions automatically.

## External dependencies

`clingo` and `runsolver` are external executables. They are not bundled with ACClingo. The solver is selected with `--binary` or `--solver` (default: `clingo`) and the resource monitor with `--runsolver` (default: `runsolver`). Use paths or executable names available in the caller's environment. ACClingo uses `runsolver` to enforce resource limits and measure time; it is not a solver.

## Migration from the standalone wrapper

The removed `binaries/wrapper.py` was an ACLib-style standalone adapter. It translated threaded and component-style parameter specifications, invoked gzip instances through a shell pipeline, and parsed solver stdout for ACLib-style result fields. The current TAE classes and plugin interface do not retain that adapter interface or promise full behavior equivalence.

# Simple Example
This simple example assumes that you have clingo installed. In this example we optimize the solving time for the instances inside the test-domain directory. We give it a 10 second cutoff per instance and configuration pair and a total wall time of 180 seconds. Run the following command while in the main acclingo folder:

```
python scripts/acclingo --instance_dir test-domain/instances --cutoff 10 --ac_budget 180 --tae_args "{\"encoding\": \"test-domain/blocks-encoding.lp\"}"
```

When acclingo finishes running it will print out the best configuration it found. Keep in mind that this configuration might still be the base configuration given by the pcs file.

# Advanced Example

We provide the following example enabling algorithm configuration for instances with optimization statements.
Instead of runtime, we optimize a cost function taking into account runtime and quality of solution relative to a best known bound.

```
python scripts/acclingo --instance_dir <directory> --fn_suffix ".gz" --binary <solver>
--run_obj quality --cutoff <timeout> --ac_budget <timeout>
--tae_class acclingo/tae/clasp_opt_tae.py --tae_args "{\"best_known\": \"<csv file>\"}"  
```

- `--fn_suffix ".gz"`: Only instances with extension .gz are considered in the instance directory
- `--binary <solver>`: Provide a custom binary of the solver that gets called from the target algorithm execution class (TAE)
- `--run_obj quality`: Instead of runtime optimize a cost function
- `--cutoff <timeout>`: Timeout for individual algorithm runs
- `--ac_budget <timeout>`: Timeout for acclingo
- `--tae_class acclingo/tae/clasp_opt_tae.py`: TAE that expects `<solver>` to be a `clingo` binary and grounded instances to include `#minimize` statements. If no solution was found or the resulting cost is bigger then the ParN score, the ParN score is returned as costs. Per default 10*cutoff. Otherwise the cost is runtime times percental difference of achieved quality to best known bound.
- `--tae_args "{\"best_known\": \"<csv file>\"}"`: String in json format that passes auxiliary arguments to the TAE. The TAE expects the csv file to have instance names without extension in the first column and integers representing the best known bound in the second.

# Built-in TAE configuration

Configure built-in runner settings in YAML with `tae-args`:

```yaml
instance-dir: instances
run-obj: runtime
tae-args:
  encoding: encodings/problem.lp
  mode: clingo
  extra_args:
    - --heuristic=domain
```

For quality optimization, set `run-obj: quality` and provide the best-known bounds CSV:

```yaml
instance-dir: instances
run-obj: quality
tae-args:
  cost_function: deep
  best_known: bounds.csv
```

`cost_function` accepts `diverse` or `deep`. Encoding and best-known paths are resolved relative to the YAML file. `extra_args` must be a list of strings. CLI `--tae-args` remains available for compatibility, but structured YAML is the preferred interface.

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
