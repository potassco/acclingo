# acclingo

> Automatic algorithm configuration for `clingo`

# Licence

This program is free software: you can redistribute it and/or modify it under the terms of the 3-clause BSD license (please see the LICENSE file).

This program is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.

You should have received a copy of the 3-clause BSD license along with this program (see LICENSE file). If not, see https://opensource.org/licenses/BSD-3-Clause.

# Overview

`acclingo` relies on `SMAC3` to automatically optimize parameter configurations of `clingo` and `clingo`-based systems given a set of instances and a performance measure.

## Contents

- [Quick start](#quick-start)
- [Development](#development)
- [Running ACClingo](#running-acclingo)
  - [Configuration](#configuration)
  - [Path resolution](#path-resolution)
  - [Validating parameter YAML files](#validating-parameter-yaml-files)
  - [Generating Slurm jobs](#generating-slurm-jobs)
  - [External dependencies](#external-dependencies)
  - [Troubleshooting](#troubleshooting)
- [Simple Example](#simple-example)
- [Advanced Example](#advanced-example)
- [Built-in TAE configuration](#built-in-tae-configuration)
- [Real-solver baseline](#real-solver-baseline)

# Quick start

With `uv`, Python 3.12 or newer, and a `clingo` executable on `PATH`, set up the project and run the included example from the repository root:

```sh
make install
clingo --version
uv run acclingo --config examples/simple.yaml
```

The example uses the `clingo` executable on `PATH` and the repository's `runsolver` resource monitor. Installing the project also installs the clingo Python package, but that package is not a substitute for setting `binary`; use `binary: "python -m clingo"` if you want trials to launch clingo through Python instead. Its paths are relative to the repository root.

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

Real-solver tests skip when clingo 5 or runsolver is unavailable. Set
`ACCLINGO_CLINGO_BIN` and `ACCLINGO_RUNSOLVER_BIN` to executable paths when
needed. Set `ACCLINGO_REQUIRE_REAL_SOLVER=1` to fail instead of skipping; CI uses
this setting to require integration coverage.

## Supported environments

Python 3.12 is the minimum supported version. Linux CI also tests Python 3.13; SMAC 2.4.1,
ConfigSpace 1.2.2, and PyYAML 6 declare compatibility with these runtimes.

# Running ACClingo

All run settings are read from a YAML file. Pass its location when starting optimization:

```sh
uv run acclingo --config run.yaml
```

`--config` is the only run configuration option; `--help` displays usage information. TAE settings are grouped under `tae`, with the runner file path in `tae.class`.

## Configuration

| YAML key | Default | Description |
| --- | --- | --- |
| `instance-dir` | Required | Directory, instance-list file, or YAML list of instance paths. |
| `fn-suffix` | `.*` | Glob suffix for files in an instance directory, for example `.lp`. |
| `memlimit` | `2048` | Per-trial memory limit in MB, a positive integer. |
| `par-factor` | `10` | Penalty factor for unsuccessful runs, at least 1. |
| `binary` | `clingo` | Solver executable name, path, or command prefix, such as `"python -m clingo"`. |
| `pcs-file` | Required | Path to a YAML parameter-space file. |
| `runsolver` | `runsolver` | Resource-monitor executable name or path. |
| `verbose-level` | `INFO` | `INFO` or `DEBUG`. |
| `scenario` | `{seed: 12345, walltime_limit: 360, runtime_cutoff: 10, output_directory: smac_output}` | SMAC `Scenario` options passed as a YAML mapping. The displayed defaults are added by ACClingo; additional Scenario options may be set here, including `objectives`. |
| `intensifier` | None | Optional SMAC intensifier. The only supported value is `SuccessiveHalving`; omit the key to use SMAC's default intensifier. |
| `tae` | Required | Runner selection and options; `class` must be a Python file path. |

The repository examples use `acclingo/resources/pcs/all_params.yaml`, a parameter space targeting clingo 5.

## Path resolution

Relative paths in the run configuration and TAE options are resolved from the working directory where ACClingo is invoked, not from the YAML file's directory. This applies to `instance-dir`, instance-list entries, `pcs-file`, `tae.class`, `tae.encoding`, and `tae.best_known`; `scenario.output_directory` is also resolved from the working directory. Use absolute paths when tools or cluster nodes must access files at stable locations.

For executables, `binary` accepts a name, path, or command prefix such as `"python -m clingo"`. Its first token must be available or point to an executable file; command prefixes are split into arguments without using a shell. `runsolver` is checked as a single executable name or path. The repository examples use `acclingo/resources/runsolver`, but outside a repository checkout provide an available executable.

The legacy `.pcs` files are deprecated and retained only as comparison references; use the YAML parameter-space file in configurations, examples, and tests.

In `scenario`, `walltime_limit` is the total wall-clock budget for the optimization run, in seconds. `runtime_cutoff` is the maximum wall-clock time allowed for each individual solver trial, in seconds. The defaults are `seed: 12345`, `walltime_limit: 360`, `runtime_cutoff: 10`, and `output_directory: smac_output` (resolved from the working directory). Set `objectives: runtime` for runtime-focused runs or `objectives: quality` for the quality TAE; custom runners may define and report another objective name. The remaining Scenario parameters are documented in the [SMAC Scenario API](https://automl.github.io/SMAC3/latest/api/scenario.html).

### Parameter YAML format

Parameter definitions are nested under `parameters`. For example:

```yaml
parameters:
  heuristic:
    scope: local
    type: categorical
    choices: [auto, berkmin, domain]
    initial: auto

  threads:
    scope: global
    type: integer
    range: [1, 16]
    initial: 4

  verbose:
    scope: global
    type: flag
    initial: false
```

This example defines a categorical choice, an integer range, and a boolean flag. See [Parameter YAML format rules](acclingo/resources/parameter_format_rules.md) for compound options, branch choices, gates, and the complete field reference.

## Validating parameter YAML files

Validate every representative parameter value directly against a solver:

```sh
uv run acclingo validate acclingo/resources/pcs/all_params.yaml
```

The command uses `clingo` and a temporary instance containing `a.` by default. Supply `--solver` with an executable or command prefix and `--instance` with a custom instance file:

```sh
uv run acclingo validate parameters.yaml --solver "python -m clingo" --instance test-domain/instances/block_b20_t1_time_1.6_seed_8007.lp
```

Use `--timeout` to set the per-case timeout and `--num-interior-samples` to configure numeric interior coverage. A successful validation exits with status 0. Rejected options, launch failures, and timeouts exit nonzero and report the parameter, value, translated option, and available solver diagnostics. Conditional options are tested independently: activation, prerequisite, and sibling assignments are not added. Validation checks whether the solver parses the generated option syntax; it does not validate solver semantics or performance.

## Generating Slurm jobs

Choose one of two input modes:

| Mode | Inputs | Behavior |
| --- | --- | --- |
| Existing lists | `--training-list` and optional `--test-list`, or repeated `--train-test-set` pairs | Uses the supplied lists without resampling. |
| Source sampling | `--instance-dir` or `--instance-list`, plus exactly one split mode | Samples training and optional test sets from source instances. |

To generate jobs from existing lists, use `--training-list` for one pair:

```sh
uv run acclingo generate-jobs \
  --config run.yaml \
  --training-list training.txt \
  --test-list test.txt \
  --output-dir generated-jobs
```

Repeat `--train-test-set` for multiple existing pairs; each pair accepts one training list and, optionally, a test list:

```sh
uv run acclingo generate-jobs \
  --config run.yaml \
  --train-test-set training-a.txt test-a.txt \
  --train-test-set training-b.txt \
  --runs 3 \
  --output-dir generated-jobs
```

Instance files and source lists are not modified or copied. Generated normalized lists contain resolved paths. Missing files, duplicate entries, and overlap between paired training and test lists are rejected. Test lists are recorded for later benchmarking and are never passed to optimization.

To create sampled sets from source instances, use exactly one split mode: `--all-instances`, `--train-count N`, or `--train-percent P`. `--all-instances` uses every discovered instance for training and creates no held-out test list. Directory discovery is non-recursive and can be filtered with `--suffix` (default `.*`). Percentages are rounded down; training and test sets must both be non-empty. `--splits` creates multiple sampled sets using `--sampling-seed` (default `12345`).

For example:

```sh
uv run acclingo generate-jobs \
  --config run.yaml \
  --instance-dir test-domain/instances \
  --train-percent 80 \
  --splits 5 \
  --output-dir generated-jobs
```

Each training set gets one optimization run by default. `--runs N` requests repeated runs with consecutive seeds, beginning with the base YAML's `scenario.seed` or `12345` when absent. `--run-seed N` overrides that starting seed; the same sequence is reused for every training set.

The output directory must not already exist. It contains normalized `training-set-NN.txt` and optional `test-set-NN.txt` files, per-run YAML and `.pbs` scripts under `jobs/split-NN/`, distinct logs under `logs/split-NN/`, and `submit_all.sh`. The `.pbs` suffix is only the generated filename: scripts use Slurm `#SBATCH` directives and are submitted with `sbatch`. Generation never starts optimization or submits jobs. Review the generated files, then submit all jobs explicitly with:

```sh
bash generated-jobs/submit_all.sh
```

The default script enables shell fail-fast behavior and gives every run separate stdout and stderr logs. Use `--template PATH` for site-specific directives or setup. A custom template must contain exactly one literal `{{ACCLINGO_COMMAND}}`; ACClingo replaces it with a command that returns to the directory where generation was run and invokes the ordinary `acclingo --config ...` command. Other template text is preserved.

On cluster nodes, all [paths used by the generated configuration](#path-resolution) must remain accessible at the same locations from the Slurm execution environment. Custom environment modules or shell setup belong in the template or cluster execution environment; the template should not rely on paths that exist only on the login host.

Generated scripts restore the generator's working directory so relative paths retain their meaning. An installed ACClingo package includes the default template and does not require a source checkout.

## External dependencies

ACClingo installs the clingo Python package, but the normal examples expect a `clingo` executable on `PATH`. If you only have the Python module and no executable, set `binary: "python -m clingo"`. The runners also need `runsolver`, a resource-monitor executable; see [Path resolution](#path-resolution) for executable and relative-path behavior. ACClingo uses `runsolver` to enforce resource limits and measure time; it is not a solver.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| `binary ... was not found on PATH` or an executable does not exist | Put the executable on `PATH`, set `binary` or `runsolver` to an absolute path, or use `binary: "python -m clingo"` for the Python module. Use `clingo --version` to verify clingo and `runsolver --help` to verify runsolver where supported. |
| `No instances found for` | Verify that `instance-dir` points to a directory or instance-list file, that the directory suffix matches `fn-suffix`, and that the list contains at least one readable instance path. |
| `Configuration file does not exist` or a relative file cannot be found | Run ACClingo from the repository root or use absolute paths. Relative configuration, instance, parameter, TAE, and encoding paths are resolved from the current working directory, not the YAML file's directory. |
| `Unknown general setting(s)` | Check top-level YAML keys against the [Configuration](#configuration) table. Supported settings include `instance-dir`, `fn-suffix`, `memlimit`, `par-factor`, `binary`, `pcs-file`, `runsolver`, `verbose-level`, `scenario`, `intensifier`, and `tae`. |
| `Output directory already exists` | Choose a new `--output-dir`. Job generation never overwrites an existing directory. |
| `CRASHED` trials or an optimization run stopping after one crash | Verify the solver executable and runsolver setup, run `acclingo validate` to test parameter syntax, and check the TAE and instance paths. Unexpected setup errors stop immediately; shipped solver failures may be recorded as crashed trials. |
| Parameter validation reports rejected options | Re-run with `--solver` and `--instance` matching the target environment, then inspect the reported translated option and solver diagnostics. Validation checks syntax, not solver semantics or performance. |

# Simple Example
The simple example optimizes solving time with a 10-second cutoff and 180-second total budget:

```yaml
instance-dir: test-domain/instances
pcs-file: acclingo/resources/pcs/all_params.yaml
binary: clingo
runsolver: acclingo/resources/runsolver
scenario:
  objectives: runtime
  seed: 12345
  walltime_limit: 180
  runtime_cutoff: 10
  output_directory: smac_output/simple
tae:
  class: acclingo/tae/clasp_tae.py
  encoding: test-domain/blocks-encoding.lp
```

Run the example from the repository root:

```bash
uv run acclingo --config examples/simple.yaml
```
When acclingo finishes running it will print out the best configuration it found. Keep in mind that this configuration might still be the base configuration given by the YAML parameter-space file.

# Advanced Example

We provide the following example enabling algorithm configuration for instances with optimization statements.
Instead of runtime, we optimize a cost function taking into account runtime and quality of solution relative to a best known bound.

```yaml
instance-dir: test-domain/instances
pcs-file: acclingo/resources/pcs/all_params.yaml
binary: clingo
runsolver: acclingo/resources/runsolver
scenario:
  objectives: quality
  seed: 12345
  walltime_limit: 180
  runtime_cutoff: 10
  output_directory: smac_output/advanced
tae:
  class: acclingo/tae/clasp_opt_tae.py
  encoding: test-domain/optimize.lp
  cost_function: deep
  best_known: test-domain/bestbounds.csv
```

The `quality` TAE expects a clingo-compatible solver and instances with optimization statements. It calculates cost using runtime and the best-known bound.

The repository example is available at `examples/advanced.yaml`:

```bash
uv run acclingo --config examples/advanced.yaml
```

The `tae.best_known` CSV file should have instance names without extensions in the first column and best-known bounds in the second.

# Built-in TAE configuration

Configure built-in runner settings in the nested `tae` mapping:

```yaml
instance-dir: instances
pcs-file: acclingo/resources/pcs/all_params.yaml
binary: clingo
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
pcs-file: acclingo/resources/pcs/all_params.yaml
binary: clingo
tae:
  class: acclingo/tae/clasp_opt_tae.py
  cost_function: deep
  best_known: bounds.csv
```

`tae.class` must point to a Python file defining exactly one top-level class, which must be an SMAC `AbstractRunner` subclass. Imported classes and helper functions are allowed. TAE paths follow [Path resolution](#path-resolution). For an installed package, use the absolute path to the desired built-in runner file in the installed `acclingo/tae` directory, or provide a custom runner file. Other TAE options may be omitted when the selected runner does not require them. Built-in runners accept `encoding`, `mode` (`clingo` or `clasp`, default `clingo`), and `extra_args` (a list of strings). The quality runner requires `best_known` and accepts `cost_function`, either `diverse` (default) or `deep`. Custom runner options are passed through unchanged. See [TAE configuration](acclingo/tae/README.md) for the constructor contract.

# Real-solver baseline

The real-solver smoke tests verify clingo 5 and runsolver together on Linux. Provision
clingo 5 and runsolver, then set:

```bash
export ACCLINGO_CLINGO_BIN=/absolute/path/to/clingo
export ACCLINGO_RUNSOLVER_BIN=/absolute/path/to/runsolver
uv run pytest -q tests/test_real_solver.py
```

`ACCLINGO_CLINGO_BIN` may be omitted when `clingo` is on `PATH`; the same applies to
`runsolver` and `ACCLINGO_RUNSOLVER_BIN`. The smoke test uses a 5-second runsolver cutoff
and a 10-second Python subprocess limit. Missing prerequisites produce a pytest skip
naming the required variable or executable.
