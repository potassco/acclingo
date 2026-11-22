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

You can decide which formula to use by providing the key "cost_function" and a value of either "diverse" or "deep" to the ```--tae-args``` option. The default function is "diverse".

```
--tae-args "{\"cost_function\": \"diverse\"}"
```

# Custom target plugins

`--tae_class` accepts a Python file without requiring SMAC inheritance. A plugin must export exactly one of these names:

- `target_function(config, instance, cutoff, seed, **auxiliary_options)`: called once per trial. Auxiliary options come from `--tae_args`. Return a scalar cost, `(status, cost, runtime, additional_info)`, or `(status, cost, runtime, cpu_time, additional_info)`.
- `create_runner(scenario, options)`: return an instance of SMAC's `AbstractRunner` for custom scheduling or execution behavior. `options` combines `--tae_args` with `ta_bin`, `runsolver_bin`, `memlimit`, `run_obj`, and `par_factor` from the CLI.

Statuses in tuple results may be SMAC `StatusType` values or their names, such as `"SUCCESS"` and `"TIMEOUT"`. A scalar cost is treated as a successful result with zero reported runtime. Missing exports, incompatible signatures, invalid result values, and non-runner factory results raise actionable errors.
