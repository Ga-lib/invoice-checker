from pathlib import Path

from invoice_check.evaluate import FILES, failures, score_cases
from invoice_check.reader import pdf_text, to_document
from invoice_check.rules import money
from invoice_check.samples import load_cases

FOLDER = Path(__file__).parents[1] / "data" / "samples"
CASES = load_cases(FOLDER)


def as_printed(document) -> dict:
    """What a perfect reader would copy from the PDF."""

    def show(name, value):
        if name == "lines":
            return [as_printed(line) for line in value]
        if name == "vat_rate":
            return f"{value / 100:g}%"
        return (
            value if isinstance(value, str) else str(value) if name == "quantity" else money(value)
        )

    return {name: None if value is None else show(name, value) for name, value in document}


def perfect() -> dict:
    return {
        case.id: {
            name: to_document(
                kind, as_printed(getattr(case, name)), pdf_text(FOLDER / case.id / f"{name}.pdf")
            )
            for name, kind in FILES.items()
        }
        for case in CASES
    }


READ = perfect()


def test_a_perfect_reader_gets_a_perfect_score():
    score = score_cases(CASES, READ)
    assert score.correct == score.fields > 5000
    assert (score.cases, score.bad, score.caught, score.clean) == (100, 55, 55, 45)
    assert not score.bad_passed and not score.false_alarms


def test_a_missing_value_counts_as_unread_and_goes_to_review():
    case = next(case for case in CASES if not case.expected)
    invoice = READ[case.id]["invoice"].model_copy(update={"total": None})
    score = score_cases([case], {case.id: READ[case.id] | {"invoice": invoice}})
    assert (score.unread, score.wrong, score.false_alarms) == (1, 0, [case.id])


def test_a_reader_that_corrects_the_invoice_lets_a_bad_one_pass():
    case = next(case for case in CASES if case.note.startswith("The total amount"))
    right = case.invoice.subtotal + case.invoice.vat
    invoice = READ[case.id]["invoice"].model_copy(update={"total": right})
    score = score_cases([case], {case.id: READ[case.id] | {"invoice": invoice}})
    assert (score.wrong, score.caught, score.bad_passed) == (1, 0, [case.id])


def test_missing_and_extra_lines_are_counted():
    case = next(case for case in CASES if not case.expected)
    invoice = READ[case.id]["invoice"]
    for lines in (invoice.lines[:-1], (*invoice.lines, invoice.lines[0])):
        changed = READ[case.id] | {"invoice": invoice.model_copy(update={"lines": lines})}
        score = score_cases([case], {case.id: changed})
        assert score.unread + score.wrong == 5


def test_cases_that_were_not_read_are_left_out():
    assert score_cases(CASES, {CASES[0].id: READ[CASES[0].id]}).cases == 1


def test_the_gate():
    assert failures(score_cases(CASES, READ), 100) == []
    assert "only 1 of 100" in failures(score_cases(CASES, {CASES[0].id: READ[CASES[0].id]}), 100)[0]
    bad = next(case for case in CASES if case.note.startswith("The total amount"))
    right = bad.invoice.subtotal + bad.invoice.vat
    fixed = READ[bad.id]["invoice"].model_copy(update={"total": right})
    reasons = failures(score_cases(CASES, READ | {bad.id: READ[bad.id] | {"invoice": fixed}}), 100)
    assert reasons == ["a bad invoice passed"]
