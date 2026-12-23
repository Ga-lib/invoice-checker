# Accuracy

All bills are made up, with simple one-page layouts and planted mistakes. Real bills are harder.

| Run | Cases | Values correct | Mistakes caught | Bad bills passed | Clean bills stopped |
|---|---|---|---|---|---|
| First version, `data/samples` | 100 of 100 | 7135 of 7152 (99.8%) | 51 of 55 (92.7%) | 0 | 0 of 45 |
| **Fair test**, `data/holdout` | 100 of 100 | 6679 of 6679 | 55 of 55 | 0 | 0 of 45 |
| After the column fix, `data/samples` | 72 of 100 | 5308 of 5308 | 39 of 39 | 0 | 0 of 33 |
| Fake scans, `data/scans` | 10 of 10 | 691 of 691 | 6 of 6 | 0 | not counted |

Model: `gemini-3.5-flash-lite`. The scans were read by `gemini-3.1-flash-lite`.

- The third run stopped at the free daily limit, so 28 bills are not read again yet.
- In the first run the model swapped quantity and price in some rows. The 4 missed mistakes went to
  review as unreadable. The fix was to put a bar between table cells.
- `data/holdout` was made after that fix and was not used to tune anything. It has the same layouts
  and items as `data/samples`, so a perfect score here does not promise one on real bills.
- Ten scans is a small test. In the app, a scan or photo always goes to a person.
