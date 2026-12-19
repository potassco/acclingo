"""Compile an experimental nested YAML parameter space into ConfigSpace."""

import argparse
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import yaml
from ConfigSpace import (
    AndConjunction,
    Categorical,
    ConfigurationSpace,
    EqualsCondition,
    Float,
    GreaterThanCondition,
    InCondition,
    Integer,
    LessThanCondition,
    NotEqualsCondition,
    OrConjunction,
    UniformIntegerHyperparameter,
)
from ConfigSpace.conditions import Condition, Conjunction
from ConfigSpace.hyperparameters import Hyperparameter


def build_space(path: str | Path) -> ConfigurationSpace:
    """Build a prototype space using the nested option description."""
    with Path(path).open(encoding="utf-8") as source:
        document = yaml.safe_load(source)

    parameters = []
    conditions: list[Condition | Conjunction] = []
    option_parameters = {}
    optional_parents = {}

    def thread_for(definition: dict[str, Any]) -> int:
        """Map a parameter scope to its solver thread (global maps to 0)."""
        scope = definition["scope"]
        if scope not in {"global", "local"}:
            raise ValueError(f"Unsupported scope: {scope}")
        return 0 if scope == "global" else 1

    def with_default(
        name: str,
        definition: dict[str, Any],
        constructor: Callable[..., Hyperparameter[Any, Any]],
        *args: Any,
        **kwargs: Any,
    ) -> Hyperparameter[Any, Any]:
        """Construct a hyperparameter, using ``initial`` as its default when set."""
        if "initial" in definition:
            kwargs["default"] = definition["initial"]
        return constructor(name, *args, **kwargs)

    def numeric_parameter(
        name: str, definition: dict[str, Any]
    ) -> Hyperparameter[Any, Any]:
        """Build an integer or float parameter from its declared range."""
        if definition["type"] == "integer":
            return with_default(
                name,
                definition,
                Integer,
                tuple(definition["range"]),
                log=definition.get("log", False),
            )
        if definition["type"] == "float":
            return with_default(
                name,
                definition,
                Float,
                tuple(definition["range"]),
                log=definition.get("log", False),
            )
        raise ValueError(f"Unsupported parameter type: {definition['type']}")

    def categorical_parameter(
        name: str, definition: dict[str, Any], choices: list[Any] | None = None
    ) -> Hyperparameter[Any, Any]:
        """Build a categorical parameter from supplied or declared choices."""
        values = choices if choices is not None else definition["choices"]
        return with_default(name, definition, Categorical, values)

    def make_parameter(
        name: str, definition: dict[str, Any], choices: list[Any] | None = None
    ) -> Hyperparameter[Any, Any]:
        """Dispatch parameter construction based on its declared type."""
        if definition["type"] in {"integer", "float"}:
            return numeric_parameter(name, definition)
        if definition["type"] == "categorical":
            return categorical_parameter(name, definition, choices)
        raise ValueError(f"Unsupported parameter type: {definition['type']}")

    def value_conditions(
        child: Hyperparameter[Any, Any],
        parent: Hyperparameter[Any, Any],
        values: Any,
    ) -> tuple[Condition | Conjunction | None, Condition | Conjunction | None]:
        """Return the match and miss predicates for one gate value.

        Choices return an in-set and out-of-set pair. A range such as
        ``{"range": [2, 4]}`` returns predicates for ``2 <= parent <= 4``
        and for ``parent < 2 or parent > 4``.
        """
        if isinstance(values, dict) and "range" in values:
            if not isinstance(parent, UniformIntegerHyperparameter):
                raise ValueError("Condition range requires an integer parent")
            lower, upper = values["range"]
            if not isinstance(lower, int) or not isinstance(upper, int):
                raise ValueError("Condition range requires integer bounds")
            if lower > upper:
                raise ValueError("Condition range lower bound exceeds upper bound")
            matches = AndConjunction(
                OrConjunction(
                    GreaterThanCondition(child, parent, lower),
                    EqualsCondition(child, parent, lower),
                ),
                OrConjunction(
                    LessThanCondition(child, parent, upper),
                    EqualsCondition(child, parent, upper),
                ),
            )
            misses = OrConjunction(
                LessThanCondition(child, parent, lower),
                GreaterThanCondition(child, parent, upper),
            )
            return matches, misses

        values = values if isinstance(values, list) else [values]
        legal_values = [value for value in values if parent.legal_value(value)]
        matches = InCondition(child, parent, legal_values) if legal_values else None
        misses = combine(
            [NotEqualsCondition(child, parent, value) for value in legal_values],
            AndConjunction,
        )
        return matches, misses

    def gate_condition(
        child: Hyperparameter[Any, Any],
        parent_name: str,
        values: Any,
        negate: bool = False,
    ) -> Condition | Conjunction | None:
        """Build one enable or disable condition for a gate on another option.

        For a gate such as ``enable: {mode: [oll, bb]}``, this helper creates
        a condition requiring ``mode`` to be one of those choices. With
        ``negate=True``, the equivalent ``disable`` condition instead requires
        ``mode`` not to be one of those choices. Integer range gates work the
        same way: ``enable: {number: {range: [2, 4]}}`` matches values from
        2 through 4, while a negated range misses that interval.

        Optional gate parents are represented by a selector plus an inactive
        value. If the selector is false, the option is not in its active
        definition, so the inactive value is used to evaluate the gate instead
        of the absent active value. For example, optional ``eq`` contributes
        0 while disabled and contributes its selected integer while enabled.
        """
        parent = option_parameters[parent_name]
        selector, inactive_values = optional_parents.get(parent_name, (None, ()))
        matching, nonmatching = value_conditions(child, parent, values)
        if isinstance(values, dict) and "range" in values:
            lower, upper = values["range"]
            inactive_matches = any(lower <= value <= upper for value in inactive_values)
        else:
            values = values if isinstance(values, list) else [values]
            inactive_matches = any(value in values for value in inactive_values)
        value_condition = nonmatching if negate else matching

        if selector is None:
            if value_condition is None and not negate:
                raise ValueError(f"Condition for {parent_name} has no valid values")
            return value_condition

        alternatives = []
        if inactive_matches != negate:
            alternatives.append(EqualsCondition(child, selector, False))
        if value_condition is not None:
            alternatives.append(
                AndConjunction(EqualsCondition(child, selector, True), value_condition)
            )
        elif negate:
            alternatives.append(EqualsCondition(child, selector, True))
        if not alternatives:
            return AndConjunction(
                EqualsCondition(child, selector, True),
                EqualsCondition(child, selector, False),
            )
        return combine(alternatives, OrConjunction)

    def combine(
        conditions: Sequence[Condition | Conjunction | None],
        conjunction: type[AndConjunction] | type[OrConjunction],
    ) -> Any:
        """Compose predicates, preserving conjunction-specific identities.

        A one-item list returns that item unchanged. ``AND(a, None)``
        becomes ``a``: the absent condition imposes no restriction. ``OR(a,
        None)`` becomes ``None``: an untestable alternative makes the whole
        disjunction unconstrained. For example, ``AND(a, b)`` returns
        ``a AND b``, while ``OR(a, b)`` returns ``a OR b``.
        """
        if conjunction is OrConjunction and any(
            condition is None for condition in conditions
        ):
            return None
        conditions = [condition for condition in conditions if condition is not None]
        if not conditions:
            return None
        return conditions[0] if len(conditions) == 1 else conjunction(*conditions)

    def matching_condition(
        child: Hyperparameter[Any, Any], gates: dict[str, Any]
    ) -> Any:
        """Require every gate entry to match (for example, both mode and size)."""
        return combine(
            [gate_condition(child, name, values) for name, values in gates.items()],
            AndConjunction,
        )

    def nonmatching_condition(
        child: Hyperparameter[Any, Any], gates: dict[str, Any]
    ) -> Any:
        """Match when any gate entry fails to match."""
        return combine(
            [
                gate_condition(child, name, values, negate=True)
                for name, values in gates.items()
            ],
            OrConjunction,
        )

    def enabled_when_condition(
        child: Hyperparameter[Any, Any],
        gates: tuple[dict[str, Any] | None, dict[str, Any] | None],
    ) -> Condition | Conjunction | None:
        """Build the condition under which an option uses its regular value.

        Every entry in ``enable`` must match. For example,
        ``enable: {mode: [A, B], number: [2]}`` is active only for a mode of
        ``A`` or ``B`` and a number equal to ``2``. Every entry in ``disable``
        must fail to match; ``disable: {mode: [A, B]}`` disables the regular
        value for ``A`` and ``B`` but enables it for every other mode.

        If both sections exist, their conditions are combined with AND. The
        option is regular only when all enable entries match and all disable
        entries miss. With no gates, this returns no condition, meaning the
        regular value is always available.
        """
        enable, disable = gates
        conditions = []
        if enable:
            conditions.append(matching_condition(child, enable))
        if disable:
            conditions.append(nonmatching_condition(child, disable))
        return combine(conditions, AndConjunction)

    def inactive_when_condition(
        child: Hyperparameter[Any, Any],
        gates: tuple[dict[str, Any] | None, dict[str, Any] | None],
    ) -> Condition | Conjunction | None:
        """Build the condition under which an option uses its inactive value.

        This is the logical opposite of ``enabled_when_condition``. An
        ``enable`` entry that misses is an inactive reason, so multiple enable
        entries form an OR: missing any enabled match makes the option inactive.
        A ``disable`` entry that matches is also an inactive reason, so multiple
        disable entries form an OR: matching any disable entry makes the option
        inactive.

        For example, ``enable: {mode: [oll]}`` makes the option inactive when
        ``mode != oll``. ``disable: {mode: [A, B]}`` makes it inactive when
        ``mode`` is ``A`` or ``B``. If both sections exist, an inactive reason
        from either section applies. With no gates, this returns no condition,
        meaning the regular value remains enabled and there is no inactive gate.
        """
        enable, disable = gates
        conditions = []
        if enable:
            conditions.append(nonmatching_condition(child, enable))
        if disable:
            conditions.append(matching_condition(child, disable))
        return combine(conditions, OrConjunction)

    def component_label(path: list[str]) -> str:
        """Build the label used in generated ConfigSpace hyperparameter names.

        Components are joined with ``:`` to preserve their nested position.
        Numeric path segments are categorical-choice labels, so ``2`` is
        rewritten as ``choice-2`` to avoid ambiguity with component positions.
        For example, ``["heuristic", "2", "iterations"]`` becomes
        ``"heuristic:choice-2:iterations"``.
        """
        return ":".join(
            f"choice-{part}" if part.lstrip("+-").isdigit() else part for part in path
        )

    def availability_condition(
        child: Hyperparameter[Any, Any],
        parent: Hyperparameter[Any, Any] | None,
        choice: Any,
    ) -> Condition | None:
        """Build the condition that makes a nested component available.

        The caller passes the current (deepest) branch selector and its choice;
        ancestor choices are already implied and are not repeated. For example,
        if ``parent`` is the ``strategy`` selector, choice ``"oll"`` produces
        ``strategy == "oll"``. A list such as ``["oll", "one"]`` produces
        ``strategy in ["oll", "one"]``. If ``parent`` is ``None``, there is
        no current branch and no availability condition is needed.
        """
        if parent is None:
            return None
        if isinstance(choice, list):
            return InCondition(child, parent, choice)
        return EqualsCondition(child, parent, choice)

    def branch_condition(
        child: Hyperparameter[Any, Any],
        branch_stack: list[tuple[Hyperparameter[Any, Any], Any]],
        gates: tuple[dict[str, Any] | None, dict[str, Any] | None],
    ) -> Condition | Conjunction | None:
        """Use the latest branch, or compound gates when no branch is active."""
        if branch_stack:
            parent, choice = branch_stack[-1]
            return availability_condition(child, parent, choice)
        return enabled_when_condition(child, gates)

    def add_optional_component(
        thread: int,
        option: str,
        component: dict[str, Any],
        position: int,
        component_path: list[str],
        branch_stack: list[tuple[Hyperparameter[Any, Any], Any]],
        gates: tuple[dict[str, Any] | None, dict[str, Any] | None],
    ) -> tuple[Hyperparameter[Any, Any], bool]:
        """Compile an optional component into a selector and active value.

        For this YAML component::

            - name: cutoff
              type: integer
              optional: true
              range: [1, 10]

        the method creates ``<thread>:S:cutoff-choice`` (default ``False``)
        and ``<thread>:<position>:cutoff``. The integer value is active only
        when the selector is ``True``. The same pattern applies to nested
        categorical choices: the active value is itself a selector, and this
        method recursively adds the nested components for each choice.

        Returns the new selector and ``True``, allowing ``add_component_list``
        to use it as the availability parent for later components.
        """
        label = component_label(component_path)
        selector_name = f"@{thread}:S:{label}-choice:{option}"
        selector = Categorical(
            selector_name,
            [True, False],
            default=False,
            meta={"acclingo_internal": True},
        )
        parameters.append(selector)

        selector_condition = branch_condition(selector, branch_stack, gates)
        if selector_condition is not None:
            conditions.append(selector_condition)

        value_name = f"@{thread}:{position}:{label}:{option}"
        nested_choices = (
            component["choices"]
            if component["type"] == "categorical"
            and isinstance(component["choices"], dict)
            else None
        )
        value = make_parameter(
            value_name,
            component,
            list(nested_choices) if nested_choices is not None else None,
        )
        parameters.append(value)
        conditions.append(EqualsCondition(value, selector, True))

        if nested_choices is not None:
            for choice, nested_components in nested_choices.items():
                branch_stack.append((value, choice))
                add_component_list(
                    thread,
                    option,
                    nested_components,
                    [*component_path, str(choice)],
                    position,
                    branch_stack,
                    (None, None),
                )
                branch_stack.pop()
        return selector, True

    def add_nested_choice(
        thread: int,
        option: str,
        component: dict[str, Any],
        position: int,
        component_path: list[str],
        branch_stack: list[tuple[Hyperparameter[Any, Any], Any]],
        gates: tuple[dict[str, Any] | None, dict[str, Any] | None],
    ) -> Hyperparameter[Any, Any]:
        """Add a categorical branch selector and compile each nested branch.

        For a component with choices::

            - name: strategy
              type: categorical
              choices:
                oll: [limit]
                pmres: [shrink]

        the method adds one selector whose value is ``oll`` or ``pmres``.
        It adds ``limit`` under ``strategy == oll`` and ``shrink`` under
        ``strategy == pmres``. Entering one choice pushes that condition onto
        the branch stack and leaving the branch pops it, so later sibling
        components do not inherit the nested choice.
        """
        label = component_label(component_path)
        value_name = f"@{thread}:{position}:{label}:{option}"
        choices = list(component["choices"])
        selector = categorical_parameter(value_name, component, choices)
        parameters.append(selector)

        selector_condition = branch_condition(selector, branch_stack, gates)
        if selector_condition is not None:
            conditions.append(selector_condition)

        for choice, nested_components in component["choices"].items():
            branch_stack.append((selector, choice))
            add_component_list(
                thread,
                option,
                nested_components,
                [*component_path, str(choice)],
                position,
                branch_stack,
                (None, None),
            )
            branch_stack.pop()
        return selector

    def add_regular_component(
        thread: int,
        option: str,
        component: dict[str, Any],
        position: int,
        component_path: list[str],
        branch_stack: list[tuple[Hyperparameter[Any, Any], Any]],
        gates: tuple[dict[str, Any] | None, dict[str, Any] | None],
    ) -> None:
        """Add a regular component under the latest branch condition.

        For a component such as::

            - name: cutoff
              type: integer
              range: [1, 10]

        the method creates one integer hyperparameter. If the latest branch
        is ``strategy == oll``, the cutoff condition is just
        ``strategy == oll``. Ancestor choices are implied and are not repeated.
        A regular component at the compound level uses the compound gates only
        until a nested branch pushes a newer condition.
        """
        label = component_label(component_path)
        value_name = f"@{thread}:{position}:{label}:{option}"
        value = make_parameter(value_name, component)
        parameters.append(value)

        value_condition = branch_condition(value, branch_stack, gates)
        if value_condition is not None:
            conditions.append(value_condition)

    def add_component_list(
        thread: int,
        option: str,
        components: list[dict[str, Any]],
        path: list[str],
        start_position: int,
        branch_stack: list[tuple[Hyperparameter[Any, Any], Any]],
        gates: tuple[dict[str, Any] | None, dict[str, Any] | None] = (None, None),
    ) -> Hyperparameter[Any, Any] | None:
        """Compile components in order, tracking the current branch context.

        A regular component is conditioned on the latest branch choice, or on
        the compound's gates when there is no branch. For example, a ``limit``
        nested under ``mode: oll`` is available when ``mode == oll``. Each
        categorical choice is compiled recursively while its selector and
        choice are on ``branch_stack``; the stack is restored before returning
        to the sibling branch.

        An optional component's selector uses the current branch condition,
        while its value requires ``selector == True``. The selector is then
        pushed onto the stack so later components in this list are available
        only when that optional component is selected. On return, entries
        added by this call are removed, leaving the caller's branch context
        unchanged. The return value is the latest optional or categorical
        selector in the list, or ``None`` if there is none.
        """
        position = start_position
        component_parent = None
        initial_depth = len(branch_stack)

        for component in components:
            position += 1
            component_path = [*path, component["name"]]

            optional = component.get("optional") is True
            if optional:
                selector, _ = add_optional_component(
                    thread,
                    option,
                    component,
                    position,
                    component_path,
                    branch_stack,
                    gates,
                )
                branch_stack.append((selector, True))
                component_parent = selector
                continue

            if component["type"] == "categorical" and isinstance(
                component["choices"], dict
            ):
                component_parent = add_nested_choice(
                    thread,
                    option,
                    component,
                    position,
                    component_path,
                    branch_stack,
                    gates,
                )
                continue

            add_regular_component(
                thread,
                option,
                component,
                position,
                component_path,
                branch_stack,
                gates,
            )
        del branch_stack[initial_depth:]
        return component_parent

    # here stop function definitions and the code starts to run
    for option, definition in document["parameters"].items():
        thread = thread_for(definition)
        gates = (definition.get("enable"), definition.get("disable"))

        if definition["type"] in {"flag", "negatable-flag"}:
            marker = "B" if definition["type"] == "flag" else "N"
            flag = with_default(
                f"@{thread}:{marker}:{option}",
                definition,
                Categorical,
                [True, False],
            )
            parameters.append(flag)
            option_parameters[option] = flag
            condition = enabled_when_condition(flag, gates)
            if condition is not None:
                conditions.append(condition)
            continue

        if definition.get("optional") is True and definition["type"] != "compound":
            selector = Categorical(
                f"@{thread}:S:{option}-choice",
                [True, False],
                default=False,
                meta={"acclingo_internal": True},
            )
            parameters.append(selector)
            option_parameters[option] = selector
            selector_condition = enabled_when_condition(selector, gates)
            if selector_condition is not None:
                conditions.append(selector_condition)

            active_value = make_parameter(f"@{thread}:{option}", definition)
            parameters.append(active_value)
            conditions.append(EqualsCondition(active_value, selector, True))
            option_parameters[option] = active_value

            inactive_values = definition["inactive"]
            optional_parents[option] = (selector, inactive_values)
            inactive_value = Categorical(
                f"@{thread}:0:{option}",
                inactive_values,
                default=inactive_values[0],
                meta={"acclingo_internal": True},
            )
            parameters.append(inactive_value)
            inactive_conditions = [EqualsCondition(inactive_value, selector, False)]
            gate_condition_for_inactive = inactive_when_condition(inactive_value, gates)
            if gate_condition_for_inactive is not None:
                inactive_conditions.append(gate_condition_for_inactive)
            conditions.append(combine(inactive_conditions, OrConjunction))
            continue

        if definition["type"] == "compound":
            optional = definition.get("optional") is True
            selector = None
            if optional:
                selector = Categorical(
                    f"@{thread}:S:{option}-choice",
                    [True, False],
                    default=False,
                    meta={"acclingo_internal": True},
                )
                parameters.append(selector)

                selector_condition = enabled_when_condition(selector, gates)
                if selector_condition is not None:
                    conditions.append(selector_condition)

            branch_stack: list[tuple[Hyperparameter[Any, Any], Any]] = []
            compound_gates = gates
            if selector is not None:
                branch_stack.append((selector, True))
                compound_gates = (None, None)
            compound_parent = add_component_list(
                thread,
                option,
                definition["components"],
                [],
                0,
                branch_stack,
                compound_gates,
            )

            if definition.get("inactive"):
                inactive_values = definition["inactive"]
                inactive_value = Categorical(
                    f"@{thread}:0:{option}",
                    inactive_values,
                    default=inactive_values[0],
                    meta={"acclingo_internal": True},
                )
                parameters.append(inactive_value)
                inactive_conditions = []
                if selector is not None:
                    inactive_conditions.append(
                        EqualsCondition(inactive_value, selector, False)
                    )
                inactive_gate_condition = inactive_when_condition(inactive_value, gates)
                if inactive_gate_condition is not None:
                    inactive_conditions.append(inactive_gate_condition)
                if len(inactive_conditions) == 1:
                    conditions.append(inactive_conditions[0])
                elif inactive_conditions:
                    conditions.append(OrConjunction(*inactive_conditions))
            if compound_parent is not None:
                option_parameters[option] = compound_parent
            continue

        if definition["type"] == "categorical" and isinstance(
            definition["choices"], dict
        ):
            choices = list(definition["choices"])
            selector = categorical_parameter(
                f"@{thread}:0:{option}", definition, choices
            )
            parameters.append(selector)
            option_parameters[option] = selector

            selector_condition = enabled_when_condition(selector, gates)
            if selector_condition is not None:
                conditions.append(selector_condition)

            for choice, components in definition["choices"].items():
                branch_stack: list[tuple[Hyperparameter[Any, Any], Any]] = [
                    (selector, choice)
                ]
                add_component_list(
                    thread,
                    option,
                    components,
                    [str(choice)],
                    0,
                    branch_stack,
                    (None, None),
                )
            continue

        if definition["type"] == "categorical":
            item = make_parameter(f"@{thread}:{option}", definition)
            parameters.append(item)
            option_parameters[option] = item
            condition = enabled_when_condition(item, gates)
            if condition is not None:
                conditions.append(condition)
            continue

        item = make_parameter(f"@{thread}:{option}", definition)
        parameters.append(item)
        option_parameters[option] = item
        condition = enabled_when_condition(item, gates)
        if condition is not None:
            conditions.append(condition)

    space = ConfigurationSpace(name="nested-yaml-prototype")
    space.add(parameters)
    space.add(conditions)
    return space


def main() -> None:
    """Print example configurations and optionally export native YAML."""
    from acclingo.configspace import configuration_to_solver_options

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "path",
        nargs="?",
        type=Path,
        default=Path(__file__).with_suffix(".yaml"),
    )
    parser.add_argument("--samples", type=int, default=3)
    parser.add_argument("--export", type=Path)
    arguments = parser.parse_args()

    space = build_space(arguments.path)
    space.seed(42)
    if arguments.export is not None:
        space.to_yaml(arguments.export)

    configurations = [space.get_default_configuration()]
    configurations.extend(
        space.sample_configuration() for _ in range(arguments.samples)
    )
    for configuration in configurations:
        print(dict(configuration))
        print(configuration_to_solver_options(configuration))


if __name__ == "__main__":
    main()
