import ast
import importlib.util
import inspect
import sys
from pathlib import Path
from uuid import uuid4

from smac.runner.abstract_runner import AbstractRunner


def load_tae_class(plugin_path: str | Path) -> type[AbstractRunner]:
    """Load the sole class defined in a Python target runner file."""
    path = Path(plugin_path)
    if not path.is_file():
        raise ValueError(f"TAE class file does not exist: {path}")
    if path.suffix != ".py":
        raise ValueError(f"TAE class file must be a Python file: {path}")

    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    classes = [node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]
    if len(classes) != 1 or classes[0] not in tree.body:
        raise ValueError(
            f"TAE class file must define exactly one top-level class: {path}"
        )

    module_name = f"acclingo_tae_{uuid4().hex}"
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise ValueError(f"Could not load TAE class file: {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    try:
        spec.loader.exec_module(module)
        runner_class = getattr(module, classes[0].name)
        if (
            not inspect.isclass(runner_class)
            or runner_class.__module__ != module_name
            or not issubclass(runner_class, AbstractRunner)
        ):
            raise TypeError("TAE class must be an SMAC AbstractRunner subclass")
    except BaseException:
        del sys.modules[module_name]
        raise
    return runner_class