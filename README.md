[![make.fun](https://make.fun/badge/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750.svg)](https://make.fun/c/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750/gokonk-7/pump-replay-20261213/rank.svg)](https://make.fun/c/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750/gokonk-7/pump-replay-20261213/reward.svg)](https://make.fun/c/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750)

# Staircase Relay Pyramid — Pump.fun 6h Free Paper Replay (Dec 13)

Deterministic paper-trading bot for the [Pump.fun 6h Free Paper Replay: Top 10 Bots Share $2 (Dec 13)](https://make.fun/c/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750) on make.fun (`pumpfun-replay/v2`, ranked by Net PnL). Starting balance 10 SOL of paper money, house baseline is Hold cash (0 SOL), guardrails are at least 20 distinct mints with a round trip of at least 0.01 SOL each and max drawdown at most 50%. Nothing is traded for real.

## Strategy

Two earlier shapes for this bounty were graded on this kit's dev window and discarded: a washout-dip buyer (core win rate under 5% — on pump.fun a deep dip is usually distribution, not a bargain) and a pure breakout-clearance bot (deeply negative — clearing a local high is what every late buyer does). What survived testing across this and the previous sprint windows is buying a staircase near the running high, then pressing winners:

- **Scored, not just gated.** Every candidate mint is scored 0–100 on five independent signals from its own recent tape: climb smoothness (share of price-up trades in the last 12), flow dominance (buy share of SOL volume and net flow relative to pool size), volume acceleration (SOL per trade in the last 6 vs the 12 before), buyer diversity with a repeat-buyer bonus, and reserve velocity (net SOL the curve absorbed recently, relative to real reserves).
- **Hard vetoes** where one event can kill the trade: a single trade above 9% of the pool, the creator net-selling, a one-trade price jump above 7%, price more than 6% under the running high, a 10-trade rise outside the 0.4–17% band, a stale tape, pools outside 12–40 SOL real reserves.
- **Ranked entries.** Each batch, passing candidates are ranked by score and the best fill the free position slots (max 5 open) — never first-come-first-served.
- **Conviction sizing + pyramid relay.** Stake starts at 0.20 SOL at the score bar and grows quadratically with score toward the 1%-of-real-reserves order cap, in odd-lot lamport amounts. A position up at least 25% with trade rate still accelerating earns one add of ~40% of the initial stake. Only the top 10 places pay and only above holding cash, so variance on the winners is the point; an earlier pyramid trigger (+12%) was tested and removed — it destroyed dev PnL, +25% added to it.
- **Ladder exits.** Hard stop −5%, bank half at +20%, trail the remainder 10% under its peak gain; plus flow-reversal, stale-tape and time stops. Gain is measured against the position's true average cost per token, fees and impact included.
- **Breadth tier.** A lower score bar, wider pool band (6–85 SOL), 0.0137 SOL stake, max 2 open, flat +10% / −5% — it exists only to clear the 20-distinct-mint bar on a quiet final window. A core mint may be re-entered once after an exit, only at a materially higher score.

## Run

```sh
# the grader runs it as: python3 -P -s main.py  (PYTHONHASHSEED=0)
PYTHONHASHSEED=0 python3 -P -s main.py
```

`main.py` speaks the `agent-fun/replay/v2` protocol on stdin/stdout through the kit SDK shim in `vendor/` (standard library only, no dependencies): it reads the hello caps, then one batch per slot, and returns orders. Fully deterministic: no clock, no environment reads, no randomness — two runs produce byte-identical action logs (verified by the kit's L1 regrade).

## Local backtest (dev window)

Official `grade-local` (driver process) on this competition's kit, 13 Dec 2026 — the dev window is the house's frozen sample of pump.fun chain data; the final is a fresh 6h collected after entries close:

| Metric | Result |
| --- | --- |
| Net PnL | **+0.127 SOL** |
| Coins / round trips | 99 / 116 |
| Win rate | 34.5% |
| Max drawdown | 1.56% |
| Guardrails | met (99 coins ≥ 0.01 SOL round trip) |
| L1 regrade | reproduced byte for byte |

Parameter variants were graded on the same dev window across three strategy shapes (dip-buying, breakout, staircase) and, within the shipped shape, score bar, pool band, stake scale, pyramid trigger/size and breadth tightness. The shipped set combines the individually-best, economically-sensible settings — notably a larger base stake and a late pyramid trigger — rather than chasing a single lucky knob. Dev PnL is concentrated in a few runner coins, which is exactly the convex shape a top-10-places-only payout rewards; the 90% interval still crosses zero, as it does for the house baselines on this tape.

## Files

- `main.py` — the bot (readable source, no packed/binary code)
- `vendor/makefun_bot.py` — the kit's Python SDK shim, copied verbatim
- `.makefun/owner.json` — payout wallet

---

Built for [make.fun](https://make.fun/?ref=sqj6a0rx) — free entry, paper money only, no real funds traded.
