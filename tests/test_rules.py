"""Hand-written cases with the answers worked out by hand."""

import pytest

from invoice_check.models import (
    DeliveryLine,
    DeliveryNote,
    Invoice,
    InvoiceLine,
    IssueCode,
    OrderLine,
    PurchaseOrder,
)
from invoice_check.rules import check_invoice, money, vat_on


def order(**changes):
    lines = (
        OrderLine(code="A1", description="Paper", quantity=10, unit_price=5000),
        OrderLine(code="B2", description="Pen", quantity=4, unit_price=1250),
    )
    base = dict(number="PO-1", supplier="Shop", currency="BDT", vat_rate=1500, lines=lines)
    return PurchaseOrder(**base | changes)


def delivery(a=10, b=4, **changes):
    lines = (
        DeliveryLine(code="A1", description="Paper", quantity=a),
        DeliveryLine(code="B2", description="Pen", quantity=b),
    )
    base = dict(number="DN-1", po_number="PO-1", supplier="Shop", lines=lines)
    return DeliveryNote(**base | changes)


def line(code="A1", quantity=10, unit_price=5000, line_total=50000):
    return InvoiceLine(
        code=code,
        description="Item",
        quantity=quantity,
        unit_price=unit_price,
        line_total=line_total,
    )


PEN = line("B2", 4, 1250, 5000)


def invoice(**changes):
    # 500.00 + 50.00 = 550.00, VAT 15% = 82.50, total 632.50
    base = dict(
        number="INV-001",
        date="2026-12-01",
        po_number="PO-1",
        delivery_number="DN-1",
        supplier="Shop",
        currency="BDT",
        vat_rate=1500,
        lines=(line(), PEN),
        subtotal=55000,
        vat=8250,
        total=63250,
    )
    return Invoice(**base | changes)


def codes(inv=None, po=None, dn=None, earlier=()):
    return check_invoice(inv or invoice(), po or order(), dn or delivery(), earlier).codes


def test_clean_invoice_passes():
    assert check_invoice(invoice(), order(), delivery()).passed


def test_item_split_over_two_lines_passes():
    split = (line(quantity=6, line_total=30000), line(quantity=4, line_total=20000), PEN)
    assert codes(invoice(lines=split)) == set()


def test_split_lines_cannot_hide_an_over_bill():
    split = (line(quantity=6, line_total=30000), line(quantity=4, line_total=20000), PEN)
    assert codes(invoice(lines=split), dn=delivery(a=9)) == {IssueCode.OVER_DELIVERED}


@pytest.mark.parametrize("agreed", [4999, 5001])
def test_price_one_paisa_off(agreed):
    lines = (
        OrderLine(code="A1", description="Paper", quantity=10, unit_price=agreed),
        order().lines[1],
    )
    assert codes(po=order(lines=lines)) == {IssueCode.PRICE_MISMATCH}


def test_same_item_ordered_at_two_prices_is_unclear():
    extra = OrderLine(code="A1", description="Paper", quantity=5, unit_price=6000)
    assert codes(po=order(lines=(*order().lines, extra))) == {IssueCode.PRICE_MISMATCH}


def test_billed_more_than_delivered():
    result = check_invoice(invoice(), order(), delivery(a=9))
    assert [issue.message for issue in result.issues] == ["A1: 10 billed, 9 delivered"]


def test_delivered_and_billed_more_than_ordered():
    lines = (
        OrderLine(code="A1", description="Paper", quantity=8, unit_price=5000),
        order().lines[1],
    )
    assert codes(po=order(lines=lines)) == {IssueCode.OVER_ORDERED}


def test_part_deliveries_are_added_up():
    def part(quantity, total):
        lines = (line(quantity=quantity, line_total=total),)
        return invoice(number="INV-000", delivery_number="DN-0", lines=lines)

    second = invoice(
        lines=(line(quantity=6, line_total=30000),), subtotal=30000, vat=4500, total=34500
    )
    assert codes(second, earlier=[part(4, 20000)]) == set()
    result = check_invoice(second, order(), delivery(), [part(5, 25000)])
    assert [i.message for i in result.issues] == ["A1: 6 billed and 5 on earlier bills, 10 ordered"]


def test_item_not_ordered():
    assert codes(po=order(lines=order().lines[:1])) == {IssueCode.NOT_ORDERED}


@pytest.mark.parametrize(
    "changes",
    [
        {"lines": (line(line_total=50001), PEN), "subtotal": 55001, "total": 63251},
        {"subtotal": 55100, "vat": 8265, "total": 63365},
        {"vat": 8251, "total": 63251},
        {"total": 63249},
    ],
    ids=["line", "subtotal", "vat", "total"],
)
def test_wrong_totals(changes):
    result = check_invoice(invoice(**changes), order(), delivery())
    assert [issue.code for issue in result.issues] == [IssueCode.WRONG_TOTAL]


def test_vat_rate_differs_from_order():
    assert codes(po=order(vat_rate=500)) == {IssueCode.VAT_RATE_MISMATCH}


@pytest.mark.parametrize("number", ["INV-001", "inv 001", "INV/001", "INV-999"])
def test_duplicate_by_number_or_delivery_note(number):
    assert codes(earlier=[invoice(number=number)]) == {IssueCode.DUPLICATE}


def test_duplicate_number_with_another_delivery_note():
    assert codes(earlier=[invoice(delivery_number="DN-2")]) == {IssueCode.DUPLICATE}


@pytest.mark.parametrize(
    "changes",
    [{"supplier": "Other shop"}, {"number": "INV-002", "delivery_number": "DN-2"}],
    ids=["same number from another supplier", "next part delivery"],
)
def test_not_a_duplicate(changes):
    assert IssueCode.DUPLICATE not in codes(earlier=[invoice(**changes)])


@pytest.mark.parametrize(
    "documents",
    [
        {"inv": invoice(po_number="PO-2")},
        {"inv": invoice(delivery_number="DN-2")},
        {"inv": invoice(currency="USD")},
        {"dn": delivery(po_number="PO-2")},
        {"dn": delivery(supplier="Other shop")},
        {"po": order(supplier="Other shop")},
    ],
)
def test_documents_that_do_not_belong_together(documents):
    assert codes(**documents) == {IssueCode.WRONG_DOCUMENT}


@pytest.mark.parametrize("field", [name for name in Invoice.model_fields if name != "freight"])
def test_any_missing_invoice_field_goes_to_review(field):
    empty = () if field == "lines" else None
    assert codes(invoice(**{field: empty})) == {IssueCode.UNREADABLE}


@pytest.mark.parametrize("field", InvoiceLine.model_fields)
def test_any_missing_line_field_goes_to_review(field):
    # A code or a name is enough, so remove both.
    both = {"code": None, "description": None}
    gone = both if field in both else {field: None}
    broken = line().model_copy(update=gone)
    assert codes(invoice(lines=(broken, PEN))) == {IssueCode.UNREADABLE}


@pytest.mark.parametrize("quantity", [0, -1])
def test_quantity_must_be_positive(quantity):
    assert codes(invoice(lines=(line(quantity=quantity), PEN))) == {IssueCode.UNREADABLE}


def test_unreadable_order_or_delivery_goes_to_review():
    assert codes(po=order(vat_rate=None)) == {IssueCode.UNREADABLE}
    assert codes(dn=delivery(lines=())) == {IssueCode.UNREADABLE}


def test_unreadable_duplicate_reports_both():
    found = codes(invoice(total=None), earlier=[invoice()])
    assert found == {IssueCode.UNREADABLE, IssueCode.DUPLICATE}


def test_money_and_vat_rounding():
    assert money(1234567) == "12,345.67"
    assert money(5) == "0.05"
    assert vat_on(10, 500) == 1  # 0.5 paisa rounds up
    assert vat_on(9, 500) == 0


# Part quantities


def test_part_quantities():
    def papers(ordered, came, billed, total):
        po = order(
            lines=(OrderLine(code="R", description="Rice", quantity=ordered, unit_price=6555),)
        )
        dn = delivery(lines=(DeliveryLine(code="R", description="Rice", quantity=came),))
        bill = invoice(
            lines=(line("R", billed, 6555, total),),
            subtotal=total,
            vat=vat_on(total, 1500),
            total=total + vat_on(total, 1500),
        )
        return bill, po, dn

    assert codes(*papers(2.5, 2.5, 2.5, 16388)) == set()  # 163.875 rounds up to 163.88
    assert codes(*papers(2.5, 2.5, 2.5, 16387)) == {IssueCode.WRONG_TOTAL}
    result = check_invoice(*papers(2.5, 2.499, 2.5, 16388))
    assert [i.message for i in result.issues] == ["R: 2.5 billed, 2.499 delivered"]


def test_split_part_quantities_add_up_exactly():
    parts = (line(quantity=0.1, line_total=500), line(quantity=0.2, line_total=1000), PEN)
    bill = invoice(lines=parts, subtotal=6500, vat=975, total=7475)
    assert codes(bill, dn=delivery(a=0.3)) == set()


# Items without a code


def named(document, **codes_by_name):
    """The same paper with codes changed. By default no line has a code."""
    lines = tuple(
        x.model_copy(update={"code": codes_by_name.get(x.description)}) for x in document.lines
    )
    return document.model_copy(update={"lines": lines})


def by_name():
    lines = tuple(
        x.model_copy(update={"description": name})
        for x, name in zip(invoice().lines, ("paper ", "PEN"), strict=True)
    )
    return named(invoice(lines=lines))


def test_items_without_codes_are_matched_by_name():
    assert codes(by_name(), named(order()), named(delivery())) == set()
    assert codes(by_name(), order(), delivery()) == set()  # only the bill has no codes
    assert codes(by_name(), named(order()), delivery()) == set()
    found = check_invoice(by_name(), order(), delivery(a=9))
    assert [issue.message for issue in found.issues] == ["paper : 10 billed, 9 delivered"]


def test_a_name_with_two_codes_goes_to_review():
    twin = OrderLine(code="A9", description="Paper", quantity=10, unit_price=5000)
    found = codes(by_name(), order(lines=(*order().lines, twin)), named(delivery()))
    assert IssueCode.NOT_ORDERED in found


@pytest.mark.parametrize(
    ("ordered", "billed"), [("Cable 2.5 mm", "Cable 25 mm"), ("Bolt M8", "Bolt M 8x")]
)
def test_similar_names_are_not_the_same_item(ordered, billed):
    po = order(lines=(OrderLine(code=None, description=ordered, quantity=10, unit_price=5000),))
    dn = delivery(lines=(DeliveryLine(code=None, description=ordered, quantity=10),))
    item = line(code=None).model_copy(update={"description": billed})
    bill = invoice(lines=(item,), subtotal=50000, vat=7500, total=57500)
    assert codes(bill, po, dn) == {IssueCode.NOT_ORDERED, IssueCode.OVER_DELIVERED}


def test_codes_keep_the_point_in_numbers():
    po = order(lines=(OrderLine(code="C-1.5", description="x", quantity=10, unit_price=5000),))
    dn = delivery(lines=(DeliveryLine(code="c 1.5", description="y", quantity=10),))
    bill = invoice(lines=(line(code="C1.5"),), subtotal=50000, vat=7500, total=57500)
    assert codes(bill, po, dn) == set()
    bill = bill.model_copy(update={"lines": (line(code="C15"),)})
    assert codes(bill, po, dn) == {IssueCode.NOT_ORDERED, IssueCode.OVER_DELIVERED}


@pytest.mark.parametrize(
    ("short", "same"),
    [
        ("Example Paper House", True),
        ("Example Paper", True),
        ("EXAMPLE PAPER...", True),
        ("Example Paper Ho…", True),
        ("Example Paint Ho…", False),
        ("Exam…", False),
        ("Example", False),
        ("Example Paint", False),
        ("Paper House", False),
    ],
)
def test_a_delivery_note_may_cut_the_supplier_name_short(short, same):
    full = "Example Paper House"
    found = codes(invoice(supplier=full), order(supplier=full), delivery(supplier=short))
    assert found == (set() if same else {IssueCode.WRONG_DOCUMENT})


def test_the_order_must_show_the_full_supplier_name():
    long, short = "Example Paper House", "Example Paper"
    found = codes(invoice(supplier=long), order(supplier=short), delivery(supplier=long))
    assert found == {IssueCode.WRONG_DOCUMENT}


@pytest.mark.parametrize(
    ("charged", "agreed", "expected"),
    [
        (3000, 3000, set()),
        (2000, 3000, set()),
        (3000, None, {IssueCode.FREIGHT}),
        (3001, 3000, {IssueCode.FREIGHT}),
        (None, 3000, set()),
        (0, None, set()),
    ],
)
def test_delivery_charge(charged, agreed, expected):
    bill = invoice(freight=charged, total=63250 + (charged or 0))
    assert codes(bill, order(freight=agreed)) == expected


def test_a_charge_that_was_not_read_makes_the_total_wrong():
    assert codes(invoice(total=66250), order(freight=3000)) == {IssueCode.WRONG_TOTAL}


@pytest.mark.parametrize(
    ("vat", "expected"), [(8250, set()), (8700, set()), (8500, {IssueCode.WRONG_TOTAL})]
)
def test_vat_may_include_the_delivery_charge(vat, expected):
    # 15% of 550.00 is 82.50, and of 580.00 it is 87.00.
    bill = invoice(freight=3000, vat=vat, total=55000 + 3000 + vat)
    assert codes(bill, order(freight=3000)) == expected
