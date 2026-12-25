"""The list of bills as a CSV file for Excel."""

import csv
from io import StringIO

from .rules import money

COLUMNS = [
    "Bill id", "Status", "Supplier", "Bill number", "Bill date", "Order number", "Delivery number",
    "Currency", "Subtotal", "Delivery charge", "VAT", "Total", "Problems",
    "Uploaded (UTC)", "Decided by", "Reason",
]  # fmt: skip


def to_csv(rows: list[dict]) -> str:
    out = StringIO()
    out.write("\ufeff")  # tells Excel that the file is UTF-8, so Bangla names are shown right
    writer = csv.writer(out)
    writer.writerow(COLUMNS)
    for row in rows:
        paper = row["fields"] or {}
        amounts = [paper.get(name) for name in ("subtotal", "freight", "vat", "total")]
        writer.writerow(
            [
                row["id"],
                row["status"].replace("_", " "),
                *(
                    _safe(paper.get(name))
                    for name in (
                        "supplier",
                        "number",
                        "date",
                        "po_number",
                        "delivery_number",
                        "currency",
                    )
                ),
                *("" if value is None else money(value).replace(",", "") for value in amounts),
                _safe(". ".join(issue["message"] for issue in row["issues"])),
                f"{row['created_at']:%Y-%m-%d %H:%M}",
                _safe(row["decided_by"]),
                _safe(row["reason"]),
            ]
        )
    return out.getvalue()


def _safe(text: str | None) -> str:
    """A supplier's text must never run as a formula when the file is opened."""
    text = " ".join((text or "").split())
    return f"'{text}" if text.startswith(("=", "+", "-", "@")) else text
