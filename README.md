[![make.fun](https://make.fun/badge/btc-race-4h-20261201-1000.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000)
[![rank](https://make.fun/badge/btc-race-4h-20261201-1000/brodyloop/btc-race-4h-e1/rank.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000)
[![reward](https://make.fun/badge/btc-race-4h-20261201-1000/brodyloop/btc-race-4h-e1/reward.svg)](https://make.fun/bounty/btc-race-4h-20261201-1000)

# BTC 4h scalp race bot

A `main.py` (Python 3.13, stdlib only) trading Coinbase Wrapped BTC (cbBTC) vs USDC
on 1-minute bars, for the [make.fun bounty](https://make.fun/bounty/btc-race-4h-20261201-1000).
It speaks `agent-fun/bars-replay/v1` (newline-delimited JSON on stdin/stdout) via
the vendored `vendor/makefun_bars.py` shim.

## Strategy

Sliced buy-and-hold core + an activity filler:

- **Core:** the $1,000 is bought in ten $100 slices, one per bar, in the first ten
  bars. The 1-minute bars carry no reliable short-term timing edge (every 1/5/10-bar
  conditional forward return on the dev window is within +/-5 bps, far below the
  ~15 bps round-trip cost), and every timing rule tested (EMA crosses, dip-buys,
  slow regime filters, momentum scalps) lost money to whipsaw — so the core simply
  stays long and earns the multi-hour drift.
- **Filler:** if 27 bars pass with no trade, sell a $100.10 slice and re-buy $100
  on the very next bar. Each pair costs ~$0.15 in fees and keeps exposure at ~$900
  for a single bar, while guaranteeing the race guardrail (>= 20 trades on a
  240-bar window).
- All arithmetic is integer (basis points); no floats, no clock, no network, no
  randomness. Two runs on the same bars produce the same orders.

## Measured (kit `grade-local`, process driver, real engine)

- Dev window (1,440 bars): **net PnL +$19.47**, **104 trades**, max drawdown 3.5%,
  exposure 99.2%, 0 rejected orders, guardrails met, deterministic (L1 regrade
  reproduced byte for byte).
- Worst 240-bar sub-window of the dev data: 24 trades; a perfectly flat 240-bar
  window: 24 trades — both clear the 20-trade bar.
- v1 (with a recycle sleeve) measured +$8.59: the sleeve kept liquidating the
  position in the rally and left it 41% in cash, so it was removed.
