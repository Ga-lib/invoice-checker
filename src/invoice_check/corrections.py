"""Values that a person fixed after the AI read them wrongly."""

from .models import Model
from .reader import MONEY_FIELDS, Document, line_type, parse
from .rules import money


class WrongValue(Exception):
    pass


def from_form(kind: type[Document], fields: dict[str, str], lines: list[dict[str, str]]):
    """Text from the form to a document. Unlike the AI, a person is told what is unclear."""

    def values(model: type[Model], source: dict[str, str], where: str) -> dict:
        known = {}
        for name in model.model_fields:
            if name == "lines":
                continue
            typed = " ".join(source.get(name, "").split())
            if name == "vat_rate" and typed and not typed.endswith("%"):
                typed += "%"
            known[name] = parse(name, typed) if typed else None
            if typed and known[name] is None:
                raise WrongValue(f"{where}{name.replace('_', ' ')}: “{typed}” is not clear.")
        return known

    line = line_type(kind)
    rows = [values(line, row, f"Line {i}, ") for i, row in enumerate(lines, 1)]
    return kind(**values(kind, fields, ""), lines=tuple(line(**row) for row in rows))


def differences(kind: str, old: dict | None, new: Document) -> str:
    """One line for each changed value, for the history."""
    old = old or {}
    found = []

    def compare(where: str, before: dict, after: dict) -> None:
        for name, value in after.items():
            if name != "lines" and before.get(name) != value:
                left, right = _show(name, before.get(name)), _show(name, value)
                found.append(f"{where}{name.replace('_', ' ')}: {left} to {right}")

    after = new.model_dump(mode="json")
    compare(f"{kind} ", old, after)
    before_lines = old.get("lines", [])
    for index in range(max(len(before_lines), len(after["lines"]))):
        where = f"{kind} line {index + 1}"
        if index >= len(after["lines"]):
            found.append(f"{where} removed ({before_lines[index].get('code')})")
        elif index >= len(before_lines):
            found.append(f"{where} added ({after['lines'][index]['code']})")
        else:
            compare(f"{where} ", before_lines[index], after["lines"][index])
    return ". ".join(found)


def _show(name: str, value) -> str:
    if value is None:
        return "nothing"
    if name in MONEY_FIELDS:
        return money(value)
    return f"{value / 100:g}%" if name == "vat_rate" else str(value)
