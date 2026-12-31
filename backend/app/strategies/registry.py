"""The strategies, found by looking: every module in this package (except `base`, `registry` and those
starting with "_") is imported, and every concrete `Strategy` defined in it is registered under its
`name`. Adding a file adds a strategy; deleting it removes one."""

from __future__ import annotations

import importlib
import inspect
import pkgutil
from functools import cache

from app import strategies as package
from app.strategies.base import Strategy

SKIP = {"base", "registry"}


@cache
def classes() -> dict[str, type[Strategy]]:
    found: dict[str, type[Strategy]] = {}
    for mod in pkgutil.iter_modules(package.__path__):
        if mod.name in SKIP or mod.name.startswith("_"):
            continue
        module = importlib.import_module(f"{package.__name__}.{mod.name}")
        for obj in vars(module).values():
            if inspect.isclass(obj) and issubclass(obj, Strategy) and not inspect.isabstract(obj) and obj.__module__ == module.__name__:
                if obj.name in found:
                    raise RuntimeError(f"two strategies are named {obj.name!r}: {found[obj.name].__module__} and {module.__name__}")
                found[obj.name] = obj
    return dict(sorted(found.items()))
