# TAEs
A TAE is a special class that runs the target algorithm and reports the results of the runs back to the SMAC optimizer. We have 3 available TAEs at the moment. ```clasp_tae.py``` implements the basic TAE. It works for regular clingo and supports optimizing for **runtime**. The ```clasp_opt_tae.py``` file contains a TAE that is used to optimize for **quality**. This means that, in order to use this TAE effectively, the encoding/instance must have an optimization(e.g. minimize) statement. Finally, the asprin TAE, found in the ```asprin_tae.py``` file, is intended to be used with [asprin](https://github.com/potassco/asprin). This TAE is used to optimize for **runtime** and the run is considered successful only when it finds the optimum value. Below we cover how the cost of a single run is calculated for the three TAEs.

# Clingo and Asprin TAE cost function

The cost function for both of these TAEs is very simple. It takes either the runtime if the run was successful or the runtime multiplied by the par factor otherwise.
```
cost = runtime
```

# Optimization TAE

The optimization TAE is used when we want to find configurations for optimization problems. There are two types of cost calculations. First, the "diverse" formula scales the time taken to find the solution by how the quality found compares to the best known value, percentage wise. For example, if the best known quality is 100 and the configuration managed to find a solution with quality 110 then the runtime is scaled up by 1+10. If the solution quality is 50 then the runtime is scaled by 1+(-50).
```
cost = runtime * (1 + percentage*100)
```


The second formula, called "deep", is calculated by dividing the best found value by the solution quality, taking the log2 of the result and then subtracting it to 1:
```
quality_cost = 1 - log2(best/quality))
```

Then, we also calculate the ratio of the runtime to the cutoff:
```
runtime_cost = runtime/cutoff
```

To get the actual cost, we sum up those 2 values. If there was no solution found then we take the par factor as the cost.
```
cost = runtime_cost + quality_cost
```

You can choose the formula in the nested `tae` mapping with `cost_function`: `diverse` or `deep`. The default function is `diverse`.

```yaml
tae:
  class: acclingo/tae/clasp_opt_tae.py
  cost_function: diverse
```

# Crashed trial limit

The shipped TAEs stop the optimization once a cumulative number of trials has been recorded as `CRASHED`. The trial that reaches the limit is still recorded in the run history. Timeouts (`TIMEOUT`) and memory-limit results (`MEMORYOUT`) do not count. Set the limit with `max_failed_trials` in the `tae` mapping; the default is `10`, and `null` disables it.

```yaml
tae:
  class: acclingo/tae/clasp_tae.py
  max_failed_trials: 5   # or null for no limit
```

The limit only takes effect when the SMAC scenario has a finite `crash_cost`. acclingo keeps SMAC's default (`inf`), with which SMAC's surrogate model fails to train once crashed trials are in the run history, so such a run aborts at about the first crash, before the limit is reached.

TAE setup failures (for example a missing runsolver or an unreadable compressed instance) and unexpected errors stop the optimization immediately and are not counted as crashed trials.

# Custom TAEs

Set `tae.class` to a Python file containing exactly one top-level class, which must subclass SMAC's `AbstractRunner`. Imported classes and helper functions are allowed; other class definitions, including nested classes, are not. Relative file paths are resolved from the current working directory.

The class is instantiated with `scenario` and the keyword arguments `ta_bin`, `runsolver_bin`, `memlimit`, `par_factor`, and `misc`. `ta_bin` accepts an executable name, path, or whitespace-separated command prefix such as `python -m clingo`; it is split into arguments without invoking a shell. `misc` contains the other values from the YAML `tae` mapping unchanged. Each TAE class is responsible for interpreting its options; the shipped TAEs resolve `encoding` and `best_known` paths from the working directory and expand `~` when initialized. A custom TAE may subclass one of the shipped TAEs (`ClaspTAE`, `ClaspOptTAE`, `AsprinTAE`) to inherit the constructor and SMAC integration, or implement the SMAC runner interface and constructor itself.

`ClaspTAE.run()` returns solver-level failures as `CRASHED` results; any exception it raises stops the optimization. A subclass that overrides `run()` bypasses this, so SMAC records its exceptions as `CRASHED` trials, which count toward `max_failed_trials`.

For example, a file with a single custom class can inherit the runtime TAE:

```python
from acclingo.tae.clasp_tae import ClaspTAE


class CustomRunner(ClaspTAE):
    pass
```
