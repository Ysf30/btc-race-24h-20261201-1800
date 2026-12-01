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

## Dev gate (kit `grade-local`, process driver, on the committed HEAD)

- Status: finished, error None · L1 regrade reproduced byte for byte
- **Net PnL: +$33.837369 USDC** (above the $0 gate) · return +0.033837369
- Trades: 10 · rejected: 0 · win rate 1.000 · fees: $0.813701 USDC
- Max drawdown: 0.019393424 (1.94%) · exposure 0.958 · Sharpe 0.0325
- Net PnL at 2x fees: +$33.012700 USDC · guardrails met
- action_log_sha256: `6539ee2efd5020fddbb9869add1307a1dafa7e92d0cce7a8d3280e21292682a2`
- result_sha256: `31e97e9e3eec16141e6528225044c6d70c6ec5f9bd31f59e6972372f1a8a3cf9`
  (process driver; the server records its own in its sandbox — the only
  difference noted is the grader's own Node version, v24.22.1 here vs
  v26.13.1 on the server, which moves result_sha256, not the score)

The exact replay driver in `analysis/` (not shipped) reproduces this grade
bit-exactly: same PnL, trades, drawdown and fees. Dip-only variant of the
same bot (core entry disabled) scores +$5.11 on the dev window with 35
trades and 0 rejected, so the dip leg is exercised and profitable on its
own; in the full bot it never fires because the core holds throughout.

## Run

```
python3 -P -s main.py
```

Standard library only, plus the vendored `vendor/makefun_bars.py` SDK shim
(byte-identical to the kit's `sdk/makefun_bars.py`).
