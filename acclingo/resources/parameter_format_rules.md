# Parameter YAML Format Rules

## Document structure

Parameter definitions are nested under the required `parameters` top-level key:

```yaml
parameters:
  mode:
    scope: local
    type: categorical
    choices: [oll, bb]
```

## Top-level types

Every top-level parameter has `scope: local` or `scope: global`.

Supported top-level types are:

- `flag`: a boolean option emitted as `--name` when `true` and omitted when `false`.
- `negatable-flag`: a boolean option emitted as `--name` when `true` and `--no-name` when `false`.
- `categorical`: a scalar categorical choice.
- `compound`: an ordered option made from one or more components.
- `integer`: a scalar integer parameter.
- `float`: a scalar floating-point parameter.

### Top-level fields

Top-level parameters are the named entries below `parameters`:

| Field | Requirement | Meaning |
|---|---|---|
| name | Required | The YAML mapping key. It identifies the top-level option. |
| `scope` | Required | `local` or `global`. |
| `type` | Required | `flag`, `negatable-flag`, `categorical`, `compound`, `integer`, or `float`. |
| `initial` | Required for all non-`compound` parameters | Default value for a `flag`, `negatable-flag`, `categorical`, `integer`, or `float`. Not used directly on a `compound`. |
| `range` | Required for `integer` and `float` | Inclusive numeric bounds: `[lower, upper]`. |
| `log` | Optional | Boolean; uses logarithmic sampling for an integer or float range. Defaults to `false`. |
| `choices` | Required for `categorical` | Scalar choice list. Branching choices are not allowed on a top-level categorical. |
| `components` | Required for `compound` | Ordered list of nested component definitions. |
| `optional` | Optional | Boolean selector for a top-level scalar or compound. Defaults to `false`. |
| `inactive` | Required when `optional: true`; otherwise optional | Fixed value or values emitted when the top-level option is inactive. |
| `enable` | Optional | Mapping gate; all entries must match for the regular definition to be active. |
| `disable` | Optional | Mapping gate; the regular definition is inactive when any entry matches. |

### Component fields

Components are entries in `components` or in branch component lists:

| Field | Requirement | Meaning |
|---|---|---|
| `name` | Required | Component identifier and argument-position name. |
| `type` | Required | `categorical`, `integer`, or `float`. |
| `initial` | Required | Default value for the component. |
| `range` | Required for `integer` and `float` | Inclusive numeric bounds: `[lower, upper]`. |
| `log` | Optional | Boolean; uses logarithmic sampling for an integer or float range. Defaults to `false`. |
| `choices` | Required for `categorical` | Scalar choice list, or a mapping of branch names to nested component lists. |
| `optional` | Optional | Boolean; when `true`, the component and its downstream components are omitted unless selected. Defaults to `false`. |

Components do not use `scope`, `components`, `enable`, `disable`, or `inactive`.

### Gate fields

`enable` and `disable` contain mappings whose keys are the names of parent parameters:

- Enumerated gate values are written as lists, for example `[F, L, D]`.
- A single value may be written directly, for example `eq-dfs: { disable: { eq: 0 } }`.
- Numeric gates use `range: [lower, upper]` and accept only integer bounds within the parent parameter's range.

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

For example, selecting `first: 3` and `second: 0.25` translates the compound to:

```text
--option-name=3,0.25
```

The component values retain their `components` order and are joined with commas.

Only top-level options use `type: compound`. Components are nested parameter definitions and are not top-level options.

Component order determines argument position. The first component is position 1.

## Categorical choices


Use YAML booleans `true` and `false` for boolean choices. Quote literal string values such as `"no"` when they are solver arguments rather than boolean values.

A scalar categorical has a list of selectable values:

```yaml
type: categorical
choices: [asp, pos, neg, rnd]
```

A top-level categorical cannot contain mapping-valued branch choices. To define branching choices, use `type: compound` and place a mapping-valued categorical in `components`:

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

For this example:

- Selecting `branch-a` emits `--option-name=branch-a`. The nested `value` component is inactive and is not emitted.
- Selecting `branch-b` activates `value`. Because `value` is not optional, a value must be selected; for example, `value: 7` emits `--option-name=branch-b,7`. If no value is explicitly selected, `initial: 5` is used.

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

Multiple entries are combined conjunctively. When every `enable` entry matches, the option uses its regular description.

Alternatively, `disable` keeps the option regular when all listed parent values miss:

```yaml
disable:
  x: [F, X]
```

This option is enabled when `x` is neither `F` nor `X`. If a `disable` mapping contains multiple entries, the option is disabled when any entry matches. It is regular only when every entry misses. When `enable` and `disable` are both present, the option is regular only when every enable entry matches and every disable entry misses.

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

A top-level scalar or compound option can use `optional: true` to add its own boolean selector. This selector is independent of the option's gate metadata: it controls whether this option uses its regular definition or its `inactive` value. The selector always defaults to `false`. When selected as `true`, a scalar parameter uses its own `initial`, while a compound uses its `components`; when `false`, the value from `inactive` is used.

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

Every definition with a non-`compound` type requires `initial`, regardless of whether it is a top-level parameter or a component. This includes branching categorical components. A `compound` option itself has no `initial`; each of its components requires `initial` according to its own type.

An initial value provides the parameter's value when it is active or selected; it does not make an optional component or top-level optional parameter selected. For a top-level optional scalar or compound, the selector defaults to `false`, independently of `initial` or the component values.

## Argument rendering

- A scalar emits `--name=value`.
- A `flag` emits `--name` for `true` and nothing for `false`.
- A `negatable-flag` emits `--name` for `true` and `--no-name` for `false`.
- Boolean categorical choices emit `true` and `false` as lowercase text.
- Compound components emit in `components` list order and are joined by commas: `--name=<component-1>,<component-2>`.
- Nested branch components follow their parent branch.
- Optional components are omitted unless selected.
- Component names identify parameters in the configuration format and do not determine solver argument spelling.

## YAML anchors

YAML anchors and aliases may be used for shared branch component lists. They are notation only and must resolve to ordinary nested parameter lists.

```yaml
components:
  - name: mode
    type: categorical
    initial: oll
    choices:
      oll: &oll-components
        - name: limit
          type: integer
          range: [1, 10]
          initial: 5
      pmres: *oll-components
      bb: []
```

Here `pmres` reuses the ordinary nested component list anchored under `oll`. It is equivalent to defining `limit` again under `pmres`.
