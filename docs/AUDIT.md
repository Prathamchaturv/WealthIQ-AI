# WealthIQ AI — Phase 0 Audit

Date: 2026-12-18 · Commit audited: `71e0e9a` · No code was changed in this phase.

Baseline checks at audit time:

| Check | Result |
|---|---|
| `pytest backend/tests` | 50 passed (1 deprecation warning from Starlette/httpx) |
| `npm run lint` (oxlint) | clean |
| `npm run build` | succeeds |
| Python | 3.14.0, scikit-learn 1.9.1, numpy 2.5.5, Prophet **not installed** |

## 1. Important facts that differ from the brief

- **The database was SQLite, not PostgreSQL.** `core/config.py` defaulted
  to `sqlite:///…/wealthiq.db`, and startup migrations ran only for SQLite.
  One partial unique index (`uq_provider_connections_user_provider_open`)
  declared only `sqlite_where`, so on PostgreSQL it covered every row and a
  disconnected sandbox could never be reconnected.
  **Decision (2026-12-18): move to PostgreSQL, starting with an empty
  database.** Done in this phase: PostgreSQL default URL, startup migrations
  for any file or server database, `psycopg[binary]` in requirements, new
  migration `b6e1c4d8f203` that makes the index partial on PostgreSQL, a
  `TEST_DATABASE_URL` option for tests (guarded so it can never equal
  `DATABASE_URL`), and updated README and `.env.example`. The old
  `wealthiq.db` is left untouched. New migrations must work on PostgreSQL
  and on in-memory SQLite (the fallback for tests).
  **Verified on PostgreSQL 19 (2026-12-18):** migrations reach head and
  match the models with no drift, and the full test suite passes on both
  PostgreSQL and SQLite. The move turned up one real difference:
  `COALESCE(SUM(amount), 0)` returned `0` instead of `0.00` on PostgreSQL.
  All such sums now use `app/db/expressions.py::money_sum`. A
  `DATABASE_AUTO_MIGRATE` setting (default on, off in tests) stops startup
  migrations from clashing with the test fixture's schema.
- **Prophet does not install on this machine** (Python 3.14; Prophet needs
  cmdstan and has no 3.14 wheels). Phase 3 will use a seasonal statistical
  method instead (a numpy-only Holt-Winters / seasonal-naive model), unless
  `statsmodels` installs cleanly.

## 2. Problem statement vs current state

| Problem-statement line | What already works | Missing or weak |
|---|---|---|
| Real-time tracking across multiple accounts, bank-API ingestion | Multiple user-owned accounts (savings/current/credit card/cash/wallet), per-currency balances, CSV import with fingerprint dedupe, a synthetic "WealthIQ Sandbox Bank" behind a provider interface | No real or sandbox aggregator. Refresh is manual (button), not scheduled. No Setu AA adapter; `ProviderConnection` has no consent or session fields. `sync.py` and the router are hard-wired to the demo provider, so there is no provider registry |
| Automatic categorization of raw merchant strings with high accuracy | Keyword rules → TF-IDF word-level logistic regression on 32 hand-written sentences → `Other`. User corrections reused on exact merchant match | Fails on real bank/UPI narrations (see §3.1). No cleaner, no Indian merchant list, no person handling, no review queue, no measured accuracy |
| Forecasting of income, discretionary spend and recurring bills up to 12 months | `GET /api/forecasts/cash-flow` with 30d/3m/6m/12m horizons, per currency, data-sufficiency warning | Forecasts only total income and total expense. Does not split income / discretionary / recurring bills. Ignores known bill dates and goal contributions. No uncertainty range. No backtest |
| Personalized budgeting tips and dynamic spending limits | Insights: category trend, budget approaching/exceeded, bill risk, negative projected balance, bills vs funds, savings opportunity, goal pacing, subscription review. Budgets per category per month | Budget limits are static numbers the user types. Nothing adjusts them from income, bills or goals |
| Bill reminders, push alerts, automatic surplus allocation | Recurring-bill detection (suggestions) and reminders. Hourly reminder loop creates in-app notifications with a per-user unique `event_key` (idempotent). Goal milestones at 25/50/75/100%. Savings contribution ledger | No push and no PWA (no manifest, no service worker, no `public/` folder). No per-alert-type settings (Settings page is a placeholder). No surplus detection or allocation |
| Outcomes (savings, zero effort, avoid overdrafts/late fees, engagement) | Honest wording; README makes no accuracy or results claims | Need measurable targets, a demo story, and a shortfall-probability feature that supports "warn before overdraft" |

## 3. How each subsystem works today

### 3.1 Categorizer — `backend/app/services/categorization.py`

> **Phase 1 update:** replaced by the `backend/app/services/categorization/`
> package. See [CATEGORIZATION.md](CATEGORIZATION.md). The description below is
> the state before Phase 1, kept for the record.

`predict_category(db, user_id, merchant, description, direction)`:

1. Normalizes `merchant + description` (NFKC, casefold, non-word → space).
   No removal of UPI/IMPS/NEFT/POS prefixes, reference numbers, VPA handles
   or IFSC codes.
2. **Correction lookup** (`_manual_merchant_correction`): looks at the user's
   last 500 `categorization_source == "manual"` transactions and compares the
   normalized `merchant` field exactly. It only uses `merchant`, but bank
   narrations usually arrive in `description` with `merchant` empty, so the
   lookup rarely fires on imports. **Bug:** a hit is returned with
   `source="model"` and a fixed 0.95, so the UI labels the user's own
   correction as an "ML estimate".
3. **Keyword rules** (`_RULES`, about 70 keywords): plain substring match on
   the normalized text, returned with a fixed confidence of 0.99. Substrings
   cause false hits: `ola` matches "cola"/"kolar", `rent` matches
   "parent"/"current"/"torrent", `hotel` always maps to Travel (in India it is
   often a restaurant), and `upi transfer` sends every UPI payment to a person
   to Transfers.
4. **Model**: `TfidfVectorizer(ngram_range=(1,2))` on words + `LogisticRegression`
   trained on 32 sentences plus up to 500 manual corrections. **It is retrained
   on every call.** CSV commit (`api/routers/finance.py` ~line 996) calls it once
   per row, so a 5,000-row import trains 5,000 models. Unseen words such as
   "SMART BAZAAR" have no overlapping vocabulary, so the output is close to
   uniform.
5. If confidence is at least **0.30** the label is used, otherwise `Other`
   with source `fallback`. With 16 classes, 0.30 is a weak bar, and nothing is
   flagged for review.

Stored per transaction: `categorization_source` (String(12): manual, rule,
model, fallback, demo, legacy) and `categorization_confidence`. There is no
"why" text, no review flag, no person entity, and no "Friends & Family"
category. Categories are seeded per user from `CATEGORY_TYPES` (16 names).
Tests: one predict test in `test_planning.py`. There is no benchmark.

### 3.2 Forecasting — `backend/app/services/forecasting.py`

- Pulls one year of the user's transactions for one currency and builds daily
  income/expense totals.
- 30d: trailing 12-week weekday averages (needs at least 84 days and 12 txns),
  otherwise a 30-day moving average.
- 3m/6m/12m: trailing 6-month average (needs 6 active months and 30 txns),
  otherwise the daily rate × 30.44.
- The balance starts from the current ledger balance of active accounts in
  that currency (credit cards count as negative).
- Uses Decimal throughout, has a `today` parameter (deterministic in tests),
  and returns `data_sufficiency` plus a warning.
- Gaps: single point estimate, no percentiles, no category split, recurring
  bills and goal contributions are not scheduled as dated events, and no
  error is measured.

### 3.3 Recurring-bill detection — `backend/app/services/planning.py`

- Expense transactions from the last 400 days. Merchant key = merchant or
  description, digits stripped. Grouped with `SequenceMatcher` ≥ 0.88.
- Within a merchant, amounts are clustered (±15% of the median). Clusters with
  at least 3 items and at least 75% of intervals in a frequency band
  (weekly/monthly/quarterly/yearly) become candidates. Confidence is
  0.60 + 0.30 × matching share (capped at 0.95).
- Suggestions only; the user confirms them into `RecurringBill`
  (name, amount, frequency, `due_date`, active). `advance_due_date` rolls dates.
- Gap for the Twin: it uses `datetime.now()` internally with no `today`
  parameter, so simulations cannot be fully deterministic. Phase 3 adds one.

### 3.4 Budgets — `Budget` model + `api/routers/planning.py`

One limit per category per currency for the current calendar month, entered
by hand. Responses include spent, remaining, percentage and status
(approaching starts at 80%). There is no suggestion logic, history or "why".

### 3.5 Goals — `SavingsGoal`, `SavingsContribution`

Target amount, optional target date, and a contribution ledger that moves no
money. Estimated completion only appears after a week of contributions.
Milestone notifications exist. There is no link to surplus and no record of
suggested vs accepted contributions.

### 3.6 Insights and notifications — `services/insights.py`, `services/reminders.py`

- `generate_financial_insights` produces deterministic insights with stable
  ids. The reminder cycle turns them into notifications with
  `event_key = "insight:{id}"`, plus bill-due (3-day window), bill-overdue
  and goal-milestone events.
- Duplicates are prevented by a unique `(user_id, event_key)` index plus a
  savepoint `IntegrityError` guard.
- `Notification.notification_type` is limited to info/warning/success. There
  is no category column (bill/shortfall/budget/goal), which per-type opt-out
  needs, and no delivery channel or push-subscription table.
- The scheduler is an asyncio loop in `main.py`, hourly by default and
  configurable.

### 3.7 Provider interface — `services/providers/`

- `interface.py`: `FinancialDataProvider` Protocol with
  `create_connection_session`, `fetch_accounts`, `fetch_transactions`,
  `refresh_transaction_data`, `disconnect_provider`. DTOs: `ProviderAccount`,
  `ProviderTransaction` (with `external_id`), `ProviderSyncResult`.
- Implementations: `DemoSandboxProvider` (synthetic INR rows anchored on the
  connection date) and `CSVImportProvider`.
- Dedupe: unique `(user, account, provider_transaction_id)` plus a
  fingerprint.
- `sync.py` functions are named `connect_demo_provider`, etc., and build the
  demo provider directly. A Setu adapter needs a small registry, plus
  connection fields for `external_consent_id`, consent status/expiry and the
  last data-session id.

### 3.8 Frontend

Single-page app with page switching via `PageId` in `types.ts` / `App.tsx`
(no router library) and lazy-loaded pages: Overview, Transactions, Accounts,
Connect, Budgets, Bills, Forecasts, Goals, Insights, Settings. The API client
is `lib/finance.ts`. The Transactions page shows "Merchant rule" / "ML
estimate · N%" from `categorization_source`. Settings is a placeholder.

### 3.9 Leftover currency hardcoding

- **Fixed in Phase 1.** `frontend/src/lib/format.ts` lines 27 and 30: `formatCompactCurrency`
  hardcoded `₹` for INR. **Fix in Phase 1:** use `Intl.NumberFormat` with
  `notation: 'compact'` (or the currency symbol from `formatToParts`), so no
  literal symbol remains.
- `'INR'` is repeated as the default and preferred currency in Accounts,
  Bills, Budgets, Goals, Transactions and Forecasts pages (about 25 places).
  These are ISO codes, not symbols, but the "prefer INR, else first account"
  logic is copy-pasted. **Fix:** a single `preferredCurrency(accounts)`
  helper, touched only where a later phase already edits the page.
- Backend messages use the `"{currency} {amount}"` code format, which is
  fine. Demo/seed data uses `"INR"` on purpose.

## 4. Files to touch in each phase

**Phase 1 — Categorization**
- New `backend/app/services/categorization/` package (replaces the single
  module; `__init__` re-exports `predict_category`, `ensure_default_categories`,
  `get_or_create_category`, `CATEGORY_TYPES` so routers keep working):
  `cleaner.py`, `merchants.py` loader, `local_shops.py`, `people.py`,
  `model.py` (char n-gram TF-IDF + linear classifier, trained once and cached,
  with user corrections added per user), `llm_fallback.py` (off by default),
  `pipeline.py`.
- New data: `backend/app/data/merchants_in.yaml` (or JSON; about 300
  merchants by category), `backend/app/data/local_shop_terms.yaml`.
- New scripts: `backend/scripts/generate_training_data.py` →
  `backend/data/generated/narrations.csv`; `backend/scripts/benchmark_categorizer.py`
  → `docs/benchmarks/latest.json`; `backend/scripts/export_labelling_sheet.py`.
- Models and migration: `Transaction` gets `categorization_reason`,
  `needs_review`, `counterparty_key`; new `Counterparty`/person-tag table;
  new `merchant_llm_cache` table; "Friends & Family" category.
- `api/routers/finance.py` (create/update/CSV commit wiring; batch prediction
  for CSV), new review endpoints, `schemas/finance.py`, `core/config.py`
  (threshold, LLM flags), `.env.example`.
- Frontend: `TransactionsPage.tsx` (reason display, review badge), new
  `ReviewQueuePage.tsx`, `lib/finance.ts`, `types.ts`, `App.tsx`,
  `Sidebar.tsx`, `lib/format.ts` (₹ fix).
- Tests: `tests/test_categorization.py` (cleaner, layers, person tagging,
  review threshold, user scoping, LLM disabled path), plus updates to existing
  predict test expectations.

**Phase 2 — AI Accuracy page and review UX**
- Backend: `api/routers/categorization.py` (stats, benchmark results, sample
  explanations, confirm/change/tag endpoints), `schemas/categorization.py`.
- Frontend: new `AccuracyPage.tsx`; refine `ReviewQueuePage.tsx`;
  `Sidebar.tsx`, `App.tsx`, `lib/finance.ts`.

**Phase 3 — Twin backend**
- New `services/twin/` (`history.py` feature extraction, `simulation.py`
  Monte Carlo with numpy seeded RNG and Decimal at the boundaries,
  `affordability.py`, `safe_to_spend.py`, `backtest.py`), new
  `api/routers/twin.py`, `schemas/twin.py`.
- `services/planning.py`: add a `today` parameter to
  `detect_recurring_transactions`.
- Reuses `services/forecasting.py` (baseline) and `services/finance.py`
  (balances).
- Tests: `tests/test_twin.py`. Possibly `requirements.txt`
  (statsmodels only if it installs cleanly).

**Phase 4 — Twin frontend**
- New `TwinPage.tsx`, `components/FanChart.tsx`,
  `components/ShortfallBars.tsx`, `components/AffordabilityCard.tsx`,
  `components/SafeToSpendCard.tsx`; `OverviewPage.tsx` (card only),
  `App.tsx`, `Sidebar.tsx`, `types.ts`, `lib/finance.ts`.

**Phase 5 — Remaining gaps**
- Dynamic budgets: `services/budgeting.py` (new), `api/routers/planning.py`,
  `BudgetsPage.tsx`; migration for `Budget.is_manual_override` and a
  suggestion/reason store.
- Surplus to goals: `services/surplus.py` (new), new
  `goal_allocation_suggestions` table, `SavingsContribution.source`,
  `SavingsGoalsPage.tsx`.
- Alerts/PWA: `frontend/public/manifest.webmanifest`, `public/sw.js`, icons,
  `index.html`, `vite.config.ts`; backend `push_subscriptions` and
  `notification_preferences` tables, `Notification.category` column,
  `services/push.py` (`pywebpush`, VAPID keys from env), `services/reminders.py`
  (shortfall/budget alerts + preference checks), and a real `SettingsPage.tsx`.
- Setu AA: `services/providers/setu_aa.py`, `services/providers/registry.py`,
  generalize `sync.py`, `api/routers/providers.py`, migration for consent
  fields on `provider_connections`, `ConnectAccountPage.tsx`,
  `tests/test_setu_provider.py` (mocked HTTP), `.env.example`.
- Insights: `services/insights.py` (money leak, subscription price increase)
  and `tests/test_insights.py`.

**Phase 6 (only if asked)** People ledger, SMS/PDF import, annual-cost
planner, health score: new services and pages; scoped when requested.

**Phase 7 — Polish**
- `README.md`, `docs/DEMO_SCRIPT.md`, the demo data mode in
  `api/routers/finance.py` (or a new `services/demo_story.py`), and a final
  check.

## 5. Risks and decisions

1. **Database:** decided, PostgreSQL (see §1). Verifying against a real
   server needs PostgreSQL installed locally.
2. **Setu sandbox credentials** are needed in Phase 5 (client id, client
   secret, product instance id from the Setu Bridge sandbox). Without them the
   adapter is built against the documented API shape with mocked tests.
3. **Prophet** is unavailable on Python 3.14, so a seasonal statistical
   method will be the second forecaster.
4. **Honest metrics:** generated-data benchmark numbers will be reported apart
   from real-data numbers. Real-data numbers only exist once you label about
   200 of your own rows.
