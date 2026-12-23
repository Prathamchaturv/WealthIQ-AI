# Transaction categorization

WealthIQ categorizes each transaction in layers. The first layer that is sure
enough decides, and the transaction stores which layer it was and why, so the
app can always show the reason. The code is in
`backend/app/services/categorization/`.

## Layers, in order

| # | Layer | Source label | Confidence | Example reason |
|---|---|---|---|---|
| 0 | **Cleaner** strips UPI/IMPS/NEFT/POS/ACH prefixes, reference numbers, IFSC and bank codes, masked card numbers, VPA handles and generic remarks, and keeps the payee name and the remark separately. | – | – | – |
| 1 | **Your corrections**: an earlier manual choice for the same cleaned payee name and direction. | `correction` | 0.97 | You categorized 'Sharma Stores' as Groceries. |
| 2 | **Person tags**: someone you tagged as friend, family, landlord, household help, tutor or other. | `person_tag` | 0.97 | You tagged Sunita Devi as household help. |
| 2a | **Own-account transfers**: phrases such as 'self transfer', 'own a/c', 'to self' or 'FD booking' anywhere in the narration (`transfer_keywords` in `local_shop_terms.json`). These go to Transfers, which the Twin leaves out of spending. | `keyword` | 0.90 | Looks like a transfer between your own accounts ('self transfer'). |
| 3 | **Merchant list**: about 400 Indian brands with their narration aliases (`backend/app/data/merchants_in.json`). Handles truncated and run-together names. | `dictionary` | 0.97 | Matched Swiggy in the merchant list. |
| 4 | **Income keywords** (salary, invoice or 'inv', interest, dividend, refund…). Keywords in the remark beat words in the payer's name. | `keyword` | 0.90 | Incoming payment mentions 'salary'. |
| 5 | **Bank charges and ATM** (cheque bounce, SMS charges, GST…). | `keyword` | 0.90 | Bank charge: 'chq bounce'. |
| 6 | **Local-shop words** (kirana, medical, sweets, tailor, petrol pump…) in `backend/app/data/local_shop_terms.json`. | `local_shop` | 0.80 | Shop name contains 'kirana'. |
| 7 | **Person rule**: a UPI/IMPS/NEFT payee that looks like a person's name goes to Friends & Family. A remark of rent or PG goes to Housing, maid/cook to Housing, tuition to Education. | `person_rule` | 0.85 (full name) / 0.70 (first name only) | 'Rahul' looks like a person's name. The remark mentions rent. |
| 8 | **Text model**: character 2–4-gram TF-IDF with logistic regression, trained on generated narrations plus your own corrections (weighted, per user, cached). | `model` | the model's probability | Text model is 82% sure… |
| 9 | **Optional LLM lookup**: off by default. Sends only the cleaned merchant name (letters only, at most 60 characters) and the direction. Never amounts, account numbers, references or people's names. Answers are cached per user and merchant. | `llm` | 0.75 | – |
| 10 | **Needs review**: if nothing reached the review threshold (default 0.55), the best guess is kept but the transaction goes to the Review queue. | `model` / `fallback` | below threshold | Needs review: … |

Your answer in the Review queue is saved as a manual choice. With "Apply to
the whole payee" ticked, other waiting transactions from the same payee are
updated too, and future ones match at layer 1.

## Review queue

- One card per payee: one answer covers every waiting transaction from that
  payee in the same direction.
- One click accepts the guess. The text model's other top choices are buttons
  next to it, and any category is one dropdown away.
- Select several cards and accept all their guesses at once.
- Keyboard: up/down (or J/K) move, Enter (or A) accepts the guess, 1–3 pick a
  suggestion, X selects.
- A **Spot check** tab shows 10 random transactions the categorizer handled on
  its own, for you to mark right or wrong.

## Measuring accuracy on your own data (AI Accuracy page)

Every time you check a prediction (in the review queue, in a spot check, or by
changing a category on the Transactions page), the app saves what it guessed
and what you chose in `categorization_feedback`. The AI Accuracy page reports:

| Figure | What it means | Bias |
|---|---|---|
| Accuracy on a random check | Share of spot-checked transactions where the guess was right, with a 95% Wilson range | None: the transactions are picked at random from the automatically categorized ones. This is the fair figure. |
| Review guesses you kept | Share of review-queue guesses you accepted | Low by design: these are the uncertain ones |
| Edits | Share of category changes where you picked the guessed category anyway | Very low by design: people mostly change the wrong ones |
| By layer / by confidence | The above split by deciding layer and confidence band | Mix of the above; flagged "few" under 30 checks |

Your manual choices, demo data and rows from before Phase 1 are not
predictions, so they are never counted. All figures are per user.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `CATEGORIZATION_REVIEW_THRESHOLD` | `0.55` | Below this confidence a transaction goes to the Review queue. |
| `LLM_CATEGORIZATION_ENABLED` | `false` | Turns on layer 9. The app works fully without it. |
| `LLM_CATEGORIZATION_MODEL` | `claude-opus-5-5` | Model used for layer 9. Server-side refusal fallbacks are enabled. |
| `LLM_CATEGORIZATION_MAX_CALLS_PER_BATCH` | `10` | Maximum new lookups per request or CSV import. |
| `ANTHROPIC_API_KEY` | unset | Optional. Without it, the SDK also accepts a profile from `ant auth login`. |

## Benchmark

`backend/scripts/benchmark_categorizer.py` measures the categorizer on rows
whose merchants, shop names and people were **held out**: removed from the
merchant list, the name lists and the model's training data. This tests how
it does on things it has never seen, not on memorized names.

### Generated data (not real transactions)

Seed 11, review threshold 0.55, 10,372 training rows. Held out: 82 merchants,
27 shop-name prefixes, 68 first names and 39 surnames. Full report:
[benchmarks/categorizer_generated.md](benchmarks/categorizer_generated.md).

| Segment | Rows | Accuracy (all rows) | Auto-categorized | Sent to review | Accuracy when auto | Old method |
|---|---:|---:|---:|---:|---:|---:|
| Known merchants | 993 | 98.0% | 97.8% | 2.2% | 99.7% | 14.3% |
| Unseen big brands | 820 | 48.2% | 49.5% | 50.5% | 71.4% | 16.7% |
| Unseen local shops | 1,500 | 96.1% | 96.8% | 3.2% | 98.6% | 11.5% |
| Unseen people | 1,500 | 97.1% | 95.4% | 4.6% | 98.6% | 23.3% |
| Other (income keywords, bank charges, refunds) | 500 | 98.8% | 100.0% | 0.0% | 98.8% | 64.4% |

How to read this honestly:

- These rows come from the same generator that made the training data, so the
  formats are familiar to the model. **Real statements will score lower.**
  Treat these numbers as an upper bound, not as expected accuracy.
- An unseen big brand (a brand missing from the merchant list) is the hard
  case: about half go to review, and 71% of the rest are right. The answer
  is to grow the merchant list and learn from your corrections, not to trust
  the model more.
- The "old method" is the pre-Phase-1 categorizer (a few merchant rules and a
  model trained on 32 sentences), run on the same rows.
- No accuracy figure for real transactions has been measured yet.

### Real data

Not measured yet. To measure it on your own statement:

```powershell
# 1. Make a labelling sheet (keeps 200 random rows; stays on your computer)
.\backend\.venv\Scripts\python.exe backend\scripts\export_labelling_sheet.py statement.csv --sample 200
# 2. Fill the true_category column in labelling_sheet.csv
# 3. Score it; writes docs/benchmarks/categorizer_real.md
.\backend\.venv\Scripts\python.exe backend\scripts\benchmark_categorizer.py --real labelling_sheet.csv
```

The labelling sheet contains your narrations and amounts. `labelling_sheet*.csv`
is listed in `.gitignore`. Do not commit it or share it.

### Other scripts

```powershell
# Write the generated training data to backend/data/generated/narrations.csv (git-ignored)
.\backend\.venv\Scripts\python.exe backend\scripts\generate_training_data.py
# Re-run the generated benchmark (about 30 seconds)
.\backend\.venv\Scripts\python.exe backend\scripts\benchmark_categorizer.py
```

## Known limitations

- The merchant list covers about 400 Indian brands. Brands outside it rely on
  the model and go to review about half the time.
- Person detection relies on a list of common Indian first names and surnames.
  An unusual name with no remark may be treated as a shop or sent to review.
- The text model retrains in memory for each user who has corrections (about
  2–3 seconds the first time, then cached), and loads up to 300 recent
  corrections.
- Bank narration formats vary by bank and change over time. The cleaner
  handles the common SBI, HDFC, ICICI, Axis and Kotak formats seen in the
  generator.
