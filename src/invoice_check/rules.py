"""Compares an invoice with its purchase order, delivery note and earlier invoices."""

import re
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from decimal import ROUND_HALF_UP, Decimal

from .models import DeliveryNote, Invoice, Issue, IssueCode, PurchaseOrder, Result


def check_invoice(
    invoice: Invoice,
    order: PurchaseOrder,
    delivery: DeliveryNote,
    earlier: Iterable[Invoice] = (),
) -> Result:
    """Return every problem found. No problems means the invoice passes."""
    earlier = list(earlier)
    issues = list(_duplicates(invoice, earlier))
    unreadable = [
        *_unreadable("invoice", invoice),
        *_unreadable("purchase order", order),
        *_unreadable("delivery note", delivery),
    ]
    if unreadable:
        # The other rules need every value, so stop here and let a person look.
        return Result(issues=(*unreadable, *issues))

    issues += _wrong_documents(invoice, order, delivery)
    key = _item_keys(invoice, order, delivery)
    # A repeated bill is flagged already. Adding it to itself would only repeat the problem.
    before = Counter() if issues else _billed_before(invoice, earlier, key)
    issues += _lines(invoice, order, delivery, before, key)
    issues += _totals(invoice)
    return Result(issues=tuple(issues))


def money(paisa: int) -> str:
    sign = "-" if paisa < 0 else ""
    return f"{sign}{abs(paisa) // 100:,}.{abs(paisa) % 100:02d}"


def vat_on(subtotal: int, rate: int) -> int:
    """VAT rounded half up to the nearest paisa."""
    return (subtotal * rate + 5_000) // 10_000


def amount(quantity: Decimal, unit_price: int) -> int:
    """Line amount rounded half up to the nearest paisa."""
    return int((quantity * unit_price).quantize(Decimal(1), ROUND_HALF_UP))


def _key(text: str) -> str:
    """'INV-001', 'inv 001' and 'INV/001' are the same reference."""
    return re.sub(r"[\W_]+", "", text).casefold()


def _same_start(left: str, right: str) -> bool:
    """A delivery note often cuts a long name short: "Example Paper" for "Example Paper House".

    The order still has to show the full name, and the order and delivery numbers must match.
    """
    for cut, full in ((left, right), (right, left)):
        start = re.sub(r"\s*(?:…|\.\.\.)$", "", cut)
        if start != cut and len(start) >= 8 and full.casefold().startswith(start.casefold()):
            return True
    short, long = sorted((re.findall(r"\w+", x.casefold()) for x in (left, right)), key=len)
    return len(short) >= 2 and long[: len(short)] == short


def _name(line) -> str:
    return " ".join((line.description or "").casefold().split())


def _code(line) -> str:
    """Keeps the point in numbers, so size 1.5 and size 15 stay two items."""
    return re.sub(r"(?<!\d)\.|\.(?!\d)|[^\w.]|_", "", line.code or "").casefold()


def _item_keys(*documents) -> Callable:
    """How to tell that two lines are the same item: by code, or else by the exact name.

    If one paper has codes and another only names, the paper with both links them.
    """
    codes: dict[str, set[str]] = {}
    for document in documents:
        for line in document.lines:
            if _code(line) and _name(line):
                codes.setdefault(_name(line), set()).add(_code(line))

    def key(line) -> str:
        if _code(line):
            return _code(line)
        known = codes.get(_name(line), set())
        # A name with two codes is unclear. It then matches nothing and goes to review.
        return next(iter(known)) if len(known) == 1 else f"name:{_name(line)}"

    return key


def _label(line) -> str:
    return line.code or line.description


def _unreadable(name: str, document: Invoice | PurchaseOrder | DeliveryNote) -> Iterator[Issue]:
    def issue(where: str) -> Issue:
        return Issue(code=IssueCode.UNREADABLE, message=f"{name}: {where}")

    if not document.lines:
        yield issue("no item lines")
    parts = [("", document)] + [(f"line {i} ", x) for i, x in enumerate(document.lines, 1)]
    for prefix, part in parts:
        for field, value in part:
            if field == "freight" and value is None:
                continue  # no such charge. If one was not read, the total is wrong
            if field == "code" and not _code(part) and _name(part):
                continue  # the name is enough
            if field == "description" and not _name(part) and _code(part):
                continue  # so is the code
            label = prefix + field.replace("_", " ")
            if value is None or (isinstance(value, str) and not _key(value)):
                yield issue(f"{label} is missing")
            elif isinstance(value, int | Decimal) and (
                value < 0 or (field == "quantity" and value == 0)
            ):
                yield issue(f"{label} is not valid ({value})")


def _duplicates(invoice: Invoice, earlier: Iterable[Invoice]) -> Iterator[Issue]:
    def same(field: str, other: Invoice) -> bool:
        mine, theirs = getattr(invoice, field), getattr(other, field)
        return bool(mine and theirs and _key(mine) and _key(mine) == _key(theirs))

    for other in earlier:
        if not same("supplier", other):
            continue
        if same("number", other):
            reason = "the same invoice number"
        elif same("delivery_number", other):
            reason = f"the same delivery note {other.delivery_number}"
        else:
            continue
        yield Issue(
            code=IssueCode.DUPLICATE,
            message=f"{reason} was already billed on invoice {other.number}",
        )
        return


def _billed_before(invoice: Invoice, earlier: list[Invoice], key: Callable) -> Counter:
    """Quantities on earlier bills from the same supplier for the same order."""
    totals = Counter()
    for other in earlier:
        if (
            other.supplier
            and other.po_number
            and _key(other.supplier) == _key(invoice.supplier)
            and _key(other.po_number) == _key(invoice.po_number)
        ):
            totals += _quantities((x for x in other.lines if _label(x) and x.quantity), key)
    return totals


def _wrong_documents(
    invoice: Invoice, order: PurchaseOrder, delivery: DeliveryNote
) -> Iterator[Issue]:
    pairs = [
        ("order number", invoice.po_number, "purchase order", order.number),
        ("delivery number", invoice.delivery_number, "delivery note", delivery.number),
        ("supplier", invoice.supplier, "purchase order", order.supplier),
        ("currency", invoice.currency, "purchase order", order.currency),
        ("order number", order.number, "delivery note", delivery.po_number),
    ]
    if not _same_start(invoice.supplier, delivery.supplier):
        pairs.append(("supplier", invoice.supplier, "delivery note", delivery.supplier))
    for field, left, document, right in pairs:
        if _key(left) != _key(right):
            yield Issue(
                code=IssueCode.WRONG_DOCUMENT,
                message=f"{field} {left} does not match the {document} ({right})",
            )


def _lines(
    invoice: Invoice, order: PurchaseOrder, delivery: DeliveryNote, before: Counter, key: Callable
) -> Iterator[Issue]:
    prices: dict[str, set[int]] = {}
    for line in order.lines:
        prices.setdefault(key(line), set()).add(line.unit_price)

    for line in invoice.lines:
        agreed = prices.get(key(line))
        if agreed is None:
            yield Issue(
                code=IssueCode.NOT_ORDERED,
                message=f"{_label(line)} is not in the purchase order",
            )
        elif agreed != {line.unit_price}:
            # An order that lists one item at two prices is unclear, so it is flagged too.
            expected = " or ".join(money(price) for price in sorted(agreed))
            yield Issue(
                code=IssueCode.PRICE_MISMATCH,
                message=f"{_label(line)} is billed at {money(line.unit_price)}, "
                f"ordered at {expected}",
            )

    ordered, delivered = _quantities(order.lines, key), _quantities(delivery.lines, key)
    for item, billed in _quantities(invoice.lines, key).items():
        label = next(_label(line) for line in invoice.lines if key(line) == item)
        if billed > delivered[item]:
            yield Issue(
                code=IssueCode.OVER_DELIVERED,
                message=f"{label}: {billed} billed, {delivered[item]} delivered",
            )
        if item in ordered and billed + before[item] > ordered[item]:
            past = f" and {before[item]} on earlier bills" if before[item] else ""
            yield Issue(
                code=IssueCode.OVER_ORDERED,
                message=f"{label}: {billed} billed{past}, {ordered[item]} ordered",
            )

    if invoice.vat_rate != order.vat_rate:
        yield Issue(
            code=IssueCode.VAT_RATE_MISMATCH,
            message=f"VAT is {invoice.vat_rate / 100:g}%, ordered at {order.vat_rate / 100:g}%",
        )

    charged, agreed = invoice.freight or 0, order.freight or 0
    if charged > agreed:
        allowed = f"the order allows {money(agreed)}" if agreed else "the order has none"
        yield Issue(
            code=IssueCode.FREIGHT,
            message=f"Delivery charge of {money(charged)}, {allowed}",
        )


def _quantities(lines: Iterable, key: Callable) -> Counter:
    """Total quantity per item, because one item can be split over several lines."""
    totals = Counter()
    for line in lines:
        totals[key(line)] += line.quantity
    return totals


def _totals(invoice: Invoice) -> Iterator[Issue]:
    checks = [
        (f"{_label(line)} line total", line.line_total, amount(line.quantity, line.unit_price))
        for line in invoice.lines
    ]
    freight = invoice.freight or 0
    vat = vat_on(invoice.subtotal, invoice.vat_rate)
    if invoice.vat == vat_on(invoice.subtotal + freight, invoice.vat_rate):
        vat = invoice.vat  # some sellers also add VAT to the delivery charge
    checks += [
        ("subtotal", invoice.subtotal, sum(line.line_total for line in invoice.lines)),
        ("VAT", invoice.vat, vat),
        ("total", invoice.total, invoice.subtotal + freight + invoice.vat),
    ]
    for label, stated, correct in checks:
        if stated != correct:
            yield Issue(
                code=IssueCode.WRONG_TOTAL,
                message=f"{label} says {money(stated)}, should be {money(correct)}",
            )
