"""Paging notes for the generated tools: say how to read the next page when a list is cut short or has more pages."""
import json
from typing import Any

from . import generated


def _size_name(op: dict) -> str | None:
    names = {p["py"] for p in op["params"]}
    return "size" if "size" in names else "limit" if "limit" in names else None


def shape(op: dict, kw: dict, data: Any) -> str | None:
    if not isinstance(data, dict) or not isinstance(data.get("content"), list):
        return None
    page = data.get("page") if isinstance(data.get("page"), dict) else {}
    number = page.get("number", kw.get("page") or 0)
    total = page.get("totalPages")
    size_arg = _size_name(op)
    notes = []
    shown = len(data["content"])
    if shown > generated.MAX_ITEMS:
        notes.append(f"Only the first {generated.MAX_ITEMS} of {shown} items on this page are shown; "
                     f"ask for {size_arg or 'a smaller size'}<={generated.MAX_ITEMS} and step page to read all of them.")
    if isinstance(number, int) and isinstance(total, int) and number + 1 < total and "page" in {p["py"] for p in op["params"]}:
        notes.append(f"More pages exist: page {number + 1} of {total} is next (call again with page={number + 1}).")
    text = generated.render(data, frozenset(p["py"] for p in op["params"]))
    cut = text.startswith('{"truncated": true')
    if cut:
        notes.append("The answer was cut at the size limit; use a smaller page size and step through the pages.")
    if not notes:
        return text
    if cut:
        return json.dumps({"truncated": True, "paging": " ".join(notes), "partial": json.loads(text)["partial"]}, ensure_ascii=False)
    return json.dumps({**json.loads(text), "_paging": " ".join(notes)}, ensure_ascii=False, separators=(",", ":"))
