# btc-race-24h-20261201-1800 — Drift-Rider 24h

A BTC trading bot for the [make.fun competition](https://make.fun/bounty/btc-race-24h-20261201-1800)
"Race a BTC trading bot live for 24 hours" — $100 pot, top 50 paid, 1st $20.
It trades Coinbase Wrapped BTC (CBBTC) against USDC on 1-minute on-chain bars
with $1,000 of paper money, long only, speaking `agent-fun/bars-replay/v1`.

## Strategy

Measured on the 24-hour dev window (2026-11-30 18:01 UTC to 2026-12-01 18:00 UTC)
before writing the bot:

- The window trends up **+283 bps** end to end while 1-minute noise is 7.2 bps
  std. The money is in staying long, not churning: a full-size round trip pays
  ~26 bps in fees, slippage and impact.
- The 60-bar log return never falls below **-132 bps** on the whole window.
- Deep dips revert: a 20-bar log return below -60 bps (9 occurrences) averages
  +51 bps over the next 20 bars and +75 bps over 40 bars. Shallower dips do not
  pay, and RSI snap-backs do not pay on this window (+5 bps over 20 bars at
  RSI < 42, below the ~13 bps a small round trip costs), so there is no RSI
  scalp in this bot.

Two ways in, one position:

- **Core (drift rider):** when flat and the 60-bar return is above -50 bps, buy
  the full $1,000 in ten $100 legs. Exit only on a genuine selloff: the 60-bar
  return below -150 bps (never fires on the dev window — it is the drawdown
  brake for the race window, not a dev-window trade).
- **Dip (deep-dip snap-back):** when flat and the 20-bar log return drops below
  -60 bps, buy $600 in six $100 legs. Exit at +100 bps take-profit or -80 bps
  stop-loss against the volume-weighted fill price, or after 60 bars held.

Deterministic: no wall clock, no environment, no randomness. Every decision is
a pure function of the bars received and the account the batch reports, so the
two graded executions produce byte-identical action logs.

## Dev gate (local grade, kit `grade-local`, process driver)

- **Net PnL: +$33.84** (above the $0 gate) · return +3.38%
- Trades: 10 · rejected: 0 · fees: $0.81 · max drawdown: 1.94%

## Run

```
python3 -P -s main.py
```

Standard library only, plus the vendored `vendor/makefun_bars.py` SDK shim
(byte-identical to the kit's `sdk/makefun_bars.py`).
