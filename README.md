# WealthIQ AI

WealthIQ AI is a personal finance and predictive budgeting web app. It brings
accounts and transactions into one place, categorizes messy bank narrations,
simulates where your balance could go over the next 12 months, and turns that
into budgets, alerts and savings suggestions you can check and override.

**What is real and what is not.** All numbers come from the signed-in user's
own records. Demo data is loaded only on request and is labelled as generated
everywhere it appears. There is **no live bank connection**. A Setu Account
Aggregator *sandbox* adapter exists. It is off until credentials are added,
it would import only Setu's mock data (labelled "Sandbox mock data"), and it
has been tested against mocked responses only. There are no real users, so
the outcomes below are **targets**, not results.

For a guided tour, see the [5-minute demo script](docs/DEMO_SCRIPT.md).

## Problem statement

Build an AI-powered personal finance tool that offers:

1. **Real-time tracking across multiple accounts**, ingested through bank
   APIs (Plaid or Salt Edge style; for India, the Setu Account Aggregator).
2. **Automatic categorization** of raw merchant strings, with high accuracy.
3. **Time-series forecasting** of income, discretionary spend and recurring
   bills, up to 12 months ahead.
4. **Personalized budgeting tips** and **dynamic spending limits** based on
   balances and goals.
5. **Bill reminders, push alerts**, and **automatic allocation of surplus
   cash** into savings goals.

### Outcomes, stated as targets

There is no real-user data, so each outcome is a target with a defined
measurement. Next to it is what is built and what has actually been measured.

| Outcome | Target (not yet measured) | What is built for it | Measured so far |
|---|---|---|---|
| Higher monthly savings | Users who act on surplus suggestions add **20% more per month** to their goals than in their own previous 3 months. | Surplus-to-goals suggestions, dynamic limits, money-leak and price-rise insights. | Nothing on real users. |
| Minimal manual effort | **90% or more of transactions** categorized with no user action, and **under 2 minutes a week** in the Review queue. | Layered categorizer, answers remembered per payee, bulk accept, automatic reminders. | Generated data only: 95-98% handled automatically for known merchants, local shops and people, but 49.5% for unseen big brands (see the benchmark below). Real statements: not measured. Entering transactions is still manual or by CSV until a live connection exists. |
| Avoid overdrafts and late fees | **Warn at least 14 days before** a likely shortfall; remind before **every** tracked bill. | Twin shortfall alert (10% or more of simulated futures go below zero within 60 days); bill reminders 3 days before due; "Can I afford this?" with a 5%-in-90-days rule; surplus held back while a shortfall is likely. | Warning lead time has not been measured on real data. In the demo story, the warning comes about 3 weeks before the premium. |
| Sustained engagement | **Weekly use for 8 weeks** or more. | Installable PWA, browser push, insights that change with your data, spot checks. | Nothing: the app collects no usage analytics. |

## How each requirement is met

| Requirement | Status | How |
|---|---|---|
| Tracking across multiple accounts | Done for manual, CSV and demo accounts | Any number of accounts per user, each in its own currency. Balances update as soon as each transaction is recorded, and currencies are never mixed. |
| Ingestion through bank APIs | **Sandbox only** | A Setu AA sandbox adapter covers consent, data session, fetch, mapping and duplicate detection ([docs/SETU.md](docs/SETU.md)). It is tested against mocked responses, not against a live sandbox account. Plaid and Salt Edge do not cover India (checked 26 Nov 2026). Reviewed CSV import and a synthetic sandbox are also available. |
| Automatic categorization, high accuracy | Done; accuracy measured on generated data only | Cleaner, your corrections, person tags, own-transfer and income keywords, an Indian merchant list, local-shop words, a person-name rule, a scikit-learn text model, and an optional LLM lookup (off by default; sends only the payee name). Every transaction shows its reason; unsure ones go to a Review queue; the AI Accuracy page measures agreement from your own checks ([docs/CATEGORIZATION.md](docs/CATEGORIZATION.md)). |
| Forecasting income, discretionary spend and bills, 12 months | Done | WealthIQ Twin: 1,000 Monte Carlo futures over up to 12 months, built from regular income streams, irregular income, spending by category, tracked bills and goal saving. It includes a rolling backtest on your own history ([docs/TWIN.md](docs/TWIN.md)). The Forecasts page keeps the simpler statistical forecast. |
| Personalized budgeting tips and dynamic limits | Done | Suggested monthly limits follow your expected income, the bills and regular payments due this month, and goal saving, with reasons and manual overrides. Insights cover budget pace, spending trends, money leaks, subscription price rises and goal pacing ([docs/PLANNING.md](docs/PLANNING.md)). |
| Bill reminders and push alerts | Done; push tested with a mocked push service | Bill, shortfall, budget, goal and insight alerts, each with its own switch. They appear in the app and, with VAPID keys set, as browser push. The app is installable. |
| Automatic allocation of surplus cash | Done, with your confirmation | The surplus is balance minus bills, regular payments, unspent budgets and a one-month buffer, capped by what the Twin allows. It is split across goals (dated goals' monthly needs first) and accepted in one tap. It is recorded in WealthIQ only and **never moves money**. Nothing is suggested while a shortfall alert would fire. |

## Architecture

```
Browser: React + Vite + TypeScript + Tailwind + Recharts (installable PWA)
  pages: Overview, Transactions, Review Queue, AI Accuracy, Accounts, Connect Account,
         Budgets, Bills, Forecasts, WealthIQ Twin, Savings Goals, AI Insights, Settings
  service worker: app-shell cache, push notifications, open-the-right-page on click
        |
        |  JSON API, HttpOnly session cookie (short-lived JWT), Origin check on changes
        v
FastAPI backend: routers -> Pydantic schemas -> services -> SQLAlchemy models
  accounts, transactions, CSV import, demo data (default and freelancer story)
  categorization   cleaner -> your corrections -> person tags -> own-transfer rule
                   -> merchant list -> income and bank-charge keywords -> local-shop words
                   -> person-name rule -> text model (scikit-learn) -> optional LLM
                   -> Review queue, spot checks, accuracy report
  twin             history loader -> Monte Carlo simulation (1,000 paths, 12 months)
                   -> fan chart, "Can I afford this?", safe to spend, backtest
  planning         budgets and suggested limits, bills, goals, surplus split
  alerts           reminder loop (hourly) -> notifications -> optional Web Push (VAPID)
  providers        CSV, synthetic sandbox, Setu AA sandbox adapter (off without credentials)
        |
        v
PostgreSQL 17+ (Alembic migrations; every row belongs to one user and every query is scoped to it)
```

Money is stored as `Numeric` and handled as `Decimal`; inside the simulation it
is held as integer minor units. Currency is always shown as an ISO code
(e.g. "INR 1,234"), never as a hard-coded symbol.

## Measured benchmark numbers

### Categorizer on generated data

**Data:** synthetic narrations from the project's own generator, not real
transactions. Seed 11, review threshold 0.55. The test set holds out 82
merchants, 27 shop-name prefixes, 68 first names and 39 surnames from the
dictionary, name lists and training data. Source:
[docs/benchmarks/categorizer_generated.md](docs/benchmarks/categorizer_generated.md).

| Segment | Rows | Accuracy (all rows) | Handled automatically | Sent to review | Accuracy when automatic | Old keyword method |
|---|---:|---:|---:|---:|---:|---:|
| Known merchants | 993 | 98.0% | 97.8% | 2.2% | 99.7% | 14.3% |
| Unseen big brands | 820 | 48.2% | 49.5% | 50.5% | 71.4% | 16.7% |
| Unseen local shops | 1,500 | 96.1% | 96.8% | 3.2% | 98.6% | 11.5% |
| Unseen people | 1,500 | 97.1% | 95.4% | 4.6% | 98.6% | 23.3% |
| Other (bank charges, cash, refunds) | 500 | 98.8% | 100.0% | 0.0% | 98.8% | 64.4% |

The test narrations come from the same generator and templates as the
training data, so treat these numbers as an **upper bound**. The weak spot is
brands missing from the merchant list: about half go to review, and the model
is right on only 71.4% of the rest.

### Categorizer on real data

**Not measured.** No labelled real bank statement has been benchmarked, so
there is no real-data accuracy figure. To measure one, export a sheet with
`backend/scripts/export_labelling_sheet.py`, label it, and run
`backend/scripts/benchmark_categorizer.py --real <file>`. The result is written
next to the generated one and shown separately on the AI Accuracy page. The
app's spot check also measures agreement on your own transactions. It flags
checks made on demo or sandbox data, because those describe generated
narrations.

### Twin forecast

The backtest runs on demand on each user's own history (**WealthIQ Twin -> Run backtest**). No result on real data has been recorded.

## Setup

### Prerequisites

- Windows 10 or 11
- Node.js 20.19+ or 22.12+
- Python 3.10+
- PostgreSQL 17 or later running locally (installer from
  <https://www.postgresql.org/download/windows/> or
  `winget install PostgreSQL.PostgreSQL.17`)

### Configure environment variables

From the project root (`D:\Projects\WealthIQ`), create a private `.env` file:

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

Generate a signing secret:

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Edit `.env` and set:

- `DATABASE_URL` to your PostgreSQL database, for example
  `postgresql+psycopg://wealthiq_app:<password>@localhost:5432/wealthiq`.
- Optionally `TEST_DATABASE_URL` to a separate, disposable database such as
  `.../wealthiq_test`. The test suite refuses to run if it equals
  `DATABASE_URL`, because tests drop and recreate every table.
- `JWT_SECRET_KEY` to the generated value. The placeholder in `.env.example`
  is intentionally rejected by the backend.
- `VITE_API_BASE_URL` to `http://localhost:8000`.
- `CORS_ORIGINS` to the exact browser origin, normally
  `["http://localhost:5173","http://127.0.0.1:5173"]`.
- `AUTH_COOKIE_SECURE=false` for local HTTP development only. Production must
  use HTTPS and `AUTH_COOKIE_SECURE=true`.

Optional browser push: generate a key pair with
`backend\.venv\Scripts\python.exe backend\scripts\generate_vapid_keys.py` and set
`VAPID_PUBLIC_KEY` and `VAPID_PRIVATE_KEY` (see [docs/PLANNING.md](docs/PLANNING.md#alerts-push-and-the-installable-app)).
Optional Setu sandbox: `SETU_AA_*` settings, listed in [docs/SETU.md](docs/SETU.md#credentials-you-need).
Both are off without their settings, and the app works fully without them.

Optional categorization settings (`CATEGORIZATION_REVIEW_THRESHOLD`,
`LLM_CATEGORIZATION_*`, `ANTHROPIC_API_KEY`) are described in
[docs/CATEGORIZATION.md](docs/CATEGORIZATION.md#settings). The LLM fallback is
off by default and the app works fully without it.

Keep the frontend and API on the same hostname (`localhost` by default) so the
HttpOnly, SameSite=Lax session cookie works consistently. Do not put database
credentials or the JWT signing secret in a `VITE_` variable.

### Install dependencies (Windows PowerShell)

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

### Database initialization

Create a login role and the databases once, in `psql` as the `postgres`
superuser (`psql -U postgres`). Choose your own password and put the same
value in `.env`:

```sql
CREATE ROLE wealthiq_app LOGIN PASSWORD 'choose-a-strong-password';
CREATE DATABASE wealthiq OWNER wealthiq_app;
CREATE DATABASE wealthiq_test OWNER wealthiq_app;  -- optional, for tests
```

The backend runs the Alembic migrations automatically when it starts, so the
tables are created on first start. To apply migrations explicitly, run from
the project root:

```powershell
.\backend\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini upgrade head
```

An older local `wealthiq.db` SQLite file from earlier versions is not read or
changed. Its data is not copied to PostgreSQL automatically.

### Run the application

Open two PowerShell terminals in the project root.

Terminal 1 — backend:

```powershell
.\backend\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --app-dir backend
```

The health endpoint is <http://localhost:8000/api/health>. Interactive API
documentation is at <http://localhost:8000/docs>.

Terminal 2 — frontend:

```powershell
Set-Location frontend
npm run dev
```

Open <http://localhost:5173>. Create an account or sign in. The backend stores
an Argon2 password hash and uses a short-lived JWT in an HttpOnly cookie; the
browser sends it with credentialed API requests. The raw token is not stored
in local storage. Signing out invalidates the account's existing tokens.

## Try it

1. Start the backend and frontend as above. The database schema is created
   automatically by the startup migrations.
2. Register a user from the sign-in page. There are no shared demo credentials.
3. Open **Accounts** and choose:
   - **Load freelancer story**: irregular client payments, a large insurance
     premium due in about three weeks, food-delivery leaks, a Netflix price rise
     and unclear payments for the Review queue. Follow
     [docs/DEMO_SCRIPT.md](docs/DEMO_SCRIPT.md).
   - **Load salaried workspace**: a steady monthly salary with budgets, bills
     and a goal.
   Both are generated data, can be loaded only into an empty workspace, and are
   labelled as demo data in the app.
4. To see the provider flow separately, open **Connect Account** and connect
   the synthetic demo bank. It is not a live bank feed.

The full HTTP API, the CSV import rules and how balances are calculated are in
[docs/API.md](docs/API.md). More detail: [categorization](docs/CATEGORIZATION.md),
[Twin](docs/TWIN.md), [budgets, surplus and alerts](docs/PLANNING.md),
[Setu sandbox](docs/SETU.md).

## Checks

Run from the project root:

```powershell
# Backend tests use TEST_DATABASE_URL (a disposable PostgreSQL database) when
# it is set in the environment or .env, otherwise in-memory SQLite.
.\backend\.venv\Scripts\python.exe -m pytest backend\tests -q

# Migrations match the models
.\backend\.venv\Scripts\python.exe -m alembic -c backend\alembic.ini check

# Frontend lint and production build
Set-Location frontend
npm run lint
npm run build
```

## Limitations

- **No live bank connection.** The Setu adapter is sandbox-only, off without
  credentials, and tested against mocked responses. A few details (auth style,
  the `/v2` prefix) must be confirmed with a real sandbox account
  ([docs/SETU.md](docs/SETU.md#points-to-confirm-when-you-get-access)). Plaid and Salt Edge do not
  cover India. Until there is a live connection, transactions are entered by
  hand or imported from CSV.
- **No real-data accuracy.** Categorization is measured on generated narrations
  only. Real statements will score lower, especially for brands missing from
  the merchant list. Confidence is the categorizer's own estimate, not a
  measured accuracy.
- **Outcomes are targets.** There are no real users and no usage analytics, so
  savings, effort, overdraft and engagement outcomes are unmeasured.
- **The Twin is a model, not a promise.** It replays patterns from your recorded
  history, cannot foresee new events, and is rough with under 3 months of
  history. No backtest on real data has been recorded
  ([docs/TWIN.md](docs/TWIN.md#known-limitations)).
- **No money moves.** The app never initiates payments, transfers or
  investments. Accepting a surplus suggestion or marking a bill paid only
  updates WealthIQ's own records.
- **Push** needs VAPID keys and an `https://` or `localhost` origin. It has been
  tested with a mocked push service, not delivered to a real phone.
- A shortfall alert stays in the notification list after the risk passes. It
  is not withdrawn automatically.
- Suggested limits and surplus amounts are rules applied to your own history,
  not financial advice.
- No foreign-exchange conversion: each currency is calculated and shown
  separately.
- Future work: a live AA connection once Setu production access is available,
  a labelled real-statement benchmark, a real-data Twin backtest, and usage
  measurement (with consent) to test the outcome targets.
