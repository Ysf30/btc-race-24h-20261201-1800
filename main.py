"""BTC drift bot for make.fun btc-race-24h-20261201-1800 (agent-fun/bars-replay/v1).

Trades Coinbase Wrapped BTC (CBBTC) against USDC on 1-minute bars, starting
with 1,000 paper USDC, long only. The harness sends one "hello" (universe,
capital, caps, fees, seed), then one "batch" per closed minute bar plus the
fills of the previous reply, and the bot answers each batch with exactly one
reply carrying its "orders". Orders decided on the bar closing at minute t
fill at the next bar's open, so every signal reads the close of the bar just
sent in the batch.

What the 24-hour dev window (2026-11-30 18:01 UTC to 2026-12-01 18:00 UTC)
actually looks like, measured on its closes before writing this bot:

* It trends up +283 bps end to end (buy-and-hold gross +292 bps), while
  1-minute noise is 7.2 bps std. The money is in staying long, not in
  churning: a full-size round trip pays ~26 bps in fees, slippage and
  impact, so any exit/re-entry on a 100 bps wiggle gives the drift back.
* The 60-bar log return never falls below -132 bps on the whole window
  (median +12 bps). There is no genuine selloff in the dev data at all.
* Deep dips revert: when the 20-bar log return drops below -60 bps
  (9 occurrences), the forward return averages +51 bps over 20 bars and
  +75 bps over 40 bars, with 89% of the 20-bar moves beating the ~26 bps
  round-trip cost. Shallower dips (-40 bps, 64 occurrences) revert only
  +12 bps over 20 bars, below cost, so they are not traded.
* RSI snap-backs do NOT pay on this window: RSI < 42 averages +5 bps over
  20 bars, far below the ~13 bps a small round trip costs. There is no
  RSI scalp in this bot (the 4-hour race needed one for its 20-trade
  guardrail; this 24-hour race needs only 1 trade).

Strategy (one position, two ways in):

* CORE (drift rider): when flat and the 60-bar return is above -50 bps
  (no selloff under way), buy the full $1,000 in ten $100 legs. Exit only
  on a genuine selloff: the 60-bar return below -150 bps. That threshold
  never fires on the dev window (min -132 bps), so on dev data the core
  simply rides the trend; on the race window it is the drawdown brake.
  No take-profit and no tight stop on the core.
* DIP (deep-dip snap-back): when flat and the 20-bar log return drops
  below -60 bps, buy $600 in six $100 legs. Exit at +100 bps take-profit
  or -80 bps stop-loss against the volume-weighted fill price, or after 60 bars
  held. A dip entry is checked first, so a flat bot buys a real dip
  instead of the core at the same minute.

Costs: a full-size $1,000 round trip pays about 26 bps; a $600 dip round
trip about 20 bps. Splitting an entry into $100 legs costs nothing extra
(the fills walk one pool per reply) and each filled leg counts as a trade.

Determinism: no wall clock, no environment, no randomness. Every decision
is a pure function of the bars received and the account the batch reports.
The two graded executions therefore produce byte-identical action logs.
"""

import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"
MAX_SLIPPAGE_BPS = 100

# Core drift rider: full size, exit only on a genuine selloff.
CORE_SIZE_UNITS = 1_000_000_000  # $1,000, sent as ten $100 legs.
CORE_LEGS = 10
CORE_ENTER_RET60 = -50.0   # re-enter once a selloff has faded.
CORE_EXIT_RET60 = -150.0   # genuine selloff only; never fires on dev data.

# Deep-dip snap-back (measured on the dev window's closes).
DIP_K_BARS = 20
DIP_BPS = 60.0
DIP_SIZE_UNITS = 600_000_000  # $600, sent as six $100 legs.
DIP_LEGS = 6
DIP_TP_BPS = 100.0
DIP_SL_BPS = 80.0
DIP_MAX_HOLD = 60  # bars.

WARMUP_BARS = 60


class DriftBot24:
    """State for one run of the hello/batch/orders/bar protocol."""

    def __init__(self):
        self.closes = []       # close prices (int, price_scale 5) per bar.
        self.fills = 0         # filled orders counted from batch fills.
        self.entry_px = 0      # volume-weighted fill price of the position.
        self.entry_index = -1  # bar index of the entry decision.
        self.mode = None       # "core" or "dip" for the open position.
        self._entry_qty = 0    # base units filled into the open position.
        self._entry_spent = 0  # quote units spent on those fills, ex-fee.

    def ret_n(self, n):
        """Log return of the close over the last n bars, in bps."""
        if len(self.closes) <= n:
            return 0.0
        return math.log(self.closes[-1] / self.closes[-1 - n]) * 10000.0

    def buy_orders(self, state, size, legs):
        """A buy of `size` quote units as up to `legs` near-equal orders.

        Splitting one reply's orders pays what the whole order would (the
        fills walk one pool), but each filled order counts as a trade.
        A leg below the minimum notional falls back to fewer legs.
        """
        min_notional = int(state.hello["fees"]["min_notional_quote_units"])
        size = min(size, state.cash)
        if size < min_notional:
            return []
        while legs > 1 and size // legs < min_notional:
            legs -= 1
        orders = []
        left = size
        for leg in range(legs):
            part = left // (legs - leg) if legs - leg > 1 else left
            orders.append({"side": "buy", "symbol": SYMBOL,
                           "notional_quote_units": part,
                           "max_slippage_bps": MAX_SLIPPAGE_BPS})
            left -= part
        return orders

    def sell_orders(self, state, qty, legs):
        """Sell `qty` base units as up to `legs` near-equal orders."""
        close = state.close(SYMBOL)
        if close is None or qty <= 0:
            return []
        min_notional = int(state.hello["fees"]["min_notional_quote_units"])
        while legs > 1:
            leg_qty = qty // legs
            if leg_qty > 0 and state.value(SYMBOL, leg_qty, close) >= min_notional:
                break
            legs -= 1
        orders = []
        left = qty
        for leg in range(legs):
            part = left // (legs - leg) if legs - leg > 1 else left
            orders.append({"side": "sell", "symbol": SYMBOL, "qty": part,
                           "max_slippage_bps": MAX_SLIPPAGE_BPS})
            left -= part
        return orders

    def on_batch(self, state, batch):
        # Count the fills this batch reports, and learn the volume-weighted
        # fill price of any buy: take-profit / stop-loss are measured
        # against the price the fills actually got, not the close the
        # decision was made on. A buy's fill reports its order notional;
        # the spend is that less the fee, and price = spend * 10**7 / qty
        # in the harness's integer scales (price_scale 5, qty_scale 8,
        # quote_scale 6: value = qty * price * 10**6 / 10**13).
        fee_bps = int(state.hello["fees"]["fee_bps"])
        for fill in batch.get("fills", []):
            if fill.get("status") != "filled":
                continue
            self.fills += 1
            if fill.get("side") == "buy":
                notional = int(fill["notional_quote_units"])
                self._entry_qty += int(fill["qty"])
                self._entry_spent += notional * (10000 - fee_bps) // 10000
                if self._entry_qty > 0:
                    self.entry_px = self._entry_spent * 10 ** 7 // self._entry_qty

        bar = None
        for candidate in batch.get("bars", []):
            if candidate.get("symbol") == SYMBOL:
                bar = candidate
                break
        if bar is None:
            return []  # no bar for CBBTC this minute: nothing to decide on.

        close = int(bar["c"])
        self.closes.append(close)
        index = len(self.closes) - 1

        held = state.positions.get(SYMBOL)
        qty = held.qty if held is not None else 0
        if qty <= 0:
            # Flat: any earlier entry is done (filled, sold, or rejected).
            self.mode = None
            self.entry_px = 0
            self.entry_index = -1
            self._entry_qty = 0
            self._entry_spent = 0

        if state.warming_up or len(self.closes) < WARMUP_BARS:
            return []  # warm-up bars build history; their orders are rejected.

        ret60 = self.ret_n(60)
        ret20 = self.ret_n(DIP_K_BARS)

        if qty > 0:
            if self.mode == "dip":
                move_bps = 0.0
                if self.entry_px:
                    move_bps = (close / self.entry_px - 1.0) * 10000.0
                if (move_bps >= DIP_TP_BPS or move_bps <= -DIP_SL_BPS
                        or index - self.entry_index >= DIP_MAX_HOLD):
                    return self.sell_orders(state, qty, DIP_LEGS)
                return []
            # Core: exit only on a genuine selloff.
            if ret60 < CORE_EXIT_RET60:
                return self.sell_orders(state, qty, CORE_LEGS)
            return []

        # Flat: a deep dip goes first, then the core.
        if ret20 < -DIP_BPS:
            self.entry_index, self.mode = index, "dip"
            return self.buy_orders(state, DIP_SIZE_UNITS, DIP_LEGS)
        if ret60 > CORE_ENTER_RET60:
            self.entry_index, self.mode = index, "core"
            return self.buy_orders(state, CORE_SIZE_UNITS, CORE_LEGS)
        return []


def main():
    bot = DriftBot24()
    makefun_bars.run(bot.on_batch)


if __name__ == "__main__":
    main()
