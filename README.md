# kalshi-paper

A paper trader for Kalshi's 15-minute Bitcoin market (series `KXBTC15M`). It tests
trading strategies against live prices without risking money.

It only reads public market data. It never logs in and never places an order. Every
"trade" is a row in a CSV file, priced at the real ask at the time.

## How it works

A new market window opens every 15 minutes. For each window, the script:

1. Waits 20 seconds after the window opens, then reads the current market.
2. Builds a history of the recent settled windows: whether the price ended up or
   down, and by how much.
3. Gives that history to each strategy. A strategy answers `"yes"` (the price ends
   up), `"no"` (it ends down) or `None` (no trade).
4. Records a paper buy of 10 contracts at the current ask, with Kalshi's taker fee.
   It skips the trade if that side already costs more than $0.90.
5. Settles each open paper trade once Kalshi publishes the window's result, and
   records the profit or loss.

After each window it prints a table for each strategy: trades, wins, win rate,
profit and loss, and the amount staked.

## Run it

It needs Python 3.9 or later and no other packages.

```
cp strategies_example.py strategies.py    # then put your own strategies in it
python3 kalshi_paper.py                   # run until you press Ctrl+C
python3 kalshi_paper.py --hours 5.75      # run for a set time, then exit
python3 kalshi_paper.py --report          # print the results and exit
python3 kalshi_paper.py --quiet           # print nothing about trades or results
```

You can stop and restart it at any time. It picks up open paper trades from
`paper_trades.csv` and settles them.

## Strategies

A strategy is a function that takes the history and returns `"yes"`, `"no"` or
`None`. The history is a list of settled windows, oldest first:

```python
[{"up": True, "move": 0.002}, {"up": False, "move": -0.001}]
```

`move` is the fractional price change over the window, so `0.002` is 0.2%.

`strategies.py` is kept out of this repository. `strategies_example.py` shows the
format with a placeholder strategy.

## Run it on GitHub Actions

The workflow in `.github/workflows/kalshi-paper.yml` runs the script on a schedule,
about 5 hours 45 minutes at a time, back to back.

- **Secrets.** Add two repository secrets: `KALSHI_STRATEGIES` (the contents of your
  `strategies.py`) and `KALSHI_PASSWORD` (a password used to encrypt the results).
- **Start and stop.** To start, go to Actions and choose Run workflow. To stop,
  disable the workflow.
- **Results.** The workflow runs with `--quiet`, so the public logs show nothing
  about trades. It saves the results as `paper_trades.csv.enc`, encrypted with your
  password, on the `paper-trading` branch.

To read the results:

```
openssl enc -d -aes-256-cbc -pbkdf2 -iter 200000 -md sha256 \
  -in paper_trades.csv.enc -out paper_trades.csv
python3 kalshi_paper.py --report
```

## Limits

- Paper results are not real results. The script assumes every trade fills in full
  at the ask and does not model how many contracts are on offer at that price.
- The fee uses the taker formula in the script: 0.07 × contracts × price ×
  (1 − price), rounded up to a cent. Check it against Kalshi's current fee schedule.
- This is a personal experiment and not financial advice.
