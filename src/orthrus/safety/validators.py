"""JSON Schema validators that never fetch a remote ``$ref`` (ADR-0051 H2).

A ``jsonschema`` validator built without a ``registry`` uses the library's default one, which
retrieves an unknown ``$ref`` URI over HTTP. Every validator in ORTHRUS is built here instead,
with a registry whose ``retrieve`` refuses every URI, so an unknown reference fails validation
(closed) and nothing is fetched. A caller that resolves vendored schemas passes its own
``referencing.Registry`` built from ``Registry()``, whose default ``retrieve`` refuses as well.
"""

from __future__ import annotations

from typing import Any, overload

from jsonschema import Draft202012Validator
from referencing import Registry
from referencing.exceptions import NoSuchResource


def _refuse(uri: str) -> Any:
    raise NoSuchResource(ref=uri)  # type: ignore[call-arg]


LOCAL_ONLY: Registry[Any] = Registry(retrieve=_refuse)  # type: ignore[call-arg]


@overload
def local_validator(
    schema: Any, *, registry: Registry[Any] | None = ..., format_checker: Any = ...
) -> Draft202012Validator: ...


@overload
def local_validator[V](
    schema: Any,
    cls: type[V],
    *,
    registry: Registry[Any] | None = ...,
    format_checker: Any = ...,
) -> V: ...


def local_validator(
    schema: Any,
    cls: Any = Draft202012Validator,
    *,
    registry: Registry[Any] | None = None,
    format_checker: Any = None,
) -> Any:
    """``cls(schema)`` resolving ``$ref`` only within ``schema`` and ``registry``."""
    kwargs: dict[str, Any] = {"registry": LOCAL_ONLY if registry is None else registry}
    if format_checker is not None:
        kwargs["format_checker"] = format_checker
    return cls(schema, **kwargs)
