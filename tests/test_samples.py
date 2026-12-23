from collections import Counter
from pathlib import Path

import pdfplumber
import pytest

from invoice_check.models import IssueCode
from invoice_check.rules import check_invoice, money
from invoice_check.samples import load_cases, make_cases

FOLDER = Path(__file__).parents[1] / "data" / "samples"
CASES = load_cases(FOLDER)


def test_saved_samples_match_the_generator():
    assert make_cases() == CASES


def test_sample_mix():
    assert len(CASES) == 100
    assert sum(not case.expected for case in CASES) == 45
    planted = Counter(code for case in CASES for code in case.expected)
    for code in (
        IssueCode.PRICE_MISMATCH,
        IssueCode.OVER_DELIVERED,
        IssueCode.NOT_ORDERED,
        IssueCode.WRONG_TOTAL,
        IssueCode.DUPLICATE,
    ):
        assert planted[code] >= 10


@pytest.mark.parametrize("index", range(len(CASES)), ids=[case.id for case in CASES])
def test_rules_find_exactly_the_planted_mistakes(index):
    case = CASES[index]
    earlier = [other.invoice for other in CASES[:index]]
    result = check_invoice(case.invoice, case.order, case.delivery, earlier)
    assert result.codes == set(case.expected), case.note


@pytest.mark.parametrize("case", CASES, ids=[case.id for case in CASES])
def test_pdfs_show_the_same_values_as_the_data(case):
    def words(name):
        with pdfplumber.open(FOLDER / case.id / f"{name}.pdf") as pdf:
            return Counter(" ".join(page.extract_text() for page in pdf.pages).split())

    invoice, order, delivery = words("invoice"), words("order"), words("delivery")
    for line in case.invoice.lines:
        row = (line.code, str(line.quantity), money(line.unit_price), money(line.line_total))
        assert not Counter(row) - invoice
    for amount in (case.invoice.subtotal, case.invoice.vat, case.invoice.total):
        assert money(amount) in invoice
    assert not Counter(case.invoice.number.split()) - invoice
    for reference in (case.invoice.po_number, case.invoice.delivery_number, case.invoice.date):
        assert reference in invoice
    for line in case.order.lines:
        assert not Counter((line.code, str(line.quantity), money(line.unit_price))) - order
    for line in case.delivery.lines:
        assert not Counter((line.code, str(line.quantity))) - delivery
