"""Makes the sample documents and the answer key.

    python -m invoice_check.samples data/samples
    python -m invoice_check.samples data/holdout 7

The answer key is written from the mistakes planted here. It never uses the rules,
so the rules can be tested against it.
"""

import json
import random
import sys
from datetime import date, timedelta
from pathlib import Path

from pydantic import TypeAdapter

from .models import (
    DeliveryLine,
    DeliveryNote,
    Invoice,
    InvoiceLine,
    IssueCode,
    Model,
    OrderLine,
    PurchaseOrder,
)
from .pdf import write_pdfs

SEED = 2026
SUPPLIERS = [
    "Example Paper House",
    "Example Office Mart",
    "Example Power Supply",
    "Example Packaging Works",
    "Example Clean Traders",
    "Example Hardware Point",
]
# Item code, description, price in paisa.
CATALOGUE = [
    ("PPR-A4", "A4 paper 80 gsm, ream", 52000),
    ("PEN-BL", "Ball pen blue, box of 12", 14450),
    ("INK-BK", "Printer ink black", 118000),
    ("FIL-LG", "Lever arch file", 21575),
    ("LED-12", "LED bulb 12 W", 27500),
    ("CBL-3M", "Extension cable 3 m", 64000),
    ("BOX-M", "Carton box, medium", 3825),
    ("TAP-CL", "Packing tape, clear", 8990),
    ("SOAP-5", "Liquid soap 5 l", 73550),
    ("TIS-BX", "Tissue box", 6500),
    ("GLV-L", "Work gloves, large", 18025),
    ("SCR-ST", "Screwdriver set", 95000),
]
PLAN = [
    *["clean"] * 45,
    *["price"] * 10,
    *["quantity"] * 10,
    *["not_ordered"] * 10,
    *["totals"] * 10,
    *["duplicate"] * 10,
    *["price_and_quantity"] * 5,
]


class Case(Model):
    id: str
    order: PurchaseOrder
    delivery: DeliveryNote
    invoice: Invoice
    expected: tuple[IssueCode, ...]
    note: str


def make_cases(seed: int = SEED) -> list[Case]:
    rng = random.Random(seed)
    plan = PLAN[:]
    rng.shuffle(plan)
    # A duplicate needs an earlier clean invoice to copy.
    originals_needed = plan.index("clean")
    plan[0], plan[originals_needed] = plan[originals_needed], plan[0]

    cases: list[Case] = []
    originals: list[Case] = []
    variant = dict.fromkeys(PLAN, 0)
    for number, kind in enumerate(plan, 1):
        turn = variant[kind]
        variant[kind] += 1
        case = (
            _duplicate(rng, number, turn, rng.choice(originals))
            if kind == "duplicate"
            else _case(rng, number, kind, turn)
        )
        cases.append(case)
        if kind == "clean":
            originals.append(case)
    return cases


def _case(rng: random.Random, number: int, kind: str, turn: int) -> Case:
    supplier = rng.choice(SUPPLIERS)
    rate = rng.choice([0, 500, 750, 1500])
    items = rng.sample(CATALOGUE, rng.randint(2, 6))
    ordered = [rng.randint(5, 60) for _ in items]
    delivered = ordered[:]
    billed = ordered[:]
    prices = [price for _, _, price in items]
    expected: list[IssueCode] = []
    note = "No mistake"

    if kind == "clean" and turn % 3 == 1:
        delivered[0] = billed[0] = rng.randint(1, ordered[0] - 1)
        note = "No mistake. Part delivery, billed correctly"

    target = rng.randrange(len(items))
    if kind in ("price", "price_and_quantity"):
        change = [100, 1, -500, prices[target] // 10, prices[target]][turn % 5]
        prices[target] += change
        expected.append(IssueCode.PRICE_MISMATCH)
        note = f"{items[target][0]} price changed by {change} paisa"
    if kind in ("quantity", "price_and_quantity"):
        short = rng.randrange(len(items))
        missing = [1, delivered[short] // 2, delivered[short]][turn % 3]
        delivered[short] -= missing
        expected.append(IssueCode.OVER_DELIVERED)
        note += f". {items[short][0]} has {missing} fewer delivered than billed"

    order_lines = [
        OrderLine(code=code, description=text, quantity=quantity, unit_price=price)
        for (code, text, price), quantity in zip(items, ordered, strict=True)
    ]
    arrived = [
        (code, text, quantity)
        for (code, text, _), quantity in zip(items, delivered, strict=True)
        if quantity
    ]
    rows = [
        (code, text, quantity, price)
        for (code, text, _), quantity, price in zip(items, billed, prices, strict=True)
    ]

    if kind == "clean" and turn % 3 == 2:
        code, text, quantity, price = rows.pop()
        rows += [(code, text, 1, price), (code, text, quantity - 1, price)]
        note = "No mistake. One item is split over two lines"
    if kind == "not_ordered":
        used = {code for code, _, _ in items}
        code, text, price = rng.choice([item for item in CATALOGUE if item[0] not in used])
        quantity = rng.randint(1, 10)
        rows.insert(rng.randint(0, len(rows)), (code, text, quantity, price))
        expected.append(IssueCode.NOT_ORDERED)
        note = f"{code} was never ordered"
        if turn % 2:
            arrived.append((code, text, quantity))
            note += " but was delivered"
        else:
            expected.append(IssueCode.OVER_DELIVERED)
            note += " and was not delivered"

    amounts = [quantity * price for _, _, quantity, price in rows]
    wrong_part = ["line", "subtotal", "vat", "total"][turn % 4] if kind == "totals" else ""
    # Later amounts are worked out from the wrong one, so only one sum is broken.
    error = rng.choice([1, 100, 5000, 90000])
    if wrong_part == "line":
        amounts[0] += error
    subtotal = sum(amounts) + (error if wrong_part == "subtotal" else 0)
    vat = int(subtotal * rate / 10_000 + 0.5) + (error if wrong_part == "vat" else 0)
    total = subtotal + vat + (error if wrong_part == "total" else 0)
    if wrong_part:
        expected.append(IssueCode.WRONG_TOTAL)
        note = f"The {wrong_part} amount is {error} paisa too high"

    order_number, delivery_number = f"PO-{2600 + number}", f"DN-{7100 + number}"
    return Case(
        id=f"case-{number:03d}",
        order=PurchaseOrder(
            number=order_number,
            supplier=supplier,
            currency="BDT",
            vat_rate=rate,
            lines=tuple(order_lines),
        ),
        delivery=DeliveryNote(
            number=delivery_number,
            po_number=order_number,
            supplier=supplier,
            lines=tuple(
                DeliveryLine(code=code, description=text, quantity=quantity)
                for code, text, quantity in arrived
            ),
        ),
        invoice=Invoice(
            number=f"INV-{4300 + number}",
            date=(date(2026, 9, 1) + timedelta(days=number)).isoformat(),
            po_number=order_number,
            delivery_number=delivery_number,
            supplier=supplier,
            currency="BDT",
            vat_rate=rate,
            lines=tuple(
                InvoiceLine(
                    code=code,
                    description=text,
                    quantity=quantity,
                    unit_price=price,
                    line_total=sum_,
                )
                for (code, text, quantity, price), sum_ in zip(rows, amounts, strict=True)
            ),
            subtotal=subtotal,
            vat=vat,
            total=total,
        ),
        expected=tuple(expected),
        note=note.removeprefix("No mistake. ") if expected else note,
    )


def _duplicate(rng: random.Random, number: int, turn: int, original: Case) -> Case:
    old = original.invoice.number
    new_date = (date(2026, 9, 1) + timedelta(days=number)).isoformat()
    changes = [
        {},
        {"number": old.replace("-", " ").lower(), "date": new_date},
        {"number": f"INV-{4300 + number}", "date": new_date},
    ][turn % 3]
    return original.model_copy(
        update={
            "id": f"case-{number:03d}",
            "invoice": original.invoice.model_copy(update=changes),
            "expected": (IssueCode.DUPLICATE,),
            "note": f"Repeats the bill in {original.id}",
        }
    )


def load_cases(folder: Path) -> list[Case]:
    return TypeAdapter(list[Case]).validate_json((folder / "cases.json").read_bytes())


def main() -> None:
    folder = Path(sys.argv[1])
    cases = make_cases(int(sys.argv[2]) if len(sys.argv) > 2 else SEED)
    folder.mkdir(parents=True, exist_ok=True)
    data = [case.model_dump(mode="json") for case in cases]
    (folder / "cases.json").write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
    for index, case in enumerate(cases):
        write_pdfs(folder / case.id, case.order, case.delivery, case.invoice, style=index % 3)
    print(f"{len(cases)} cases written to {folder}")


if __name__ == "__main__":
    main()
