# WealthIQ AI - API and behaviour reference

The README gives the overview. This page lists the HTTP endpoints and the detailed rules behind
them. Interactive documentation is also served at <http://localhost:8000/docs> while the backend runs.
Every endpoint except health, register and login needs a signed-in session, and every query is scoped
to the signed-in user.

## Accounts, transactions, import, dashboard, notifications and providers

- `POST /api/auth/register` — create an account and start a session.
- `POST /api/auth/login` — authenticate and start a session.
- `GET /api/auth/me` — return the signed-in account.
- `POST /api/auth/logout` — clear the cookie and invalidate existing tokens.
- `GET /api/accounts` and `/api/accounts/{id}` — list accounts and view their
  transaction activity.
- `POST /api/accounts`, `PATCH /api/accounts/{id}`, and
  `DELETE /api/accounts/{id}` — manage accounts. Accounts with transactions
  cannot be deleted.
- `GET /api/transactions` — search, filter, sort, and paginate account activity.
- `POST /api/transactions`, `GET /api/transactions/{id}`,
  `PATCH /api/transactions/{id}`, and `DELETE /api/transactions/{id}` — manage
  transactions.
- `POST /api/transactions/import/inspect`, `/validate`, and `/commit` — inspect
  a CSV, preview valid/duplicate/invalid rows, then explicitly import valid
  transactions.
- `GET /api/dashboard/summary` — return currency-specific balances and cash
  flow calculated from persisted records.
- `GET /api/insights` — return deterministic, user-specific spending, budget,
  bill, cash-flow, savings, goal, and subscription observations.
- `GET /api/notifications` and `GET /api/notifications/unread-count` — list
  persisted in-app reminders and get the unread count.
- `PATCH /api/notifications/{id}/read` and
  `POST /api/notifications/read-all` — update the signed-in user's read status.
- `GET /api/demo-data/status` and `POST /api/demo-data` — check eligibility and
  explicitly add generated sample records to an empty account.
  `POST /api/demo-data?scenario=freelancer` loads the freelancer demo story used
  by [DEMO_SCRIPT.md](DEMO_SCRIPT.md) instead of the default salaried workspace.
- `GET /api/providers` — list available CSV and sandbox options and disclose
  why live providers are not enabled.
- `GET /api/providers/connections` — list the signed-in user's connections.
- `POST /api/providers/demo-sandbox/connect` — create a sandbox connection
  and import synthetic INR records.
- `POST /api/providers/connections/{id}/refresh` and
  `POST /api/providers/connections/{id}/disconnect` — refresh sandbox records
  idempotently or deactivate the linked account while retaining its history.

## CSV import and balances

CSV uploads are limited to 5 MB and 5,000 rows. They accept UTF-8 (including a
BOM), UTF-16 BOM, and common Windows-1252 CSV files, with comma, semicolon, tab,
or pipe delimiters. A fingerprint prevents an already-imported transaction
from being inserted again. Positive amounts default to income and negative or
parenthesized amounts to expenses unless a transaction-type column is mapped.

Account balances are calculated from the configured opening balance and
transactions. For savings, current, cash, wallet, and other accounts, income
adds to the balance and expenses subtract from it. Credit-card balances are
treated as amounts owed: expenses increase the balance and income/refunds
reduce it. Currency values are never combined across different currencies;
the dashboard lets users select a tracked currency.

## Categorization and planning

Authenticated endpoints:

- `GET /api/categories` returns the built-in categories for the signed-in user.
- `POST /api/categorization/predict` returns a category suggestion, its
  source layer, confidence, a plain-language reason, and whether it needs
  review. Transaction create/import categorizes records that do not have a
  supplied category and stores the reason. Changing a transaction's category
  records a correction that is reused for the same payee.
- `GET /api/categorization/review` lists transactions below the review
  threshold; `POST /api/categorization/review/{id}/resolve` saves your choice
  and, with `remember`, applies it to waiting transactions from the same
  payee. The queue is grouped one item per payee by default and includes the
  text model's top alternative categories. `POST
  /api/categorization/review/accept` confirms the current guess for up to 200
  transactions at once. `GET /api/transactions?needs_review=true` filters the
  same set.
- `GET /api/categorization/spot-check` returns a random sample of
  automatically categorized transactions to check, and
  `GET /api/categorization/accuracy` reports accuracy measured from the user's
  own checks (with 95% ranges), next to the generated-data benchmark, which is
  labelled as such.
- `GET /api/people`, `POST /api/people/tags` and `DELETE /api/people/tags/{id}`
  list likely people and remember who they are (friend, family, landlord,
  household help, tutor, other); tagging re-categorizes their past
  transactions.
- Confidence is the categorizer's own estimate, not a measured accuracy.
  Measured results on generated data, and how to measure on your own
  statement, are in [docs/CATEGORIZATION.md](docs/CATEGORIZATION.md#benchmark).
  No accuracy on real transactions has been measured yet.
- `GET/POST /api/budgets` and `PATCH/DELETE /api/budgets/{id}` manage one
  current-calendar-month limit per expense category and currency. Responses
  include ledger-derived spending, remaining amount, usage percentage, and
  normal/approaching/exceeded status (approaching begins at 80%).
- `GET /api/recurring-bills/detected` suggests repeated expense patterns for
  review. `GET/POST /api/recurring-bills`, `PATCH/DELETE
  /api/recurring-bills/{id}`, and `POST /api/recurring-bills/{id}/paid` manage
  reminders and frequencies. Marking a reminder paid advances its next due
  date; it does not initiate a payment or create a transaction.
- `GET/POST /api/savings-goals`, `PATCH/DELETE /api/savings-goals/{id}`,
  `POST /api/savings-goals/{id}/contributions`, and
  `GET /api/savings-goals/{id}/contributions` manage goal targets and an
  internal contribution ledger. Contributions do not move money or change
  account balances. An estimated completion date is returned only when there
  is at least a week of contribution history.
- `GET /api/dashboard/summary` includes current-month budget progress, tracked
  upcoming bills, goal progress, monthly recurring estimate, and recent
  transactions. Optional paired `date_from` and `date_to` parameters filter
  cash-flow, income, expenses, category breakdown, and recent transactions;
  the dashboard UI provides this-month, three-month, six-month, and year-to-date
  ranges. Account balance remains the current ledger balance.

Suggested limits (`GET /api/budgets/suggestions`, `POST
/api/budgets/suggestions/apply`), surplus suggestions (`/api/surplus/suggestions`)
and alert settings (`/api/alerts/...`) are described in
[docs/PLANNING.md](docs/PLANNING.md).

All planning and categorization data is scoped to the authenticated user.
The backend applies this and subsequent schema migrations automatically at
startup; the explicit `upgrade head` command above is also available.

## WealthIQ Twin

In the app, open **WealthIQ Twin** in the sidebar. The page shows a risk
sentence, a fan chart of the balance (median line, 10th–90th percentile band)
with a table view, the chance of going below zero by month, the main risk
drivers, a "Can I afford this?" form (Yes / Wait / No, safe date, 3/6/12-month
installments, goal delays and a with/without chart), the fixed payments every
simulated future includes, the assumptions used, and an on-demand forecast
backtest. The Overview page has a "Safe to spend today" card. Both say so when
the history is mostly demo or sandbox data.

`GET /api/twin/simulation`, `POST /api/twin/afford`, `GET /api/twin/safe-to-spend`
and `GET /api/twin/backtest` are described in [docs/TWIN.md](docs/TWIN.md),
together with the model, the thin-history rules and the backtest method. The
optional Prophet comparison needs:

```powershell
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements-prophet.txt
```

## Cash-flow forecasts

The authenticated `GET /api/forecasts/cash-flow` endpoint. Select
`horizon=30d`, `3m`, `6m`, or `12m`, and optionally a currency tracked by the
signed-in user. The forecast is calculated from that user's recorded
transactions and current account balances; currencies are never combined.

The backend uses a deterministic statistical fallback: trailing weekday
averages for daily forecasts when enough recent data exists, otherwise a
30-day moving-average baseline. Longer horizons use a trailing six-month
average when there is adequate monthly history, or a historical daily-rate
baseline for limited data. Prophet and statsmodels are not required. The
response includes historical and forecast periods, expected income, expenses,
net cash flow, projected ending balance, method details, and a data-sufficiency
warning where appropriate. Forecasts are estimates, not accuracy guarantees.

## Insights, warnings and reminders

`GET /api/insights` compares the signed-in user's actual
transactions, current-month budgets, active recurring bills, savings goals,
and 30-day statistical cash-flow forecast. Insights include the supporting
figures and a suggested action. Spending trends compare complete prior-month
totals with current-month totals; all calculations stay separated by currency.
The output uses deterministic rules and does not rely on an LLM. Cash-flow
warnings are estimates, not overdraft prevention guarantees.

Notifications are stored per user and support unread counts, individual
mark-as-read, and mark-all-as-read actions. A backend reminder loop runs
immediately at startup and then at the configured interval:

- `REMINDER_SCHEDULER_ENABLED=true` enables it (set `false` to disable).
- `REMINDER_SCHEDULER_INTERVAL_SECONDS=3600` sets the interval; the minimum is
  60 seconds.

Reminder event keys are persisted with a unique per-user constraint, so
restarting the API or running multiple workers will not create duplicate
notifications for the same bill due date, goal milestone, or insight. The
backend applies the notification migration automatically at startup.
The Insights page and top-bar bell load live API data; no sample insights or
reminder values are displayed.

## Financial data providers

The Connect Account page offers manual account creation, the existing reviewed
CSV workflow, and a synthetic sandbox. CSV uploads are one-time imports, not
persistent provider connections. Sandbox records are labeled `demo`, use
synthetic INR values, and never contact a bank or request bank credentials.
Provider connections and their linked accounts are scoped to the signed-in
user. Refresh uses the provider transaction ID for deduplication, so editing
an imported transaction does not cause it to be re-imported. Disconnecting
deactivates the sandbox account and retains transaction history.

A Setu Account Aggregator **sandbox** adapter is included and is off until
Setu credentials are set; it imports Setu's mock FIP data, labelled "Sandbox
mock data", and was tested only against mocked responses so far. Setup, the
credentials needed and the points still to confirm are in
[docs/SETU.md](docs/SETU.md).

No live provider adapter is enabled. Provider coverage was checked on
November 26, 2026: Plaid's current financial-product coverage list does not
include India, and Salt Edge's India Account Information page lists zero banks.
Coverage and access can change; re-check the provider's country and
institution support before adding a real adapter:

- [Plaid product coverage by country](https://support.plaid.com/hc/en-us/articles/27895826947735-What-Plaid-products-are-supported-in-each-country-and-region)
- [Salt Edge Account Information coverage for India](https://www.saltedge.com/products/account_information/coverage/in)

The current provider schema and transaction identity are applied by the
automatic startup migrations.
