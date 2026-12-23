import json
from decimal import Decimal
from pathlib import Path

import httpx
import pytest

from invoice_check.models import DeliveryNote, Invoice, PurchaseOrder
from invoice_check.reader import (
    DailyLimit,
    Gemini,
    ReadError,
    parse_money,
    pdf_text,
    request_for,
    request_id,
    to_document,
)

TEXT = """DELIVERY NOTE
Challan No DN-7101
Order Ref PO-2601
Supplier Example Office Mart
Code Item Qty delivered
PEN-BL Ball pen blue, box of 12 120"""


def answer(**line):
    row = {"code": "PEN-BL", "description": "Ball pen blue, box of 12", "quantity": "120"}
    return {
        "number": "DN-7101",
        "po_number": "PO-2601",
        "supplier": "Example Office Mart",
        "lines": [row | line],
    }


def test_copied_text_becomes_a_document():
    note = to_document(DeliveryNote, answer(), TEXT)
    assert (note.number, note.lines[0].quantity) == ("DN-7101", 120)


@pytest.mark.parametrize("quantity", ["12O", "20", "121", "-120", "", None, 120, ["120"]])
def test_values_that_are_not_printed_are_dropped(quantity):
    assert to_document(DeliveryNote, answer(quantity=quantity), TEXT).lines[0].quantity is None


@pytest.mark.parametrize("bad", [{}, {"lines": None}, {"lines": "x"}, {"lines": [None, 5]}])
def test_a_strange_answer_never_crashes(bad):
    assert to_document(DeliveryNote, bad, TEXT).number is None


def test_part_of_an_amount_is_not_accepted():
    text = "Subtotal 1,234.50 VAT 7.5% Total 99.00"
    read = to_document(Invoice, {"subtotal": "234.50", "vat": "7.5", "total": "99.00"}, text)
    assert (read.subtotal, read.total) == (None, 9900)
    assert to_document(Invoice, {"subtotal": "1,234"}, text).subtotal is None


@pytest.mark.parametrize(
    ("printed", "rate"), [("7.5%", 750), ("15%", 1500), ("0%", 0), ("2.25 %", 225), ("15", None)]
)
def test_vat_rate(printed, rate):
    assert to_document(PurchaseOrder, {"vat_rate": printed}, f"VAT {printed}").vat_rate == rate


@pytest.mark.parametrize(
    ("printed", "paisa"),
    [
        ("0.05", 5),
        ("520.00", 52000),
        ("520", 52000),
        ("110,217.20", 11021720),
        ("1,10,217.20", 11021720),
        ("1,50", None),
        ("1.5", None),
        ("12,34", None),
        ("-5.00", None),
        ("$22.50", 2250),
        ("US$ 1,960.00", 196000),
        ("৳520", 52000),
        ("Tk. 520.00", 52000),
        ("520.00 BDT", 52000),
        ("$5 USD", None),
        ("($5.00)", None),
        ("x5.00", None),
        ("abc", None),
        ("৫২০", None),
    ],
)
def test_money(printed, paisa):
    assert parse_money(printed) == paisa


def test_request_id_changes_with_the_text():
    one, two = request_for(Invoice, "a"), request_for(Invoice, "b")
    assert request_id(one) == request_id(request_for(Invoice, "a")) != request_id(two)


def good(answer='{"number": "X"}'):
    parts = [{"text": "thinking", "thought": True}, {"text": answer}]
    usage = {"promptTokenCount": 9, "candidatesTokenCount": 4}
    return httpx.Response(
        200, json={"candidates": [{"content": {"parts": parts}}], "usageMetadata": usage}
    )


def gemini(*responses):
    """A client that gets these responses in turn, and the list of waits it made."""
    queue, waits = list(responses), []

    def handler(request):
        assert request.headers["x-goog-api-key"] == "secret"
        assert "secret" not in str(request.url)
        reply = queue.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    client = Gemini("secret", "m", transport=httpx.MockTransport(handler), sleep=waits.append)
    return client, waits


def test_good_answer():
    client, _ = gemini(good())
    assert client({}) == {"answer": {"number": "X"}, "input_tokens": 9, "output_tokens": 4}


def test_retries_after_temporary_problems():
    slow_down = httpx.Response(429, text='{"retryDelay": "17s"}')
    client, waits = gemini(
        httpx.ConnectError("x"), httpx.Response(503), slow_down, good("not json"), good()
    )
    assert client({})["answer"] == {"number": "X"}
    assert 18 in waits


def test_gives_up_after_too_many_failures():
    client, _ = gemini(*[httpx.Response(500)] * 5)
    with pytest.raises(ReadError, match="server error 500"):
        client({})


def test_daily_limit_and_bad_request_are_not_retried():
    client, _ = gemini(httpx.Response(429, text="GenerateRequestsPerDayPerProject"))
    with pytest.raises(DailyLimit):
        client({})
    client, _ = gemini(httpx.Response(400, text=json.dumps({"error": "bad"})))
    with pytest.raises(ReadError, match="HTTP 400"):
        client({})


def test_pdf_text_keeps_the_columns_apart():
    folder = Path(__file__).parents[1] / "data" / "samples"
    text = pdf_text(folder / "case-028/invoice.pdf")
    assert "SOAP-5 | Liquid soap 5 l | 57 | 735.50 | 41,923.50" in text.splitlines()


@pytest.mark.parametrize(
    ("printed", "quantity"),
    [("2.5", "2.5"), ("2.500", "2.5"), ("1,250", "1250"), ("1,00,000", "100000"), ("0.125", ".125"),
     ("2,5", None), ("2.5 kg", None), ("1.2345", None), (".5", None)],
)  # fmt: skip
def test_quantities(printed, quantity):
    read = to_document(DeliveryNote, answer(quantity=printed), f"PEN {printed}").lines[0].quantity
    assert read == (quantity and Decimal(quantity))
    saved = DeliveryNote.model_validate_json(
        to_document(DeliveryNote, answer(quantity=printed), f"PEN {printed}").model_dump_json()
    )
    assert saved.lines[0].quantity == read


@pytest.mark.parametrize(
    ("copied", "text", "currency"),
    [
        ("$", "Total | $50.00", "USD"),
        ("Tk", "Total | Tk50.00", "BDT"),
        ("BDT", "Currency | BDT Total | 50.00", "BDT"),
        ("USD", "Total | 50.00", None),
        (None, "Total | $50.00", "USD"),
        (None, "Total | 50.00", None),
    ],
)
def test_currency(copied, text, currency):
    total = "$50.00" if copied is None and "$" in text else "50.00"
    assert to_document(Invoice, {"currency": copied, "total": total}, text).currency == currency


def test_two_currencies_are_unclear():
    read = to_document(Invoice, {"total": "$50.00", "vat": "€5.00"}, "VAT €5.00 Total $50.00")
    assert read.currency is None


@pytest.mark.parametrize(
    ("name", "kept"),
    [
        ("Tissue box, large", True),  # broken over two lines, with cells in between
        ("large Tissue box,", False),
        ("Tissue box, small", False),
    ],
)
def test_a_name_over_two_lines(name, kept):
    text = "1 | Tissue box, | 30 | $65.00\nlarge | white"
    row = {"code": None, "description": name, "quantity": "30"}
    line = to_document(DeliveryNote, {"lines": [row]}, text).lines[0]
    assert line.description == (name if kept else None)
