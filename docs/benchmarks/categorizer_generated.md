# Categorizer benchmark - generated data

**Data:** generated (synthetic) - not real transactions. Generated 2026-12-18T17:56:07+00:00, seed 11, review threshold 0.55.

Training rows: 10372. Held out from the dictionary, name lists and training data: 82 merchants, 27 shop-name prefixes, 68 first names and 39 surnames.

| Segment | Rows | New: accuracy (all rows) | Auto-categorized | Sent to review | New: accuracy when auto | Model only | Old method |
|---|---:|---:|---:|---:|---:|---:|---:|
| known merchants | 993 | 98.0% | 97.8% | 2.2% | 99.7% | 98.1% | 14.3% |
| unseen big brands | 820 | 48.2% | 49.5% | 50.5% | 71.4% | 48.2% | 16.7% |
| unseen local shops | 1500 | 96.1% | 96.8% | 3.2% | 98.6% | 95.2% | 11.5% |
| unseen people | 1500 | 97.1% | 95.4% | 4.6% | 98.6% | 97.5% | 23.3% |
| other | 500 | 98.8% | 100.0% | 0.0% | 98.8% | 99.0% | 64.4% |

*Accuracy (all rows)* counts the top guess even for rows sent to review. *Accuracy when auto* is measured only on rows that were categorized without review.

## Review threshold trade-off (auto-categorized share / accuracy when auto)

| Segment | 0.40 | 0.55 | 0.70 | 0.85 |
|---|---:|---:|---:|---:|
| known merchants | 99.1% / 98.7% | 97.8% / 99.7% | 97.8% / 99.7% | 97.0% / 99.8% |
| unseen big brands | 65.0% / 63.2% | 49.5% / 71.4% | 38.7% / 74.5% | 23.1% / 78.3% |
| unseen local shops | 98.3% / 97.5% | 96.8% / 98.6% | 95.7% / 99.2% | 1.1% / 70.6% |
| unseen people | 97.6% / 98.1% | 95.4% / 98.6% | 92.3% / 99.1% | 85.5% / 99.8% |
| other | 100.0% / 98.8% | 100.0% / 98.8% | 98.8% / 99.4% | 97.8% / 99.8% |

**Caveat:** Test narrations come from the same generator and templates as the training data. Treat these numbers as an upper bound; only labelled real statements show real accuracy.
