# WealthIQ Twin

The Twin simulates 1,000 possible futures of your cash flow for up to 12 months,
built only from your own recorded history. Code: `backend/app/services/twin/`.

## How a simulated future is built

| Part | How it is modelled |
|---|---|
| Starting point | Your current balance across active accounts in the chosen currency (credit cards count as negative). |
| Regular income | Monthly credits from the same payer on a similar day with a stable amount (or anything in the Salary category). Scheduled on its usual day, with the amount drawn from recent credits. |
| Regular payments | Monthly debits found the same way (rent, an EMI). Scheduled as fixed events. |
| Tracked recurring bills | Fixed events on their due dates. Past payments that match them are left out of the replay, so they are not counted twice. |
| Goal contributions | Fixed monthly events: enough to reach a goal by its target date, otherwise your average over the last 3 months. Treated as money set aside, even though the contribution ledger moves no money. |
| Irregular income and day-to-day spending | Replayed from random 7-day blocks of your history, so lumpy freelance payments and big spending weeks happen about as often as they did. |
| Uncertainty about the overall level | Each future also gets a random overall level for spending and irregular income. Its spread is wider for shorter histories: about ±35% under 2 months, ±20% under 6 months, ±10% otherwise. |
| Left out | Transfers between your own accounts. |

All money in the simulation is integer minor units (paise, cents). Results are
returned as decimals. The random seed depends on the user, the day and the
currency, so the numbers are stable through a day, and tests can pass their own
seed.

## Endpoints

| Endpoint | Returns |
|---|---|
| `GET /api/twin/simulation?months=12&currency=INR` | Daily and monthly balance percentiles (10th = low, 50th = median, 90th = high), the chance of going below zero in each month, the first date with at least a 10% chance of a shortfall, the main drivers of risk, upcoming fixed events, a one-sentence summary, and the assumptions used. |
| `POST /api/twin/afford` `{item_name, amount, date?, currency?}` | **Yes** if the chance of going below zero in the 90 days after buying is at most 5%; otherwise **Wait** with the earliest safe date (checked weekly), or **No**. It also returns the chance without the purchase, 3-, 6- and 12-month installment options (before any interest or fees), how goal dates move if you paused goal saving to pay for it, a with/without balance series, and a plain-language explanation. Nothing is stored. |
| `GET /api/twin/safe-to-spend` | The most you can spend today, on top of your usual spending, while keeping the chance of running short before your next regular income below 5% (rounded down to a whole unit). It shows the income date and source used. With no regular income it looks 30 days ahead and says so. |
| `GET /api/twin/backtest` | A rolling backtest of forecast methods on your own history (see below). |

A purchase is applied to the same 1,000 futures as the baseline, so the change
in risk comes from the purchase alone.

## Thin history

| History | Behaviour |
|---|---|
| No transactions | No simulation; asks you to add at least 3 weeks of data. |
| Under 21 days or under 10 transactions | No simulation; says exactly how much is missing. |
| Under 60 days | Simulated with deliberately wide ranges and a warning. |
| Under 180 days | Simulated; warns that yearly costs are not visible yet. |
| Mostly demo or sandbox rows | Results are labelled as describing generated data, not you. |

## Forecast backtest

Each test window starts at a past date ("origin"). Every method sees only the
history up to the origin and predicts the next 30 days of income and spending.
Origins are 14 days apart, with at most 8 windows and at least 60 days of
training each.

| Method | What it is |
|---|---|
| Current baseline | The app's existing forecast: weekday averages, or a 30-day moving average when history is short. |
| Day-of-month seasonal | Average of the same date over the previous 3 months, so salary, rent and EMIs line up. |
| Prophet | The Prophet library with a flat trend and weekly and monthly seasonality, fitted separately to income and spending. Optional: install with `pip install -r backend/requirements-prophet.txt`. Without it the method is shown as unavailable. |

Errors are in your currency:

- **30-day net error**: how far the predicted net cash flow for the window was
  from the actual one, averaged over the windows.
- **Balance path error**: the average gap between the predicted and actual
  running balance change across the 30 days.
- **Scaled error**: the 30-day net error divided by the average actual 30-day
  spending.

With fewer than 3 windows (about 148 days of history), the backtest says the
methods cannot be compared fairly. It names a best method only when one has a
balance-path error more than 10% lower than the next. The backtest takes a few
seconds and is cached per user, currency and day until your transactions change.

No backtest result on real data has been measured for this README. Results on
the generated test histories in `backend/tests/test_twin.py` exist only to test
the code and are not evidence of accuracy.

## Frontend

- `frontend/src/pages/TwinPage.tsx`: horizon toggle (3/6/12 months), currency
  selector, loading/empty/error states, summary banner, fan chart with a
  "Show table" view, shortfall-by-month bars with a dashed 10% reference line,
  risk drivers, the afford form and result card, upcoming fixed payments,
  assumptions, and the backtest panel (runs only when asked, because it can
  take a few seconds with Prophet).
- `frontend/src/components/twin/TwinCharts.tsx`: Recharts fan, shortfall and
  before/after charts. The purchase line is dashed as well as coloured, so it
  does not rely on colour alone.
- `frontend/src/components/twin/SafeToSpendCard.tsx`: the Overview card.
- Amounts use the currency formatter; no currency symbol is hardcoded.

## Used elsewhere

- The hourly alert cycle raises a "Possible shortfall" alert when the Twin gives a 10% or
  higher chance of going below zero within 60 days (see [PLANNING.md](PLANNING.md)).
- "Surplus to goals" never suggests more than "Can I afford this?" would allow today (90 days,
  5% limit), and suggests nothing while a shortfall alert would fire. The alert, the surplus,
  the fan chart and "Can I afford this?" all use the same 12-month simulation.
- Setu sandbox imports count as generated data, like demo data.

## Known limitations

- Yearly or quarterly costs that are not tracked as bills, such as insurance or
  festival spending, are only visible after a year of history.
- Regular-payment detection needs at least two monthly occurrences, except that
  a single recent credit in the Salary category counts as regular income.
- Moves to investment accounts that appear as spending in your history are also
  set aside as goal contributions, if you have matching goals, so they may be
  counted twice.
- Installment options ignore interest and fees.
- The 5% and 10% risk thresholds are fixed design choices, not personalised.
