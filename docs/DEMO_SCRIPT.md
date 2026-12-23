# 5-minute demo script: the freelancer story

**Persona.** Aarav (generated), a freelance designer in Bengaluru. Client payments are irregular,
a family health-insurance premium of INR 52,000 is due in about three weeks, food-delivery orders
add up, and Netflix just went up in price. Everything in this story is **generated demo data**:
it is labelled that way on the Accounts page ("Demo Bank (generated data)"), in transactions,
and on every Twin answer. Say so at the start; it is part of the pitch.

Exact amounts and dates depend on the day you run it (bills and goals are placed relative to
today). The shape of the story was checked on every other day of a month and on several dates
across 2026-27, and a backend test plays it through end to end on the day the tests run
(`backend/tests/test_demo_story.py`).

## Before the meeting (2 minutes, not part of the 5)

1. Start the backend and frontend (see the README).
2. Register a fresh user (e.g. `demo+1@example.com`).
3. **Accounts** -> **Load freelancer story** -> confirm.
4. Open **WealthIQ Twin** once so the first simulation is warm.
5. Keep this script open. Have the invoice text ready to paste: `NEFT CR NORTHWIND LABS INV-2107`.

## 0:00 - 1:15  Categorization you can check (Review Queue, AI Accuracy)

**Review Queue.** "Bank narrations are messy: UPI handles, POS codes, phone numbers. WealthIQ runs
them through layers (cleaner, merchant list, keywords, person names, a text model) and every
transaction says *why* it got its category. When it is unsure, it asks."

- Point at a card such as **POS ... VKR ENTERPRISES** or a bare phone-number UPI payment: the guess,
  the confidence, and the model's runner-up.
- On **WeWork**, pick the category you would use (Housing for a desk rental), tick
  **Apply to the whole payee**, and accept. "One answer fixed every WeWork payment, and future ones
  will follow."
- Switch to **Spot check** and judge three or four random automatic decisions. (If the client
  "KESTREL APPS PVT LTD" appears, the model calls it Salary: a real mistake, and correcting it
  shows the loop working.)

**AI Accuracy.** "This page only reports what has been measured."

- The tiles count your checks. The amber note says the checks were on demo data, so they describe
  the categorizer on generated narrations, not on a real statement.
- Scroll to **Offline benchmark**: measured on generated data only (known merchants 98.0% correct;
  unseen big brands 48.2%, half of which are sent to review). "There is no real-statement number yet,
  and the app says so. The labelling script to measure one is ready."

## 1:15 - 2:30  The Twin fan chart (WealthIQ Twin)

"Instead of one forecast line, the Twin replays Aarav's own income and spending patterns into
1,000 possible futures over 12 months."

- The headline sentence and **Risk passes 10% on** tile: the date lines up with the insurance
  premium, about three weeks out.
- The fan chart: the median line and the 10th-90th percentile band; the band widens because client
  payments are irregular. **Show table** gives the same numbers for anyone who cannot read the chart.
- **What moves your balance most**: "Irregular income varies a lot", "Large bill: Family health insurance premium".
- Mention the demo-data banner: the Twin always says when the history is mostly generated.

## 2:30 - 3:15  "Can I afford this?"

- What is it: `Laptop`, amount `65000`, **Check**.
- Answer: **No**. Show the chance of going below zero with and without it, the installment table
  (3/6/12 months, each marked within or over the 5% limit), and the effect on goal dates.
- "The rule is explicit: yes only if the chance of going below zero in the next 90 days stays at
  5% or less."

## 3:15 - 4:00  Alerts

- Open the bell: **Possible INR shortfall around <date>** (raised because 10% or more of simulated
  futures go below zero within 60 days), **Small payments to Swiggy add up**, **Netflix costs more
  than before**, and **Food & Dining budget nearly reached**.
- **AI Insights** shows the same findings with the numbers behind them.
- **Settings**: one switch per alert type, **Check now**, and browser push (works once VAPID keys are
  set; push has been tested against a mocked push service only). The app can be installed as a PWA.

## 4:00 - 5:00  Goal auto-allocation (Savings Goals)

1. **Savings Goals** -> the **Surplus to goals** card says *Hold off for now*: "The same rule that
   raised the alert stops it suggesting you put money aside while a shortfall is likely."
2. "Now a client pays." **Transactions** -> **Add transaction**: Type **Income**, account
   **Freelance Current**, amount `120000`, description `NEFT CR NORTHWIND LABS INV-2107`, category
   left empty. It is categorized as Freelance Income from the invoice number.
3. Back to **Savings Goals**: the card now suggests a surplus (typically INR 25,000-45,000) split
   between **New laptop** and **Emergency fund**, each with a reason ("Covers this month's ... needed
   to reach it by ...", "a share of the extra ..."). Open **How this was worked out**: balance, bills,
   regular payments, unspent budgets, a one-month safety buffer, and the Twin limit.
4. Click **Add INR ... to goals**. "Recorded in WealthIQ only: the app never moves money."
5. If time allows, go back to **Can I afford this?**: a smaller amount such as `20000` is now a
   **Yes**, and the surplus never exceeds what that check allows.

## Likely questions and honest answers

- **Is this connected to a real bank?** No. Accounts here are manual, CSV-imported, or demo data. A Setu
  Account Aggregator *sandbox* adapter exists. It is off until credentials are added, it imports only
  Setu's mock data (labelled "Sandbox mock data"), and so far it has been tested against mocked
  responses only.
- **How accurate is the categorizer?** On generated data, see the table above. On real statements it
  has not been measured yet; the AI Accuracy page will show it once you label a sample or spot-check
  real transactions.
- **Does it really increase savings?** That is a target (see the README), not a result: there are no
  real users yet.
- **Why did the risk change so much after one payment?** The client payment was about 1.5 months of
  spending, and the premium was the main near-term risk. The Twin still shows long-run risk from
  irregular income.
