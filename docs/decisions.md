# Decisions

- 2026-12-23: Files and queue live in Postgres at first, so there is one less account.
- 2026-12-23: Added checks for VAT rate, more than ordered, and papers that do not belong together.
  Without them a bad invoice could pass.
- 2026-12-23: A second bill for the same delivery note counts as a repeat, even with a new number.
- 2026-12-23: No tolerance on amounts. One paisa off goes to review. Change this if real bills round.
- 2026-12-23: Samples are saved in the repo so every accuracy score uses the same files.
- 2026-12-23: Dropped Faker. A short fixed list of made-up suppliers is enough.
- 2026-12-23: Each PDF is read alone, so the model cannot make the invoice agree with the order.
- 2026-12-23: The model copies text as printed. Code converts it and drops values not found in the PDF.
- 2026-12-23: Table cells are separated with a bar. Without it the model swapped quantity and price.
- 2026-12-23: `data/holdout` has fresh cases for a fair score. Do not tune the prompt on it.
- 2026-12-23: One server for the API, worker and screen. Fewer free accounts, and a safer login cookie.
  This replaces Cloudflare Pages from the plan.
- 2026-12-23: Cost and speed are stored in our own database. Langfuse is not needed yet.
- 2026-12-23: The worker sleeps until there is work, so the free database can sleep too.
- 2026-12-23: Visitors of the demo can only look. Uploads would use up the free AI limit.
- 2026-12-23: A rejected bill is ignored when looking for repeats, so a corrected bill can pass.
- 2026-12-23: Earlier bills on the same order are added up.
- 2026-12-23: The first design (Swiss) was too plain. Changed to Bento Grid.
- 2026-12-23: Each paper has one colour, like the copies in a bill book.
- 2026-12-23: The website and the app are separate pages. The app can be installed on a phone or a
  computer from the browser, so no app store is needed.
- 2026-12-23: The demo uses the free Render database, because Render connects it without anyone
  handling a password. It ends after 30 days. Move to Neon before that.
- 2026-12-23: A corrected bill never passes alone. The person who fixed it must also approve it.
- 2026-12-23: Photos are turned into a small PDF at upload, so the rest of the app only knows PDFs.
- 2026-12-23: `NEON_DATABASE_URL` wins over `DATABASE_URL`, so the move to Neon is one setting.
- 2026-12-23: Demo visitors see sample bills only, so real bills can be tested while the demo is on.
  Samples and real bills are never compared with each other.
- 2026-12-23: An admin can delete a whole bill. Only the bill's id, who and when is kept.
- 2026-12-23: Quantities are exact decimals. Line amounts are rounded half up to a paisa.
- 2026-12-23: Items without a code are matched by exact name only. A guess could pass a wrong bill.
- 2026-12-23: Setting a new password ends every other session of that person.
- 2026-12-23: Amounts may have a currency sign. "$" counts as USD. Two different signs are unclear.
- 2026-12-23: A delivery note may cut the supplier's name short. The order must show it in full.
- 2026-12-23: A code or a name is enough for an item. A name over two lines counts as printed.
- 2026-12-24: A delivery charge must be on the order, up to that amount. Otherwise the bill stops.
- 2026-12-24: If a delivery note shows an accepted quantity, that one counts, not the received one.
