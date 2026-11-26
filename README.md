# WealthIQ AI

WealthIQ AI is a personal finance management and predictive budgeting project.
The application includes a responsive finance dashboard, PostgreSQL data model,
database migrations, account registration and authentication, and user-owned
account and transaction management.

Dashboard balances and cash-flow totals are calculated from the signed-in
user's recorded account and transaction data. Optional demo data is inserted
only when the user explicitly requests it. Manual accounts, one-time CSV
imports, and an explicitly connected synthetic sandbox are supported. No live
bank connectivity is enabled.

## Problem statement

Personal finances are often split across accounts, statements, budgets, and
reminders, making it difficult to see spending patterns or anticipate upcoming
cash-flow pressure. WealthIQ AI brings manually entered and reviewed imported
activity into one user-owned workspace, then derives budgets, forecasts, and
recommendations from that data. It is a planning tool, not a bank, payment
processor, or source of financial advice.

## Features

- Account and transaction management, including searchable/filterable
  transaction history and reviewed CSV import with duplicate detection.
- Merchant/keyword and text-model transaction categorization, editable by the
  user.
- Monthly budgets, recurring-bill reminders, savings goals, and an internal
  contribution ledger.
- Dashboard totals, forecasts, insights, and notifications calculated from
  the signed-in user's records.
- Explicitly requested, clearly labeled demo data and a synthetic sandbox;
  neither represents a real bank connection.
- Responsive pages for Overview, Transactions, Accounts, Budgets, Bills,
  Forecasts, Savings Goals, AI Insights, Connect Account, and Settings.

## Technology stack and architecture

- **Frontend:** React, Vite, TypeScript, Tailwind CSS, Lucide React, and
  Recharts.
- **Backend:** Python, FastAPI, Pydantic, SQLAlchemy, and Alembic.
- **Database:** PostgreSQL for local application use; SQLite is used by the
  isolated backend test suite.
- **Authentication:** Argon2 password hashing and short-lived JWTs in
  HttpOnly cookies.
- **Categorization and forecasting:** scikit-learn with deterministic rules
  and statistical forecast baselines.

The frontend is organized around pages, reusable components, and a typed API
client. The backend separates API routers, schemas, database models, and
services. Authenticated API dependencies establish the current user, and
financial queries and foreign keys enforce user ownership. Scheduled reminder
work is handled by the backend process and persists idempotency keys in the
database.

## Prerequisites

- Windows 10 or 11
- Node.js 20.19+ or 22.12+
- Python 3.10+
- PostgreSQL 15+

## Install PostgreSQL and create the database

Install PostgreSQL for Windows using the official installer. In pgAdmin's
Query Tool or SQL Shell (`psql`), connect as a PostgreSQL administrator and
create a local application role and database:

```sql
CREATE ROLE wealthiq_app WITH LOGIN PASSWORD 'choose-a-local-password';
CREATE DATABASE wealthiq OWNER wealthiq_app;
```

Use a URL-encoded password if it contains characters reserved in a connection
URL, such as `@`, `/`, `:`, or `#`.

## Configure environment variables

From the project root (`D:\Projects\WealthIQ`), create a private `.env` file:

```powershell
Copy-Item .env.example .env
```

Generate a signing secret:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Edit `.env` and set:

- `DATABASE_URL` to the PostgreSQL role, password, host, port, and database.
- `JWT_SECRET_KEY` to the generated value. The placeholder in `.env.example`
  is intentionally rejected by the backend.
- `VITE_API_BASE_URL` to `http://localhost:8000`.
- `CORS_ORIGINS` to the exact browser origin, normally
  `["http://localhost:5173","http://127.0.0.1:5173"]`.
- `AUTH_COOKIE_SECURE=false` for local HTTP development only. Production must
  use HTTPS and `AUTH_COOKIE_SECURE=true`.

Keep the frontend and API on the same hostname (`localhost` by default) so the
HttpOnly, SameSite=Lax session cookie works consistently. Do not put database
credentials or the JWT signing secret in a `VITE_` variable.

## Install dependencies (Windows PowerShell)

Run from the project root:

```powershell
# Frontend
Set-Location frontend
npm install
Set-Location ..

# Backend
py -m venv backend\.venv
.\backend\.venv\Scripts\python.exe -m pip install --upgrade pip
.\backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

## Apply database migrations

With PostgreSQL running and `.env` configured, run from the project root:

```powershell
.\backend\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
```

The migrations create the user and financial data tables and add transaction
import metadata. Each financial record is owned by a user; composite foreign
keys also prevent cross-user references between accounts, categories,
transactions, budgets, bills, and savings contributions.

## Run the application

Open two PowerShell terminals in the project root.

Terminal 1 — backend:

```powershell
.\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --app-dir backend
```

The health endpoint is <http://localhost:8000/api/health>. Interactive API
documentation is at <http://localhost:8000/docs>.

Authentication endpoints:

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
  explicitly add sample records to an empty account.
- `GET /api/providers` — list available CSV and sandbox options and disclose
  why live providers are not enabled.
- `GET /api/providers/connections` — list the signed-in user's connections.
- `POST /api/providers/demo-sandbox/connect` — create a sandbox connection
  and import synthetic INR records.
- `POST /api/providers/connections/{id}/refresh` and
  `POST /api/providers/connections/{id}/disconnect` — refresh sandbox records
  idempotently or deactivate the linked account while retaining its history.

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

Terminal 2 — frontend:

```powershell
Set-Location frontend
npm run dev
```

Open <http://localhost:5173>. Create an account or sign in. The backend stores
an Argon2 password hash and uses a short-lived JWT in an HttpOnly cookie; the
browser sends it with credentialed API requests. The raw token is not stored
in local storage. Signing out invalidates the account's existing tokens.

## Demo walkthrough

1. Start PostgreSQL, apply migrations, then start the backend and frontend as
   described above.
2. Register a demo user from the sign-in page; there are no shared demo
   credentials.
3. Open **Accounts** and choose **Load demo workspace**. This explicitly adds
   realistic sample accounts, transactions, budgets, bills, a savings goal,
   contributions, and notifications to that user.
4. Visit Overview, Transactions, Budgets, Bills & Subscriptions, Forecasts,
   Savings Goals, and AI Insights to explore the generated data.
5. To see the provider sandbox separately, open **Connect Account** and
   connect the clearly labeled demo bank. Sandbox records are synthetic and
   are not the same as a live bank feed.

The full demo workspace is opt-in and intended for a newly registered,
otherwise-empty user. It does not populate normal accounts automatically.

## Financial intelligence and planning

Phase 4 adds these authenticated endpoints:

- `GET /api/categories` returns the built-in categories for the signed-in user.
- `POST /api/categorization/predict` returns a category suggestion, source, and
  confidence score. Transaction create/import also categorizes records that
  do not have a supplied category. Merchant rules run before a scikit-learn
  text classifier; low-confidence predictions use `Other`. Changing a
  transaction's category records a user correction that can inform later
  predictions for that user. The confidence score is not a measured accuracy
  rate; no accuracy percentage is claimed.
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

All planning and categorization data is scoped to the authenticated user.
Apply the Phase 4 Alembic migration with the same `upgrade head` command above
before starting the updated backend.

## Predictive cash-flow forecasts

Phase 5 adds the authenticated `GET /api/forecasts/cash-flow` endpoint. Select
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

## Personalized insights, warnings, and reminders

Phase 6 adds `GET /api/insights`, which compares the signed-in user's actual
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
notifications for the same bill due date, goal milestone, or insight. Apply
the new Alembic migration with the `upgrade head` command above before
starting the updated backend. The Insights page and top-bar bell load live
API data; no sample insights or reminder values are displayed.

## Financial data providers

The Connect Account page offers manual account creation, the existing reviewed
CSV workflow, and a synthetic sandbox. CSV uploads are one-time imports, not
persistent provider connections. Sandbox records are labeled `demo`, use
synthetic INR values, and never contact a bank or request bank credentials.
Provider connections and their linked accounts are scoped to the signed-in
user. Refresh uses the provider transaction ID for deduplication, so editing
an imported transaction does not cause it to be re-imported. Disconnecting
deactivates the sandbox account and retains transaction history.

No live provider adapter is enabled. Provider coverage was checked on
November 26, 2026: Plaid's current financial-product coverage list does not
include India, and Salt Edge's India Account Information page lists zero banks.
Coverage and access can change; re-check the provider's country and
institution support before adding a real adapter:

- [Plaid product coverage by country](https://support.plaid.com/hc/en-us/articles/27895826947735-What-Plaid-products-are-supported-in-each-country-and-region)
- [Salt Edge Account Information coverage for India](https://www.saltedge.com/products/account_information/coverage/in)

The current provider schema and transaction identity are applied by the same
Alembic `upgrade head` command above.

## Checks

Run from the project root:

```powershell
# Backend tests use an isolated in-memory SQLite database.
.\backend\.venv\Scripts\python.exe -m pytest backend\tests -q

# Frontend lint and production build
Set-Location frontend
npm run lint
npm run build
```

Live bank connectivity is not implemented. Demo/sandbox records are synthetic;
CSV imports are reviewed one-time uploads.

## Limitations and future scope

- No live bank connection is available. Provider access must be re-evaluated
  for institution and country coverage before adding an adapter.
- CSV import is a user-reviewed one-time workflow; the synthetic sandbox is
  not a substitute for institution data.
- Forecasts are deterministic estimates. Results are limited by the quantity
  and consistency of recorded history, and are not guarantees.
- The app does not initiate transfers, bill payments, or investments. Goal
  contributions are tracked internally and do not move account balances.
- Currencies are displayed and calculated separately; the app does not perform
  foreign-exchange conversion.
- The Settings page currently explains the account's data handling; preference
  controls are not implemented yet.
- Future work could include more provider adapters when coverage is available,
  broader forecast evaluation against held-out user-authorized data, and
  additional accessibility and localization review.
