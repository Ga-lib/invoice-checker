# invoice-check

Checks a supplier invoice against the purchase order and the delivery note.
Clean invoices pass. Doubtful ones go to a person, with the reason.

**[Open the live demo](https://invoice-check-kutc.onrender.com)** and choose "Try it with
sample bills". The first visit can take a minute, because the free server sleeps.

![A bill that needs review. The wrong price and quantity are marked in red.](docs/images/review.png)

The AI only copies text from the PDF. Code turns it into numbers, drops anything that is not
printed in the PDF, and makes every decision.

## What is in it
- Upload of three PDFs or photos, with a queue that survives a restart and tries again after a failure
- A person can fix a value that was read wrongly, and the bill is checked again
- A public website, and an app that can be installed on a phone or a computer
- A dashboard, and a review screen that marks what is wrong, with approve and reject
- Logins with three roles, and a history that cannot be edited. An admin can delete a whole bill
- Demo visitors see the sample bills only, never the real ones
- Cost and speed for each invoice, and the list of bills as a file for Excel
- Tests on every push, and a check that stops a version that reads worse

```
browser -> FastAPI -> Postgres (invoices, files, queue, history)
                         |
                       worker -> Gemini reads the text -> rules decide -> passed / needs review
```

## What it checks
| Problem | Example |
|---|---|
| Wrong price | Billed at 530.00, ordered at 520.00 |
| Wrong VAT rate | 15% billed, 5% agreed |
| More than delivered | 10 billed, 9 delivered |
| More than ordered | 10 billed, 8 ordered |
| Item not ordered | The item is not in the purchase order |
| Wrong totals | Line, subtotal, VAT or total does not add up |
| Repeated bill | Same bill number or delivery note, same supplier |
| Wrong documents | The three papers do not belong together |
| Unreadable | A value is missing or not valid |

Money is stored as whole paisa, so there are no rounding surprises.

## Sample data
`data/samples` has 100 made-up cases (45 clean, 55 with mistakes). Each has three PDFs in one of
three layouts. `cases.json` holds the correct values and the planted mistakes.

## Run it
```
docker build -t invoice-check .
docker run -p 8000:8000 -e DEMO=1 -e COOKIE_SECURE=0 -e DATABASE_URL=postgresql://... invoice-check
```
Open http://localhost:8000 and choose "Try it with sample bills". The samples need no AI key.

| Setting | Meaning |
|---|---|
| `DATABASE_URL` | Postgres address. Required |
| `NEON_DATABASE_URL` | Used instead of `DATABASE_URL` when it is set |
| `GEMINI_API_KEY` | Needed to read new uploads |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | The first admin, made at the first start. 12 or more characters |
| `PAID_AI` | `1` changes the upload warning, once the Gemini key is on a paid plan |
| `DEMO` | `1` lets visitors look around and loads 30 samples |
| `COOKIE_SECURE` | `0` only for local use without https |

To put it online, see [Deploy](docs/deploy.md).

## Run the tests
```
pip install -r requirements.txt
pip install --no-deps -e .
TEST_DATABASE_URL=postgresql://... pytest    # an empty database. It is wiped.
```

Without `TEST_DATABASE_URL` the app tests are skipped.

## Measure the accuracy
Start the `accuracy` workflow in GitHub Actions. It needs a `GEMINI_API_KEY` secret and stops at
the free daily limit. Start it again the next day and it goes on where it stopped.
Fair test on 100 fresh made-up bills: every value was read correctly, all 55 planted mistakes were
caught and no clean bill was stopped. Real bills are harder. Details: [Accuracy](docs/accuracy.md).

[Plan](docs/plan.md) · [Known limits](docs/known-issues.md) · [Accuracy](docs/accuracy.md)

## License
[MIT](LICENSE)
