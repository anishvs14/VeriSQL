"""Helpers for turning messy CSV headers / filenames into safe SQL identifiers."""
import re


def sanitize_identifier(raw: str, fallback: str, digit_prefix: str = "col_") -> str:
    """'Total Revenue ($)' -> 'total_revenue'. ASCII-only; empty results use the fallback."""
    cleaned = re.sub(r"[^0-9a-z]+", "_", raw.strip().lower()).strip("_")
    if not cleaned:
        cleaned = fallback
    if cleaned[0].isdigit():  # identifiers shouldn't start with a digit
        cleaned = f"{digit_prefix}{cleaned}"
    return cleaned[:60]


def make_unique(names: list[str]) -> list[str]:
    """['a', 'a', 'b'] -> ['a', 'a_2', 'b']"""
    seen: set[str] = set()
    result: list[str] = []
    for name in names:
        candidate = name
        counter = 2
        while candidate in seen:
            candidate = f"{name}_{counter}"
            counter += 1
        seen.add(candidate)
        result.append(candidate)
    return result


def quote_ident(name: str) -> str:
    """Always double-quote identifiers in generated SQL (handles keywords like 'order')."""
    return '"' + name.replace('"', '""') + '"'