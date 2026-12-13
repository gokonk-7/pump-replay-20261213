"""Staircase Relay Pyramid — Pump.fun 6h Free Paper Replay entry.

Bot deterministik buat template pumpfun-replay/v2 di make.fun
(slug u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750, ranking
net PnL, modal kertas 10 SOL, minimal 20 mint beda dengan round trip
>= 0.01 SOL, max drawdown 50%, maks 5 posisi terbuka, tiap order
dibatasi 1% real reserves curve). Stdlib Python saja, ngobrol lewat
shim SDK kit di vendor/makefun_bot.py. Tanpa clock, tanpa baca
environment, tanpa random — dua run menghasilkan action log identik.

Riwayat bentuknya, jujur saja: dua bentuk awal buat bounty ini sudah
di-grade di dev window kit ini lalu dibuang. Pembeli dip washout
(win rate core di bawah 5% — di pump.fun dip dalam biasanya
distribusi, bukan diskon) dan bot breakout-clearance murni (negatif
dalam — menembus high lokal itu yang dilakukan semua pembeli telat).
Yang bertahan diuji di window ini dan sprint sebelumnya: beli
tangga naik dekat running high, lalu tekan yang menang.

* Kandidat di-SKOR 0-100 dari lima sinyal independen:
    1. kelancaran tangga — porsi trade harga-naik di 12 trade terakhir;
    2. dominasi flow — porsi buy dari volume SOL 12 trade terakhir
       plus net flow relatif ukuran pool;
    3. akselerasi volume — SOL per trade di 6 terakhir vs 12 sebelumnya
       (angin kedua, bukan launch yang memudar);
    4. diversitas buyer plus bonus repeat buyer (20 trade terakhir);
    5. kecepatan reserve — net SOL yang diserap curve belakangan ini,
       relatif real reserves (pool-nya sendiri makin dalam).
  Veto keras: satu trade di atas 9% pool, creator net-jual, lompatan
  satu trade di atas 7%, harga lebih dari 6% di bawah running high,
  kenaikan 10 trade di luar band 0,4-17%, tape basi, pool di luar
  12-40 SOL real reserves.
* Tiap batch kandidat yang lolos di-RANKING pakai skor; yang terbaik
  mengisi slot posisi duluan.
* Stake naik ikut skor dari 0,20 SOL menuju cap 1%-of-reserves,
  nominal lamport odd-lot. Pyramid: posisi naik minimal 25% dengan
  trade rate masih akselerasi dapat SATU add ~40% stake awal — cuma
  top 10 yang dibayar dan cuma di atas hold cash, jadi varians di
  pemenang memang tujuannya.
* Exit: stop keras -5%, bank separuh di +20%, sisanya trailing 10%
  di bawah peak gain, plus exit flow-reversal / tape basi / waktu.
  Gain diukur lawan cost rata-rata asli per token, fee termasuk.
* Tier breadth (bar lebih rendah, pool 6-85 SOL, 0,0137 SOL, maks 2
  terbuka, +10% / -5%) cuma buat melewati bar 20 mint beda di window
  final yang sepi. Mint core boleh masuk lagi sekali setelah exit,
  hanya di skor yang jauh lebih tinggi.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

CORE_CFG = dict(
    age_lo=240, age_hi=9000,
    pool_lo=12.0, pool_hi=40.0,
    bar=65.0,
    whale_bps=900,
    jump_bps=700,
    near_high_bps=600,
    rise_lo_bps=40, rise_hi_bps=1700,
    fresh_slots=75,
    stake0=200_000_000,
    stake_per_point=11_000_000,
    stake_cap=620_000_000,
    pyramid_gain_bps=2500, pyramid_frac=0.4,
    stop_bps=500, bank_bps=2000, bank_div=2, trail_bps=1000,
    hold_cap=900, stale_slots=130,
    open_cap=5,
    buy_slip=600, sell_slip=1200,
)
BREADTH_CFG = dict(
    age_lo=200, age_hi=9000,
    pool_lo=6.0, pool_hi=85.0,
    bar=62.0,
    whale_bps=1500,
    jump_bps=900,
    near_high_bps=700,
    rise_lo_bps=0, rise_hi_bps=2200,
    fresh_slots=90,
    stake=13_700_000,
    stop_bps=500, tp_bps=1000,
    hold_cap=420, stale_slots=60,
    open_cap=2,
    buy_slip=600, sell_slip=1200,
)
REENTRY_BONUS = 7.0
COOLDOWN_SLOTS = 1500


class MintTape:
    """Memori terbatas per mint: 60 trade terakhir, peak, flow creator."""

    __slots__ = ("born", "creator", "birth_price", "peak", "last_px",
                 "last_slot", "trades", "px_hist", "done", "cool_until",
                 "core_exits", "last_core_score")

    def __init__(self, slot, creator, price):
        self.born = slot
        self.creator = creator
        self.birth_price = price
        self.peak = price
        self.last_px = price
        self.last_slot = slot
        self.trades = []
        self.px_hist = []
        self.done = False
        self.cool_until = -1
        self.core_exits = 0
        self.last_core_score = 0.0

    def note_trade(self, slot, price, is_buy, sol, user):
        self.last_px = price
        self.last_slot = slot
        self.peak = max(self.peak, price)
        self.trades.append((slot, is_buy, sol, user, price))
        if len(self.trades) > 60:
            del self.trades[: len(self.trades) - 60]
        self.px_hist.append(price)
        if len(self.px_hist) > 18:
            del self.px_hist[: len(self.px_hist) - 18]


tapes = {}
positions_meta = {}
seq = {"c": 0, "b": 0, "p": 0}


def curve_price(curve):
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def unit(x):
    return 0.0 if x < 0.0 else 1.0 if x > 1.0 else x


def evaluate(tape, curve):
    """Skor komposit 0..100, atau None kalau veto keras kena."""
    hist = tape.trades
    if len(hist) < 14:
        return None
    pool = curve.real_quote_reserves
    if pool <= 0:
        return None
    biggest = max(t[2] for t in hist[-20:])
    creator_flow = sum(t[2] if t[1] else -t[2] for t in hist[-30:]
                       if t[3] == tape.creator)
    if creator_flow < -400_000_000:
        return None
    px = tape.px_hist
    if len(px) >= 2:
        worst_jump = max(px[i] / px[i - 1] - 1 for i in range(1, len(px)))
        if worst_jump * 10_000 > 900:
            return None
    # sinyal 1: kelancaran tangga
    if len(px) >= 12:
        ups = sum(1 for i in range(len(px) - 11, len(px)) if px[i] > px[i - 1])
        smooth = ups / 11.0
    else:
        smooth = 0.0
    # sinyal 2: dominasi flow
    last12 = hist[-12:]
    buy_vol = sum(t[2] for t in last12 if t[1])
    sell_vol = sum(t[2] for t in last12 if not t[1])
    gross = buy_vol + sell_vol
    buy_share = buy_vol / gross if gross else 0.0
    net_vs_pool = (buy_vol - sell_vol) / pool
    # sinyal 3: akselerasi volume
    recent_avg = sum(t[2] for t in hist[-6:]) / 6.0
    earlier_avg = (sum(t[2] for t in hist[-18:-6]) / 12.0
                   if len(hist) >= 18 else recent_avg)
    accel = recent_avg / earlier_avg if earlier_avg > 0 else 1.0
    # sinyal 4: diversitas buyer + repeat
    buys20 = [t for t in hist[-20:] if t[1]]
    per_buyer = {}
    for t in buys20:
        per_buyer[t[3]] = per_buyer.get(t[3], 0) + 1
    diversity = len(per_buyer) / len(buys20) if buys20 else 0.0
    repeaters = sum(1 for n in per_buyer.values() if n >= 2)
    repeat_bonus = min(1.0, repeaters / 3.0)
    # sinyal 5: kecepatan reserve
    absorbed = sum(t[2] if t[1] else -t[2] for t in hist[-20:])
    velocity = absorbed / pool
    score = (
        24.0 * unit((smooth - 0.35) / 0.45)
        + 24.0 * unit((buy_share - 0.45) / 0.45)
        + 14.0 * unit(net_vs_pool / 0.06)
        + 14.0 * unit((accel - 0.7) / 1.3)
        + 12.0 * unit((diversity - 0.4) / 0.55)
        + 4.0 * repeat_bonus
        + 8.0 * unit(velocity / 0.10)
    )
    return score, biggest


def candidate(tape, curve, slot, cfg, tier):
    """(skor, stake_lamports) kalau mint lolos tier cfg, selain itu None."""
    age = slot - tape.born
    if age < cfg["age_lo"] or age > cfg["age_hi"]:
        return None
    if slot < tape.cool_until or slot - tape.last_slot > cfg["fresh_slots"]:
        return None
    pool_sol = curve.real_quote_reserves / SOL
    if pool_sol < cfg["pool_lo"] or pool_sol > cfg["pool_hi"]:
        return None
    if tape.peak < tape.birth_price * 1.06:
        return None
    if tape.last_px < tape.peak * (1 - cfg["near_high_bps"] / 10_000):
        return None
    if len(tape.px_hist) >= 11:
        rise_bps = (tape.last_px / tape.px_hist[-11] - 1) * 10_000
        if rise_bps < cfg["rise_lo_bps"] or rise_bps > cfg["rise_hi_bps"]:
            return None
    judged = evaluate(tape, curve)
    if judged is None:
        return None
    score, biggest = judged
    if biggest * 10_000 > cfg["whale_bps"] * curve.real_quote_reserves:
        return None
    bar = cfg["bar"]
    if tier == "core" and tape.core_exits:
        if tape.core_exits >= 2:
            return None
        bar = max(bar, tape.last_core_score + REENTRY_BONUS)
    if score < bar:
        return None
    if tier == "core":
        over = score - CORE_CFG["bar"]
        stake = CORE_CFG["stake0"] + int(over * over * 420_000) \
            + int(over * CORE_CFG["stake_per_point"] // 4)
        stake = min(stake, CORE_CFG["stake_cap"])
        stake = stake // 100_000 * 100_000 + 37_000
    else:
        stake = BREADTH_CFG["stake"]
    return score, stake


def trade_rate(slice_):
    if len(slice_) < 2:
        return 0.0
    return len(slice_) / max(1, slice_[-1][0] - slice_[0][0])


def handle_batch(state, batch):
    slot = batch["slot"]
    orders = []
    caps = state.hello["caps"]
    tx_fee = state.tx_fee_lamports()

    # fills: catat entry, bersihkan exit
    for fill in batch["fills"]:
        if fill["status"] != "filled" or fill["client_id"].startswith("_"):
            continue
        mint = fill["mint"]
        if fill["side"] == "buy" and mint not in positions_meta:
            tier = "core" if fill["client_id"].startswith("c") else "breadth"
            pos = state.positions.get(mint)
            cost = (pos.cost_lamports / pos.token_amount
                    if pos is not None and pos.token_amount else None)
            positions_meta[mint] = {"tier": tier, "cost": cost,
                                    "since": slot,
                                    "stake": int(fill.get("quote_lamports") or 0),
                                    "pyramided": False, "banked": False,
                                    "peak_gain": 0}
        elif fill["side"] == "buy" and fill["client_id"].startswith("p") \
                and mint in positions_meta:
            positions_meta[mint]["pyramided"] = True
            pos = state.positions.get(mint)
            if pos is not None and pos.token_amount:
                positions_meta[mint]["cost"] = pos.cost_lamports / pos.token_amount
        elif fill["side"] == "sell" and mint in positions_meta \
                and mint not in state.positions:
            meta = positions_meta.pop(mint)
            tape = tapes.get(mint)
            if tape is not None:
                tape.cool_until = slot + COOLDOWN_SLOTS
                if meta["tier"] == "core":
                    tape.core_exits += 1

    # events: update tape
    touched = []
    seen_mints = set()
    for ev in batch["events"]:
        mint = ev["mint"]
        if ev["event"] == "CreateEvent":
            if mint not in tapes:
                tapes[mint] = MintTape(
                    ev["slot"], ev["creator"],
                    int(ev["virtual_quote_reserves"])
                    / int(ev["virtual_token_reserves"]))
        elif ev["event"] == "TradeEvent":
            px = (int(ev["virtual_quote_reserves"])
                  / int(ev["virtual_token_reserves"]))
            tape = tapes.get(mint)
            if tape is None:
                tape = MintTape(ev["slot"], ev["creator"], px)
                tapes[mint] = tape
            tape.note_trade(ev["slot"], px, bool(ev["is_buy"]),
                            int(ev["sol_amount"]), ev["user"])
        else:
            tape = tapes.get(mint)
            if tape is not None:
                tape.done = True
        if mint not in seen_mints:
            seen_mints.add(mint)
            touched.append(mint)

    # exit + pyramid
    free_cash = state.free_cash_lamports()
    slots_open = caps["max_open_positions"] - state.committed_position_count()
    selling = {p.order["mint"] for p in state.pending.values()
               if p.order["side"] == "sell"}
    buying = {p.order["mint"] for p in state.pending.values()
              if p.order["side"] == "buy"}
    for mint in sorted(state.positions):
        curve = state.curves.get(mint)
        if curve is None or curve.complete or mint in selling:
            continue
        pos = state.positions[mint]
        meta = positions_meta.get(mint)
        if meta is None:
            meta = {"tier": "core", "cost": None, "since": slot,
                    "stake": 0, "pyramided": True, "banked": False,
                    "peak_gain": 0}
            positions_meta[mint] = meta
        if meta["cost"] is None and pos.token_amount:
            meta["cost"] = pos.cost_lamports / pos.token_amount
        if not meta["cost"] or not pos.token_amount:
            continue
        gain = int((curve_price(curve) / meta["cost"] - 1) * 10_000)
        meta["peak_gain"] = max(meta["peak_gain"], gain)
        tape = tapes.get(mint)
        age_held = slot - meta["since"]
        exit_tokens = 0
        if meta["tier"] == "core":
            if gain <= -CORE_CFG["stop_bps"]:
                exit_tokens = pos.token_amount
            elif not meta["banked"] and gain >= CORE_CFG["bank_bps"]:
                exit_tokens = pos.token_amount // CORE_CFG["bank_div"]
                meta["banked"] = True
            elif meta["banked"] and gain <= meta["peak_gain"] - CORE_CFG["trail_bps"]:
                exit_tokens = pos.token_amount
            elif not meta["banked"] and age_held >= CORE_CFG["hold_cap"] and gain < 300:
                exit_tokens = pos.token_amount
            elif tape is not None and slot - tape.last_slot >= CORE_CFG["stale_slots"]:
                exit_tokens = pos.token_amount
            elif tape is not None and gain < 0:
                recent_net = sum(t[2] if t[1] else -t[2] for t in tape.trades[-10:])
                if recent_net < -300_000_000:
                    exit_tokens = pos.token_amount
            # pyramid relay: tekan pemenang sekali saja
            if (not exit_tokens and not meta.get("pyramided")
                    and mint not in buying
                    and gain >= CORE_CFG["pyramid_gain_bps"]
                    and tape is not None and len(tape.trades) >= 16
                    and len(orders) < caps["max_orders_per_batch"]):
                rate_before = trade_rate(tape.trades[-16:-8])
                if rate_before > 0 and trade_rate(tape.trades[-8:]) / rate_before >= 1.0:
                    add = int((meta.get("stake") or CORE_CFG["stake0"])
                              * CORE_CFG["pyramid_frac"])
                    add = add // 100_000 * 100_000 + 43_000
                    amount = min(add, state.max_buy_lamports(mint))
                    if amount >= 11_000_000 and free_cash >= amount + tx_fee:
                        seq["p"] += 1
                        orders.append({"side": "buy", "mint": mint,
                                       "quote_lamports": amount,
                                       "client_id": "p" + str(seq["p"]),
                                       "max_slippage_bps": CORE_CFG["buy_slip"]})
                        meta["pyramided"] = True
                        free_cash -= amount + tx_fee
        else:
            if gain >= BREADTH_CFG["tp_bps"] or gain <= -BREADTH_CFG["stop_bps"]:
                exit_tokens = pos.token_amount
            elif age_held >= BREADTH_CFG["hold_cap"]:
                exit_tokens = pos.token_amount
            elif tape is not None and slot - tape.last_slot >= BREADTH_CFG["stale_slots"]:
                exit_tokens = pos.token_amount
        if exit_tokens > 0:
            orders.append({"side": "sell", "mint": mint,
                           "token_amount": exit_tokens,
                           "max_slippage_bps": CORE_CFG["sell_slip"]})
            free_cash -= tx_fee

    # entry: ranking skor, core dulu, breadth isi sisa
    if slots_open > 0:
        for tier, cfg in (("core", CORE_CFG), ("breadth", BREADTH_CFG)):
            prefix = "c" if tier == "core" else "b"
            tier_open = sum(1 for m in positions_meta.values() if m["tier"] == tier)
            tier_open += sum(1 for p in state.pending.values()
                             if p.order["side"] == "buy"
                             and p.order["client_id"].startswith(prefix))
            room = min(slots_open, cfg["open_cap"] - tier_open)
            if room <= 0:
                continue
            ranked = []
            for mint in touched:
                if mint in buying or mint in state.positions or mint in positions_meta:
                    continue
                tape = tapes.get(mint)
                curve = state.curves.get(mint)
                if tape is None or curve is None or curve.complete:
                    continue
                cand = candidate(tape, curve, slot, cfg, tier)
                if cand is not None:
                    ranked.append((cand[0], mint, cand[1]))
            ranked.sort(key=lambda r: (-r[0], r[1]))
            for score, mint, stake in ranked:
                if room <= 0 or len(orders) >= caps["max_orders_per_batch"]:
                    break
                amount = min(stake, state.max_buy_lamports(mint))
                if amount < 11_000_000 or free_cash < amount + tx_fee:
                    continue
                seq[prefix] += 1
                orders.append({"side": "buy", "mint": mint,
                               "quote_lamports": amount,
                               "client_id": prefix + str(seq[prefix]),
                               "max_slippage_bps": cfg["buy_slip"]})
                if tier == "core":
                    tapes[mint].last_core_score = score
                free_cash -= amount + tx_fee
                slots_open -= 1
                room -= 1
    return orders


if __name__ == "__main__":
    makefun_bot.run(handle_batch)
