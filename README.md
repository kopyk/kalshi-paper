# kalshi-paper

Personal experiment. Nothing to see here.

## Notes to self

- Needs two repository secrets: `KALSHI_STRATEGIES` (contents of `strategies.py`)
  and `KALSHI_PASSWORD`.
- Start: Actions → Run workflow. Stop: disable the workflow.
- Results are in `paper_trades.csv.enc` on the `paper-trading` branch. To read them:

```
openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -md sha256 \
  -in paper_trades.csv.enc -out paper_trades.csv
python3 kalshi_paper.py --report
```
