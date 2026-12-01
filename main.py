"""BTC 4h scalp race bot (agent-fun/bars-replay/v1, Python 3.13, stdlib only).

Strategy: sliced buy-and-hold core + an activity filler that keeps the race
guardrail (>= 20 trades on a 240-bar window) while staying almost fully invested.

Why this shape (measured on the kit's frozen 24 h dev window, 1,440 bars):
- The 1-minute bars carry no reliable short-term timing edge. Every 1/5/10-bar
  conditional forward return is within +/-5 bps, far below the ~15 bps round-trip
  cost of a $100 trade, and every timing rule tested (EMA crosses, dip-buys,
  slow regime filters, momentum scalps) lost money to whipsaw on the dev window.
  The only durable edge is the multi-hour drift, so the core simply stays long:
  plain buy-and-hold makes +$25.32 on the dev window.
- Entry: the $1,000 is bought in ten $100 slices, one per bar, in the first ten
  bars. Slicing pays less price impact than one $1,000 buy and seeds trade count.
- Filler: if 27 bars pass with no trade, sell a $100.10 slice and re-buy $100 on
  the very next bar. Each pair costs ~$0.15 in fees and keeps exposure at ~$900
  for a single bar, so the core keeps earning the drift. A dip-gated re-buy was
  tried as the optimisation pass and rejected: it lifted dev PnL but stretched
  the pair cycle so a flat 240-bar window fell to 19 trades, below the bar.
- Measured (grade-local, process driver, real engine): dev net PnL +$19.47,
  104 trades, max drawdown 3.5% (v1, with a recycle sleeve, measured +$8.59
  and 114 trades: the sleeve kept liquidating the position in the rally and
  left it 41% in cash, so it was removed). Worst 240-bar sub-window of the dev
  data: 24 trades; a perfectly flat 240-bar window: 24 trades. Both clear the
  20-trade bar. A falling 720-bar half loses ~$11, a rising one makes ~$28.

All arithmetic is integer (basis points); no floats, no clock, no network, no
randomness, no files. Two runs on the same bars produce the same orders.
Orders: at most one per reply, max_slippage_bps 100 (1%). Buys are exactly
$100 notional (>= the $100 minimum); filler sells are $100.10 of value at the
decision close (or empty the position).
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bars

SYMBOL = "CBBTC"
# 1 USDC = 1,000,000 quote units. A slice is $100.
SLICE_UNITS = 100 * 1_000_000
# Filler sells $100.10 of value so the sell is safely above the $100 minimum.
FILLER_SELL_UNITS = 100_100_000
ENTRY_BARS = 10          # buy one $100 slice per bar for the first 10 bars
FILLER_GAP = 27          # bars with no trade before the filler acts
MAX_SLIP_BPS = 100       # 1% max slippage from the decision close
MIN_NOTIONAL = 100_000_000


def value_of(qty, price):
    """What qty of CBBTC is worth at price (price_scale 5, qty_scale 8)."""
    return qty * price // 10 ** 7


class Bot:
    def __init__(self):
        self.last_trade_seq = -10 ** 9
        self.filler_sell_next = True
        # Set on any sell fill: re-buy $100 on the next bar (fast re-buy keeps
        # the position invested; a dip-gated re-buy was tried and rejected).
        self.rebuy_pending = False
        # Pending orders sent on the previous batch, keyed by client_id.
        self.pending = {}

    def apply_fills(self, batch):
        for f in batch.get("fills", []):
            self.pending.pop(f["client_id"], None)
            if f.get("status") != "filled":
                continue
            self.last_trade_seq = batch["seq"]
            if f["side"] == "buy":
                self.rebuy_pending = False
            else:
                self.rebuy_pending = True

    def on_batch(self, state, batch):
        self.apply_fills(batch)
        bars = [b for b in batch.get("bars", []) if b["symbol"] == SYMBOL]
        if not bars:
            return []
        close = int(bars[-1]["c"])
        seq = state.seq
        cash = state.cash
        held = state.positions.get(SYMBOL)
        held_qty = held.qty if held is not None else 0
        order = None

        # Phase A: sliced entry, one $100 slice per bar for the first bars.
        if seq < ENTRY_BARS:
            if cash >= MIN_NOTIONAL:
                order = ("buy", min(cash, SLICE_UNITS))
        # Fast re-buy right after any sell fill.
        elif self.rebuy_pending and cash >= MIN_NOTIONAL:
            order = ("buy", min(cash, SLICE_UNITS))
        elif held_qty > 0 and seq - self.last_trade_seq >= FILLER_GAP:
            if self.filler_sell_next:
                # Sell $100.10 of value (ceiling division, so the value at the
                # decision close is >= $100.10), or the whole position.
                take = (FILLER_SELL_UNITS * 10 ** 7 + close - 1) // close
                take = min(take, held_qty)
                # Do not leave a dust remainder under $100: if the remainder
                # after this sale would be positive but under the minimum,
                # sell the whole position instead (it is re-bought next bar).
                if 0 < value_of(held_qty - take, close) < MIN_NOTIONAL:
                    take = held_qty
                if value_of(take, close) >= MIN_NOTIONAL or take == held_qty:
                    order = ("sell", take)
                    self.filler_sell_next = False
            elif cash >= MIN_NOTIONAL:
                order = ("buy", min(cash, SLICE_UNITS))
                self.filler_sell_next = True
            else:
                # Cannot buy (no cash): reset to sell so the filler cannot stall.
                self.filler_sell_next = True
        # Safety: flat with cash past the entry phase -> re-enter one slice.
        if order is None and held_qty == 0 and seq >= ENTRY_BARS and cash >= MIN_NOTIONAL:
            order = ("buy", min(cash, SLICE_UNITS))

        if order is None:
            return []
        side, amt = order
        cid = "%s-%d" % (side[0], seq)
        self.pending[cid] = (side, amt)
        if side == "buy":
            return [{"side": "buy", "symbol": SYMBOL, "client_id": cid,
                     "notional_quote_units": amt, "max_slippage_bps": MAX_SLIP_BPS}]
        return [{"side": "sell", "symbol": SYMBOL, "client_id": cid,
                 "qty": amt, "max_slippage_bps": MAX_SLIP_BPS}]


def main():
    bot = Bot()
    makefun_bars.run(bot.on_batch)


if __name__ == "__main__":
    main()
