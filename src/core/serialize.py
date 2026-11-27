"""Generic conversion between dataclasses and plain dicts (JSON-ready data).

class_from_dict(Track, data)  -> Track instance (nested dataclasses, lists, dicts, optionals)
dict_from_class(track)        -> plain dict / list / primitives
Fractions are stored as text ("3/2", "0") so they stay exact.
"""

import dataclasses
import types
import typing
from fractions import Fraction
from functools import cache
from typing import Any, TypeVar

T = TypeVar("T")


@cache
def _hints(cls: type) -> dict[str, Any]:
    """Resolved type hints of a dataclass, looked up once per class."""
    return typing.get_type_hints(cls)


def _convert(tp: Any, value: Any) -> Any:
    if value is None:
        return None

    if tp is Fraction:
        return Fraction(value)                 # "3/2" -> Fraction(3, 2)

    # Nested dataclass (the isinstance check tells the type checker tp is a class, not an instance)
    if isinstance(tp, type) and dataclasses.is_dataclass(tp):
        hints = _hints(tp)
        return tp(**{
            f.name: _convert(hints[f.name], value[f.name])
            for f in dataclasses.fields(tp)
            if f.init and f.name in value      # missing keys -> field default
        })                                     # extra keys are ignored

    origin = typing.get_origin(tp)
    args = typing.get_args(tp)

    # list[X]
    if origin is list:
        return [_convert(args[0], v) for v in value] if args else list(value)

    # tuple[X, ...] or tuple[X, Y, Z]
    if origin is tuple:
        if not args:
            return tuple(value)
        if len(args) == 2 and args[1] is Ellipsis:
            return tuple(_convert(args[0], v) for v in value)
        return tuple(_convert(a, v) for a, v in zip(args, value))

    # dict[K, V]
    if origin is dict:
        return {k: _convert(args[1], v) for k, v in value.items()} if args else dict(value)

    # X | None  (Optional[X])
    if origin in (typing.Union, types.UnionType):
        real = [a for a in args if a is not type(None)]
        if len(real) == 1:
            return _convert(real[0], value)
        return value                           # ambiguous union: leave as is

    # str, int, float, bool, Any, plain dict/list ...
    return value


def class_from_dict(cls: type[T], data: dict) -> T:
    """Build a dataclass instance (recursively) from a plain dict, e.g. orjson.loads output."""
    return _convert(cls, data)


def dict_from_class(obj: Any) -> Any:
    """Turn a dataclass instance (recursively) into plain dicts/lists/primitives."""
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return {f.name: dict_from_class(getattr(obj, f.name)) for f in dataclasses.fields(obj)}
    if isinstance(obj, (list, tuple)):
        return [dict_from_class(v) for v in obj]
    if isinstance(obj, dict):
        return {k: dict_from_class(v) for k, v in obj.items()}
    if isinstance(obj, Fraction):
        return str(obj)
    return obj
