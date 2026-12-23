# Budgets, surplus, alerts and insights

## Suggested budget limits

`GET /api/budgets/suggestions?currency=` (Budgets page → "Suggested limits").
Code: `backend/app/services/budgeting.py`.

For the current month:

1. **Typical month per category**: the median of the last 3 full calendar months, taken from
   the same spending history the Twin uses, so tracked bills, detected regular payments
   (rent, EMIs) and transfers are left out. If a category has spending in only some of
   those months, the average is used instead, because the median month would be zero.
   With less than one full month, the last 30 days are used. Under 28 days of history
   there are no suggestions, only a message.
2. **Room for spending** = expected income − bills due this month (including overdue ones
   and yearly or quarterly bills falling in this month) − detected regular payments − this
   month's goal saving (the amount each dated goal needs to stay on schedule). Expected
   income is regular income at its usual amount plus a median month of irregular income.
3. If typical spending fits in the room, each limit is its typical month. If not,
   **flexible** categories are cut first (by up to 60%), then **essentials** (Groceries,
   Healthcare, Utilities, Transportation, Housing, Education) by up to 10%. If even that
   is not enough, the summary says how far short the plan is.
4. Limits are rounded up to 10 whole currency units. Every suggestion lists its reasons:
   the typical month, a higher-than-usual last month, how much it was lowered and why, and
   how it compares with the current limit.

**Manual override.** A limit you create or edit by hand is stored as `manual`.
`POST /api/budgets/suggestions/apply` with no `category_ids` applies every suggestion
except manual ones (they are listed as skipped). Listing a category applies its suggestion
even over a manual limit. Applied limits are stored as `suggested` with the reason, and
editing one by hand makes it manual again. Amounts are always recomputed on the server;
the client never sends them.

## Surplus to goals

`POST /api/surplus/suggestions` (Savings Goals page → "Surplus to goals").
Code: `backend/app/services/surplus.py`.

Surplus = the smaller of:

- balance today − bills and regular payments due before the next income (or month end) −
  what is left of this month's budgets (suggested limits stand in where none is set) − a
  **safety buffer** of one ordinary month (typical spending plus bills and regular
  payments); and
- the most that could leave the account today while the Twin's chance of going below zero
  in the next 90 days stays at 5% or less. This is the same test, on the same simulated
  futures, as "Can I afford this?", so the surplus is never more than that check would allow.

**Held back during a shortfall.** If 10% or more of the simulated futures go below zero
within 60 days (the rule that raises the shortfall alert), no surplus is suggested. The card
says "Hold off for now" and gives the chance and the date.

The result is rounded down to 10 whole units. The split: first, each goal with a target
date gets what it still needs this month (earliest date first); the rest is shared in
proportion to what each goal still needs, never more than a goal's remaining amount.

**Recorded.** Each suggestion is stored (`surplus_suggestions`, `surplus_suggestion_items`)
with status `suggested`. Asking again on the same day with the same result reuses it; a
changed result replaces it and marks the old one `expired`.
`POST /api/surplus/suggestions/{id}/accept` creates one contribution per goal in the ledger
(note: "Surplus allocation (recorded in WealthIQ only, no money moved)") and links each
contribution to its item. Amounts may be lowered or set to zero, never raised.
`.../dismiss` marks it skipped. `GET /api/surplus/suggestions` returns the history. No
money moves.

## Alerts, push and the installable app

Alert types, each of which can be switched off in Settings
(`GET/PATCH /api/alerts/preferences`):

| Type | Created when |
| --- | --- |
| Upcoming and overdue bills | 3 days before a tracked bill, and when it is overdue |
| Predicted shortfall | the Twin gives a 10%+ chance of going below zero within 60 days (one alert per currency and month at risk) |
| Budget overruns | a category reaches 80% and 100% of its limit |
| Goal milestones | 25/50/75/100% of a goal, and goal pace warnings |
| Other insights | spending trends, money leaks, price increases, savings opportunities |

The existing idempotency is unchanged: every alert has an event key that is unique per
user, so it is created once however often the hourly cycle runs, on however many workers.
A type that is switched off is not created at all. `POST /api/alerts/check` runs the cycle
for the signed-in user immediately.

**Browser push** uses Web Push with VAPID (`pywebpush`). Generate keys with
`backend\.venv\Scripts\python.exe backend\scripts\generate_vapid_keys.py` and put
`VAPID_PUBLIC_KEY` and `VAPID_PRIVATE_KEY` in `.env`. Without keys, push is reported as
unavailable and alerts still appear under the bell. A push is sent only for alerts created
in that cycle, after they are saved, and `pushed_at` is recorded, so a push is never
repeated. Subscriptions that the push service reports as gone (404/410) or that fail 5
times in a row are removed. Settings has "Send a test", which is not stored as an alert.

**Installable app.** `frontend/public/manifest.webmanifest`, icons, and `public/sw.js`. The
service worker caches the app shell and built assets (never API responses), shows push
notifications, and opens the right page when one is clicked. Browsers allow push and
install only on `https://` or `localhost`.

## New insights

Code: `backend/app/services/insights.py`.

- **Money leak**: 5 or more payments to one merchant in the last 30 days, each at most 3%
  of that period's spending, together at least 3%. It shows the count, the average, the
  30-day total and the yearly total at that pace. Rent, utilities, healthcare, education,
  investments and transfers are not counted as leaks. At most 3 are shown.
- **Subscription price increase**: a charge that repeats monthly, quarterly or yearly,
  whose earlier payments were within 5% of each other, and whose latest payment is
  3%–150% higher. It shows the old and new price and the extra cost per year.
