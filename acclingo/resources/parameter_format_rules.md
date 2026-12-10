# Parameter YAML Format Rules

## Top-level types

Every top-level parameter has `scope: local` or `scope: global`.

Supported top-level types are:

- `flag`: a boolean option emitted as `--name` when `true` and omitted when `false`.
- `negatable-flag`: a boolean option emitted as `--name` when `true` and `--no-name` when `false`.
- `categorical`: a plain categorical choice or a branch selector.
- `compound`: an ordered option made from one or more components.
- `integer`: a scalar integer parameter.
- `float`: a scalar floating-point parameter.

## Components

Compound options use `components`:

```yaml
option-name:
  scope: local
  type: compound
  components:
    - name: first
      type: integer
      range: [1, 10]
      initial: 1
    - name: second
      type: float
      range: [0.0, 1.0]
      initial: 0.5
```

Only top-level options use `type: compound`. Components are nested parameter definitions and are not top-level options.

Component order determines argument position. The first component is position 1.

## Categorical choices

A categorical parameter has a scalar `choices` list when it has no branches:

```yaml
type: categorical
choices: [asp, pos, neg, rnd]
```

Use YAML booleans `true` and `false` for boolean choices. Quote literal string values such as `"no"` when they are solver arguments rather than boolean values.

A categorical component has a mapping-valued `choices` field when it branches. A top-level categorical option uses a list of scalar choices; branching options are declared as compounds, with the branch selector in `components`:

```yaml
option-name:
  scope: local
  type: compound
  components:
    - name: mode
      type: categorical
      initial: branch-a
      choices:
        branch-a: []
        branch-b:
          - name: value
            type: integer
            range: [1, 10]
            initial: 5
```

The mapping keys are both selectable values and branch names. An empty list means the branch has no components.

## Branch activation

A branch activates only its nested components. Required components are present whenever their branch is active. Nested components inherit their parent branch conditions; their conditions do not need to repeat every ancestor.

An optional component may be omitted. Its downstream components are only considered if the optional component is selected.

```yaml
- name: limit
  optional: true
  type: integer
  range: [1, 65535]
  initial: 1
```

Omitted optional components contribute no argument value.

## Active and inactive options

Top-level options can declare `enable`:

```yaml
enable:
  restarts: [F, L, D, x, "+"]
```

Multiple entries are combined conjunctively. When the `enable` condition matches, the option uses its regular description.

Alternatively, `disable` negates the same condition:

```yaml
disable:
  x: [F, X]
```

This option is enabled when `x` is neither `F` nor `X`. Multiple `disable` entries are combined conjunctively before the condition is negated: the option is disabled only when all entries match.

For a numeric parent, a gate can use an inclusive integer range instead of enumerated values:

```yaml
enable:
  eq:
    range: [1, 127]
```

This condition is true when the parent value is between the two bounds, inclusive. Both bounds must be within the parent parameter's active range. The same range syntax can be used with `disable`, which enables the option when the condition does not match.

For a compound option, that regular description is in `components`:

```yaml
counter-restarts:
  scope: local
  type: compound
  enable:
    restarts: [F, L, D, x, "+"]
  components:
    - name: rate
      type: integer
      range: [1, 127]
      initial: 3
      log: true
    - name: bump
      type: integer
      range: [10, 16384]
      initial: 10
      log: true
  inactive: ["no"]
```

When an `enable` condition does not match or a `disable` condition matches, the option follows `inactive` instead. `inactive` is a fixed inactive description, not a categorical choice list.

A top-level scalar or compound option can use `optional: true` to add its own boolean selector. This selector is independent of `enable` or `disable`: it controls whether this option uses its regular definition or its `inactive` value. The selector always defaults to `false` for now. When selected as `true`, a scalar parameter uses its own `initial`, while a compound uses its `components`; when `false`, the value from `inactive` is used.

For example, `eq` is an optional integer. Its inactive value `0` disables the option, while its active value is chosen from the logarithmic range:

```yaml
eq:
  scope: global
  type: integer
  optional: true
  range: [1, 127]
  initial: 5
  log: true
  inactive: [0]
```

The selector is configuration metadata and is not emitted as an argument. The resulting option is either `--eq=0` or `--eq=<selected integer>`.

An optional compound uses the same selector rule, but its active description is a `components` list. For example, an option can emit its ordered component values when selected and an explicit inactive value such as `["no"]` otherwise.

## Initial values

`initial` is allowed on scalar and categorical parameters. An initial value provides the parameter's value when it is active or selected; it does not make an optional component selected. For a top-level optional scalar, the selector defaults to `false`, independently of the scalar value's `initial`.

## Argument rendering

- Components are rendered in `components` list order.
- Nested branch components follow their parent branch.
- Optional components are omitted unless selected.
- Component names identify parameters in the configuration format and do not determine solver argument spelling.

## YAML anchors

YAML anchors and aliases may be used for shared branch component lists. They are notation only and must resolve to ordinary nested parameter lists.
