"""The shapes a published value may have, and the check against them (standard library only).

Used by the page (`page.SCHEMA`) and by the daily job's guard (`daily.SCHEMAS`). A check reports
where a value is wrong, never what it is: the values may hold names, and logs of a public
repository are public.
"""

import re

STATUS = ("complete", "part arrived", "not arrived", "nothing new", "cannot tell")
READING = ("new listings", "nothing new", "not in scope", "cannot tell")
LEAVES = {
    "act": r"\d{4}/\d{1,4}",
    "celex": r"3\d{4}R\d{4}",
    "date": r"\d{4}-\d\d-\d\d",
    "eu_id": r"EU\.\d+(\.\d+)?",
    "row_id": r"\d{4}/\d{1,4} [IVX]+a? (person|entity|entry) (?:\d{1,4}[a-z]?|p\d{1,2})",
    "programme": r"[A-Z]{2,5}",
    "version": r"[0-9a-f]{40}",
}


def valid(value, schema, where: str = "", leaves: dict = LEAVES) -> list[str]:
    """Problems of a value against a schema, without quoting the value.

    A schema is a dict (an object with exactly these keys), a one-item list (an array of such
    items), a tuple (any of these), a type (int or bool), None (null) or a name from `leaves` (a
    string that matches its pattern in full).
    """
    if isinstance(schema, tuple):
        problems = [valid(value, s, where, leaves) for s in schema]
        return [] if [] in problems else problems[0]
    if schema is None:
        return [] if value is None else [f"{where}: not null"]
    if schema is bool or schema is int:
        ok = isinstance(value, schema) and (schema is bool or not isinstance(value, bool))
        return [] if ok else [f"{where}: not {schema.__name__}"]
    if isinstance(schema, str):
        ok = isinstance(value, str) and re.fullmatch(leaves[schema], value, re.ASCII)
        return [] if ok else [f"{where}: not a {schema}"]
    if isinstance(schema, list):
        if not isinstance(value, list):
            return [f"{where}: not a list"]
        return [
            p for i, v in enumerate(value) for p in valid(v, schema[0], f"{where}[{i}]", leaves)
        ]
    if not isinstance(value, dict) or set(value) != set(schema):
        return [f"{where}: other keys than {sorted(schema)}"]
    return [p for k, s in schema.items() for p in valid(value[k], s, f"{where}.{k}", leaves)]
