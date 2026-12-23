# Plan

## Problem
Before paying a supplier, someone compares three papers by hand: the purchase order
(what we asked for), the delivery note (what arrived) and the invoice (what they bill).
This is slow, and wrong or repeated bills get paid.

## What we build
Upload the three documents. The system reads them, compares them and gives one result:
**Pass** or **Needs review**, with the reason.

Rule: the AI only reads the fields. Normal code does all math and all decisions.

## First version (small)
- One invoice type: goods invoice, text PDF, English, BDT.
- 100 sample invoices that we generate ourselves, with known mistakes and an answer key.
- Checks:
  1. Price differs from the purchase order.
  2. Billed quantity is more than the delivered quantity.
  3. Item is not in the purchase order.
  4. Totals do not add up.
  5. Same bill sent twice.
- Anything the system cannot read goes to review. It never guesses.

## Targets (goals, not results yet)
| Measure | Target |
|---|---|
| Fields read correctly | 95% or more |
| Planted mistakes caught | 95% or more |
| Bad invoices passed | 0 on the sample set |

## Steps
| # | Step | Done when | Needs a key |
|---|---|---|---|
| 1 | Sample invoices and checking rules | 100 samples are generated and tests show every planted mistake is found from correct data | No |
| 2 | AI reading and accuracy report | One command prints field accuracy and mistakes caught | Gemini |
| 3 | Upload API, queue and retries | A failed read is retried, and an upload survives a restart | Neon |
| 4 | Review screen with approve and reject | A person can clear a doubtful invoice in the browser | No |
| 5 | Logins, roles and history | Every approve or reject shows who did it and when | No |
| 6 | Automatic tests on every push | A change that lowers accuracy fails the check | Gemini |
| 7 | Live demo, logs, cost and speed per invoice | A public link works with sample data | Neon, Render |
| 8 | One real business tries it | What broke and how it was fixed is written down | - |

## Free tools
Limits checked on 2026-12-23. They change often, so check again before each step.

| Job | Tool | Free limit to watch |
|---|---|---|
| Code and automatic tests | GitHub and GitHub Actions | 2,000 minutes a month on private repos |
| Backend | Python, FastAPI, pytest | - |
| Sample PDFs | ReportLab | - |
| PDF text | pdfplumber | - |
| AI reading | Gemini API (Flash-Lite first) | 500 requests a day |
| Backup AI | Groq | About 10 requests a minute, 100 a day |
| Database, queue and files | Neon Postgres | 1 GB per project; sleeps when idle |
| Web screen | React and Vite, served by the API | - |
| API hosting | Render | Sleeps after 15 minutes; hours shared with other services |
| Packaging | Docker | - |

## Data rule
Free AI plans may use what we send to improve their products, and people may read it.
Send only made-up sample data. A real business needs a paid plan, or a model we run
ourselves, plus its written permission.

## Not in the first version
Bangla and handwriting, photos and scans, payments, accounting software links,
many companies in one system.

## Later
Scanned invoices and photos, then Bangla.
