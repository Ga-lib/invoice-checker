"""Draws the sample documents as text PDFs in three layouts."""

from pathlib import Path

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table

from .models import DeliveryNote, Invoice, PurchaseOrder
from .rules import money

# Different suppliers use different words for the same field.
WORDS = [
    {"invoice": "Invoice No", "order": "PO No", "delivery": "Delivery Note", "total": "Total"},
    {"invoice": "Bill No", "order": "Order Ref", "delivery": "Challan No", "total": "Net Payable"},
    {"invoice": "Invoice #", "order": "Your Order", "delivery": "DN", "total": "Amount Due"},
]
FOOTER = "Sample document with made-up data. Not a real bill."


def write_pdfs(
    folder: Path, order: PurchaseOrder, delivery: DeliveryNote, invoice: Invoice, style: int
) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    words = WORDS[style]
    _write(
        folder / "order.pdf",
        "PURCHASE ORDER",
        [
            ("PO No", order.number),
            ("Supplier", order.supplier),
            ("Currency", order.currency),
            ("VAT rate", _percent(order.vat_rate)),
        ],
        ["Code", "Item", "Qty", "Unit price"],
        [[x.code, x.description, x.quantity, money(x.unit_price)] for x in order.lines],
        [],
        style=0,
    )
    _write(
        folder / "delivery.pdf",
        "DELIVERY NOTE",
        [
            (words["delivery"], delivery.number),
            (words["order"], delivery.po_number),
            ("Supplier", delivery.supplier),
        ],
        ["Code", "Item", "Qty delivered"],
        [[x.code, x.description, x.quantity] for x in delivery.lines],
        [],
        style,
    )
    _write(
        folder / "invoice.pdf",
        "INVOICE",
        [
            (words["invoice"], invoice.number),
            ("Date", invoice.date),
            (words["order"], invoice.po_number),
            (words["delivery"], invoice.delivery_number),
            ("Supplier", invoice.supplier),
            ("Currency", invoice.currency),
        ],
        ["Code", "Item", "Qty", "Unit price", "Amount"],
        [
            [x.code, x.description, x.quantity, money(x.unit_price), money(x.line_total)]
            for x in invoice.lines
        ],
        [
            ("Subtotal", money(invoice.subtotal)),
            (f"VAT {_percent(invoice.vat_rate)}", money(invoice.vat)),
            (words["total"], money(invoice.total)),
        ],
        style,
    )


def _percent(rate: int) -> str:
    return f"{rate / 100:g}%"


def _write(path, title, facts, header, rows, sums, style) -> None:
    text = getSampleStyleSheet()
    # Layout 1 puts the facts in two columns, the others use one.
    if style == 1:
        padded = [*facts, ("", "")] if len(facts) % 2 else facts
        facts = [(*padded[i], *padded[i + 1]) for i in range(0, len(padded), 2)]
    heading = colors.HexColor(["#1F3A5F", "#FFFFFF", "#DDDDDD"][style])
    items = Table(
        [header, *rows],
        repeatRows=1,
        style=[
            ("BACKGROUND", (0, 0), (-1, 0), heading),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white if style == 0 else colors.black),
            ("LINEBELOW", (0, 0), (-1, -1), 0.4, colors.grey),
            ("ALIGN", (2, 0), (-1, -1), "RIGHT"),
        ]
        + ([("BOX", (0, 0), (-1, -1), 0.8, colors.black)] if style == 2 else []),
    )
    story = [
        Paragraph(title, text["Title"]),
        Table(facts, hAlign="LEFT"),
        Spacer(1, 14),
        items,
        Spacer(1, 10),
    ]
    if sums:
        story.append(Table(sums, hAlign="RIGHT", style=[("ALIGN", (1, 0), (1, -1), "RIGHT")]))
    story += [Spacer(1, 24), Paragraph(FOOTER, text["Italic"])]
    # No creation time and no compression (zlib output differs between machines),
    # so the same input gives the same file everywhere.
    SimpleDocTemplate(
        str(path), pagesize=A4, title=title.title(), invariant=1, pageCompression=0
    ).build(story)
