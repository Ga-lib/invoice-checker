# Accuracy

All bills are made up, with simple one-page layouts and planted mistakes. Real bills are harder.

| Run | Cases | Values correct | Mistakes caught | Bad bills passed | Clean bills stopped |
|---|---|---|---|---|---|
| First version, `data/samples` | 100 of 100 | 7135 of 7152 (99.8%) | 51 of 55 (92.7%) | 0 | 0 of 45 |
| **Fair test**, `data/holdout` | 100 of 100 | 6679 of 6679 | 55 of 55 | 0 | 0 of 45 |
| After the column fix, `data/samples` | 72 of 100 | 5308 of 5308 | 39 of 39 | 0 | 0 of 33 |
| **With delivery charge**, `data/holdout` | 100 of 100 | 6879 of 6879 | 55 of 55 | 0 | 0 of 45 |
| **With delivery charge**, `data/samples` | 100 of 100 | 7352 of 7352 | 55 of 55 | 0 | 0 of 45 |
| Fake scans, `data/scans`, with delivery charge | 10 of 10 | 711 of 711 | 6 of 6 | 0 | not counted |

Model: `gemini-3.5-flash-lite`. The scans were read by `gemini-3.1-flash-lite`.

- The third run stopped at the free daily limit after 72 bills. The runs with the delivery charge read
  all 200 bills again. They have more values, because the new fields are counted too.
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

So two things were added: a delivery charge, and the accepted quantity on a delivery note.

### After adding them

39 more cases that were not used before (12 clean, 3 with a very small difference, 24 bad):

| | First try | Word files with the right fonts |
|---|---|---|
| Item codes, quantities and prices read correctly | 1001 of 1001 | 1001 of 1001 |
| Bad bills stopped with the right reason | 17 of 24 | 21 of 24 |
| Bad bills stopped as unreadable | 7 of 24 | 3 of 24 |
| Bad bills passed by the rules | 0 | 0 |
| Clean bills passed by the rules | 8 of 12 | 10 of 12 |

- In the first try, Word files were turned into PDFs without their own font. Amounts were then broken
  over two lines. Only the Word files were read again, with a font of the same width. The app was not
  changed between the two tries.
- The bills still stopped as unreadable have the same broken amounts.
- The 3 bills with a very small difference have a delivery charge of 7 to 11 dollars that is not on
  the order. The dataset would let them pass. This app has no tolerance, so a person decides.
- These are rule results. In the app, every photo or scan still goes to a person.
- 39 cases is a small test, and these papers are made up too.
