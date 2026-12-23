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

## Papers made by someone else

66 cases from the test part of
[Three-Way Matching Benchmark](https://huggingface.co/datasets/DevLCodes/three-way-matching-dataset)
(DevLCodes, MIT license). They are made up too, but in other layouts, with stamps, handwriting and
tilted scans. Word files were turned into PDFs first. Read by `gemini-3.1-flash-lite`.

| | First 33 cases | 33 new cases |
|---|---|---|
| Item codes, quantities and prices read correctly | 822 of 825 | 814 of 817 |
| Used for | finding problems | checking the fixes |

The first run showed that the app threw away amounts with a sign, like "$22.50". Every bill went to
review as unreadable. After the fix, on the 33 new cases:

- 14 of 24 bad bills were stopped with the right reason. 7 were stopped as unreadable, because an
  amount was broken over two lines. The other 3 had damaged goods, and the rules missed that. Each
  still went to a person, because one paper was a photo or the total was off. The rule for damaged
  goods was added afterwards, so it is not tested on new cases yet.
- Only 1 of 9 good bills passed all rules. 5 were stopped for a freight charge and 3 as unreadable.

So the reading works on other layouts, but the rules still stop too many good bills. The next steps
are a freight field and the accepted quantity.
