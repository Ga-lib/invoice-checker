# Known issues and limits

- Values from a scan or photo cannot be looked up in the text, so those bills always need a person.
- Freight has no field of its own. A bill with a delivery charge goes to review as a wrong total, even
  when the order allows the charge.
- If a delivery note shows both "received" and "accepted", the AI copies "received". A text PDF that
  says rejected, damaged or refused goes to review. A photo always does, but without this reason.
- An amount that is broken over two lines, like "$1,960.0" and "0" below it, goes to review.
- Word files cannot be uploaded. Save them as PDF first.
- Own fake scans: ten. Outside papers with stamps and handwriting: 66, see `docs/accuracy.md`.
- Quantities can have three decimals, but not a unit in the same cell. "2.5 kg" goes to review.
- Items are matched by code, or by the exact name when there is no code. "Blue pen" and "Pen, blue"
  are two items, so such a bill goes to review.
- A corrected bill is flagged as a repeat until the first one is rejected.
- The samples are simple one-page PDFs in three layouts. Real invoices will be harder.
- Free hosting sleeps when idle, so the first request is slow.
- Free AI limits are small. Save extracted results and do not re-read the same file.
- The free limit is 500 requests a day for `gemini-3.5-flash-lite`. A full set of 100 cases needs
  about 290, so only one full run fits in a day.
- `data/holdout` uses the same layouts and item list as `data/samples`. It is fresh, but not harder.
- After a correction, only that bill is checked again. Bills that came later are not.
- The person who uploads can also approve. A larger company would want two people.
- Every check compares with all earlier invoices in memory. Fine for thousands, not for millions.
- No password reset by email. An admin sets a new password. A lone admin who forgets it is locked out.
- Login tries are counted for each email, so someone could block a known email for 15 minutes.
- Tables are created at the start. Changing a table later needs a migration tool.
- No automatic backup beyond what the free database offers.
- If a deleted bill had a copy, the copy's reason still shows the deleted bill's number. Delete both.
- Deleting removes a bill from this app's database. Google and the database host may keep their own
  copies for a limited time, by their own rules.
