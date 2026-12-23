# Deploy for free

In Render choose New, then Blueprint, then this repository. It reads `render.yaml` and makes the
app and its database. The demo works at once. A push to `main` goes online after the tests pass.

**Sign in as admin.** On the service's Environment page, look at `ADMIN_EMAIL` and
`ADMIN_PASSWORD`. Render made up the password. Change it on "My account" in the
app after the first sign-in. The value in Render is then no longer used.

**Read new uploads with AI.** On the same page add `GEMINI_API_KEY` and save. Without it, a new
upload goes to review as "could not be read".

**The first visit takes about a minute**, because the free server sleeps after 15 minutes.

**The free Render database ends after 30 days.** To keep the app, make a free project at neon.com in
Singapore, copy its connection string, and add it on the Environment page as `NEON_DATABASE_URL`.
That is all. The tables, the demo samples and the admin are made again in the new database. Bills
that you uploaded yourself are not copied.

**Before testing real bills.** Get a clear yes from the business, turn on billing for the Gemini key
in Google AI Studio, and then add `PAID_AI` with the value `1`. Demo visitors never see these bills.
Delete them from the bill's page when the test is over.

Never write a key, password or connection string in the code, a chat or an issue.
