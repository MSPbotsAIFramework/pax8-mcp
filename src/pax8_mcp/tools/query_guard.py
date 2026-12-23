"""Refuses sort / query values that name a withheld field, so a hidden value cannot be probed by ordering or matching on it."""
import re

from . import generated as G
from .generated_ops import DROP_FIELDS, DROP_PATTERN  # noqa: F401  (vendor lists)

_STEERING = ("sort", "query", "q", "filter", "search", "order_by", "orderby")
_WORD = re.compile(r"[A-Za-z0-9_\-.]+")


def _names_withheld(value: str) -> bool:
    for w in _WORD.findall(value):
        n = w.lower()
        parts = {n, n.replace("-", "_")} | set(re.split(r"[_.\-]", n))
        if parts & G.DROP_FIELDS or G.DROP_PATTERN.search(n):
            return True
    return False


async def guard(op, args, client):
    if op["cls"] == "read":
        return None
    for key in _STEERING:
        v = args.get(key)
        if isinstance(v, str) and _names_withheld(v):
            return G.error_envelope("invalid_argument", f"'{key}' may not refer to a field whose value is withheld; remove it and retry.")
    return None
