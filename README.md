# Kalshi paper trader

Paper trades Kalshi's 15-minute Bitcoin market (series `KXBTC15M`) to test
strategies before risking money. It only reads public market data. It never logs
in and never places an order.

Each paper trade is 10 contracts at the real ask price, with Kalshi's taker fee.
Results go to `paper_trades.csv`.

## What stays private

This repository is public, but the strategies and results are not in it:

- **Strategies** live in `strategies.py`, which is never committed. On GitHub
  Actions it comes from the `KALSHI_STRATEGIES` secret. `strategies_example.py`
  shows the format.
- **Results** are committed to the `paper-trading` branch as
  `paper_trades.csv.enc`, encrypted with the `KALSHI_PASSWORD` secret.
- **Logs** show no trades or results: the workflow runs the script with `--quiet`.

## Set up GitHub Actions

1. In **Settings → Secrets and variables → Actions**, add two repository secrets:
   - `KALSHI_STRATEGIES`: the whole contents of your `strategies.py`.
   - `KALSHI_PASSWORD`: a long password of your choice. Keep a copy; without it
     the results can't be read.
2. Start it: **Actions → Kalshi paper trading → Run workflow**. After that the
   hourly schedule keeps it going, about 5¾ hours per run, back to back.
3. Stop it: disable the workflow in the Actions tab.

## Read the results

Download `paper_trades.csv.enc` from the `paper-trading` branch, then:

```
openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -md sha256 \
  -in paper_trades.csv.enc -out paper_trades.csv
python3 kalshi_paper.py --report
```

`openssl` asks for the password. On a Mac, if it doesn't recognise `-pbkdf2`,
install a current OpenSSL with `brew install openssl` and use that one.

## Run it on your computer

Needs Python 3.9 or later and nothing else. Put your `strategies.py` next to
`kalshi_paper.py`.

```
python3 kalshi_paper.py              # run until Ctrl+C
python3 kalshi_paper.py --hours 6    # run for 6 hours
python3 kalshi_paper.py --report     # print results and exit
```
