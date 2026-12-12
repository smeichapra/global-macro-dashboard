import os
import json
import math
import urllib.request
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
STATE_FILE = "data/zone_alert_state.json"

BOT_TOKEN = os.environ.get("TG_BOT_TOKEN_1", "").strip()
CHAT_IDS = [c.strip() for c in os.environ.get("TG_CHAT_ID_1", "").split(",") if c.strip()]
SCAN_MODE = os.environ.get("SCAN_MODE", "intraday").strip().lower()

BASE_MAX_RANGE_RATIO = 0.40
SPECIAL_BASE_MAX_BODY_RATIO = 0.25
MAX_TG_ALERTS_PER_RUN = 3
ZONE_COOLDOWN_SEC = 60 * 60  # 1 Hour

SYMBOLS = [
    # Commodities (Mon-Fri)
    {"ticker": "GC=F", "name": "GOLD (GC)", "decimals": 2, "currencies": ["USD"], "tv": "COMEX:GC1!", "asset": "COMMODITY"},
    {"ticker": "SI=F", "name": "SILVER (SI)", "decimals": 3, "currencies": ["USD"], "tv": "COMEX:SI1!", "asset": "COMMODITY"},
    {"ticker": "CL=F", "name": "CRUDE OIL (CL)", "decimals": 2, "currencies": ["USD"], "tv": "NYMEX:CL1!", "asset": "COMMODITY"},
    {"ticker": "NG=F", "name": "NATURAL GAS (NG)", "decimals": 3, "currencies": ["USD"], "tv": "NYMEX:NG1!", "asset": "COMMODITY"},
    {"ticker": "HG=F", "name": "COPPER (HG)", "decimals": 4, "currencies": ["USD"], "tv": "COMEX:HG1!", "asset": "COMMODITY"},

    # Major & Cross Forex Pairs (Mon-Fri)
    {"ticker": "EURUSD=X", "name": "EURUSD", "decimals": 5, "currencies": ["EUR", "USD"], "tv": "FX:EURUSD", "asset": "FOREX"},
    {"ticker": "GBPUSD=X", "name": "GBPUSD", "decimals": 5, "currencies": ["GBP", "USD"], "tv": "FX:GBPUSD", "asset": "FOREX"},
    {"ticker": "USDJPY=X", "name": "USDJPY", "decimals": 3, "currencies": ["USD", "JPY"], "tv": "FX:USDJPY", "asset": "FOREX"},
    {"ticker": "USDCHF=X", "name": "USDCHF", "decimals": 5, "currencies": ["USD", "CHF"], "tv": "FX:USDCHF", "asset": "FOREX"},
    {"ticker": "AUDUSD=X", "name": "AUDUSD", "decimals": 5, "currencies": ["AUD", "USD"], "tv": "FX:AUDUSD", "asset": "FOREX"},
    {"ticker": "USDCAD=X", "name": "USDCAD", "decimals": 5, "currencies": ["USD", "CAD"], "tv": "FX:USDCAD", "asset": "FOREX"},
    {"ticker": "NZDUSD=X", "name": "NZDUSD", "decimals": 5, "currencies": ["NZD", "USD"], "tv": "FX:NZDUSD", "asset": "FOREX"},
    {"ticker": "EURJPY=X", "name": "EURJPY", "decimals": 3, "currencies": ["EUR", "JPY"], "tv": "FX:EURJPY", "asset": "FOREX"},
    {"ticker": "GBPJPY=X", "name": "GBPJPY", "decimals": 3, "currencies": ["GBP", "JPY"], "tv": "FX:GBPJPY", "asset": "FOREX"},
    {"ticker": "EURGBP=X", "name": "EURGBP", "decimals": 5, "currencies": ["EUR", "GBP"], "tv": "FX:EURGBP", "asset": "FOREX"},
    {"ticker": "EURAUD=X", "name": "EURAUD", "decimals": 5, "currencies": ["EUR", "AUD"], "tv": "FX:EURAUD", "asset": "FOREX"},
    {"ticker": "GBPAUD=X", "name": "GBPAUD", "decimals": 5, "currencies": ["GBP", "AUD"], "tv": "FX:GBPAUD", "asset": "FOREX"},
    {"ticker": "AUDJPY=X", "name": "AUDJPY", "decimals": 3, "currencies": ["AUD", "JPY"], "tv": "FX:AUDJPY", "asset": "FOREX"},
    {"ticker": "CADJPY=X", "name": "CADJPY", "decimals": 3, "currencies": ["CAD", "JPY"], "tv": "FX:CADJPY", "asset": "FOREX"},
    {"ticker": "CHFJPY=X", "name": "CHFJPY", "decimals": 3, "currencies": ["CHF", "JPY"], "tv": "FX:CHFJPY", "asset": "FOREX"},
    {"ticker": "EURCAD=X", "name": "EURCAD", "decimals": 5, "currencies": ["EUR", "CAD"], "tv": "FX:EURCAD", "asset": "FOREX"},
    {"ticker": "GBPCAD=X", "name": "GBPCAD", "decimals": 5, "currencies": ["GBP", "CAD"], "tv": "FX:GBPCAD", "asset": "FOREX"},

    # Major Crypto Coins (24/7 including Sat & Sun)
    {"ticker": "BTC-USD", "name": "BITCOIN (BTC)", "decimals": 2, "currencies": ["USD"], "tv": "BINANCE:BTCUSDT", "binance": "BTCUSDT", "asset": "CRYPTO"},
    {"ticker": "ETH-USD", "name": "ETHEREUM (ETH)", "decimals": 2, "currencies": ["USD"], "tv": "BINANCE:ETHUSDT", "binance": "ETHUSDT", "asset": "CRYPTO"},
    {"ticker": "SOL-USD", "name": "SOLANA (SOL)", "decimals": 2, "currencies": ["USD"], "tv": "BINANCE:SOLUSDT", "binance": "SOLUSDT", "asset": "CRYPTO"},
    {"ticker": "XRP-USD", "name": "RIPPLE (XRP)", "decimals": 4, "currencies": ["USD"], "tv": "BINANCE:XRPUSDT", "binance": "XRPUSDT", "asset": "CRYPTO"},
    {"ticker": "BNB-USD", "name": "BINANCE (BNB)", "decimals": 2, "currencies": ["USD"], "tv": "BINANCE:BNBUSDT", "binance": "BNBUSDT", "asset": "CRYPTO"},
    {"ticker": "DOGE-USD", "name": "DOGECOIN (DOGE)", "decimals": 5, "currencies": ["USD"], "tv": "BINANCE:DOGEUSDT", "binance": "DOGEUSDT", "asset": "CRYPTO"},
    {"ticker": "ADA-USD", "name": "CARDANO (ADA)", "decimals": 4, "currencies": ["USD"], "tv": "BINANCE:ADAUSDT", "binance": "ADAUSDT", "asset": "CRYPTO"},
    {"ticker": "AVAX-USD", "name": "AVALANCHE (AVAX)", "decimals": 2, "currencies": ["USD"], "tv": "BINANCE:AVAXUSDT", "binance": "AVAXUSDT", "asset": "CRYPTO"}
]

def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"sent": {}, "cooldown": {}}

def save_state(state):
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    now_ts = int(datetime.now(IST).timestamp())
    cutoff_14d = now_ts - 14 * 86400
    state["sent"] = {k: v for k, v in state.get("sent", {}).items() if int(v) >= cutoff_14d}
    state["cooldown"] = {k: v for k, v in state.get("cooldown", {}).items() if int(v) >= cutoff_14d}
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)

def fetch_json(url, headers=None, data=None):
    req_headers = {"User-Agent": "Mozilla/5.0"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))

def get_tv_chart_url(tv_sym, tf):
    tf_map = {"3m": "3", "5m": "5", "15m": "15", "1h": "60", "4h": "240", "Daily": "1D", "Weekly": "1W", "Monthly": "1M"}
    base = "https://www.tradingview" + ".com/chart/9EzCRfHA/"
    return f"{base}?symbol={urllib.parse.quote(tv_sym)}&interval={tf_map.get(tf, '60')}"

def fetch_binance_candles(binance_sym, tf):
    b_map = {"3m": "3m", "5m": "5m", "15m": "15m", "1h": "1h", "4h": "4h", "Daily": "1d", "Weekly": "1w", "Monthly": "1M"}
    b_int = b_map.get(tf)
    if not b_int:
        return []
    hosts = ["https://data-api.binance" + ".vision", "https://api.binance" + ".com"]
    for h in hosts:
        try:
            url = f"{h}/api/v3/klines?symbol={binance_sym}&interval={b_int}&limit=300"
            raw = fetch_json(url)
            candles = []
            for k in raw:
                candles.append({
                    "time": datetime.fromtimestamp(k[0] / 1000.0, tz=timezone.utc),
                    "open": float(k[1]), "high": float(k[2]),
                    "low": float(k[3]), "close": float(k[4])
                })
            if len(candles) >= 20:
                return candles
        except Exception:
            continue
    return []

def fetch_yahoo_candles(ticker, interval, range_str):
    hosts = ["https://finance.yahoo" + ".com", "https://finance.yahoo" + ".com"]
    for h in hosts:
        try:
            url = f"{h}/v8/finance/chart/{urllib.parse.quote(ticker)}?interval={interval}&range={range_str}"
            data = fetch_json(url)
            res = data["chart"]["result"][0]
            ts = res.get("timestamp", [])
            q = res["indicators"]["quote"][0]
            candles = []
            for i in range(len(ts)):
                if q["open"][i] is not None and q["close"][i] is not None and q["high"][i] is not None and q["low"][i] is not None:
                    candles.append({
                        "time": datetime.fromtimestamp(ts[i], tz=timezone.utc),
                        "open": float(q["open"][i]), "high": float(q["high"][i]),
                        "low": float(q["low"][i]), "close": float(q["close"][i])
                    })
            if len(candles) >= 20:
                return candles
        except Exception:
            continue
    return []

def aggregate_to_3m(min_candles):
    out, bucket, cur_key = [], [], None
    for c in min_candles:
        b_key = int(c["time"].timestamp()) // 180
        if cur_key is None:
            cur_key = b_key
        if b_key == cur_key:
            bucket.append(c)
        else:
            if bucket:
                out.append({
                    "time": bucket[0]["time"], "open": bucket[0]["open"],
                    "high": max(x["high"] for x in bucket), "low": min(x["low"] for x in bucket),
                    "close": bucket[-1]["close"]
                })
            bucket = [c]
            cur_key = b_key
    if bucket:
        out.append({
            "time": bucket[0]["time"], "open": bucket[0]["open"],
            "high": max(x["high"] for x in bucket), "low": min(x["low"] for x in bucket),
            "close": bucket[-1]["close"]
        })
    return out

def aggregate_to_4h(hourly_candles):
    out = []
    for i in range(0, len(hourly_candles) - 3, 4):
        chunk = hourly_candles[i:i + 4]
        out.append({
            "time": chunk[0]["time"], "open": chunk[0]["open"],
            "high": max(x["high"] for x in chunk), "low": min(x["low"] for x in chunk),
            "close": chunk[-1]["close"]
        })
    return out
def fetch_today_high_news(now_ist):
    today_str = now_ist.strftime("%d-%b-%Y")
    news_map = {}
    urls = [
        "https://nfs.faireconomy" + ".media/ff_calendar_thisweek.json",
        "https://cdn-nfs.faireconomy" + ".media/ff_calendar_thisweek.json"
    ]
    for u in urls:
        try:
            events = fetch_json(u)
            for ev in events:
                if ev.get("impact") != "High":
                    continue
                dt = datetime.fromisoformat(ev["date"]).astimezone(IST)
                if dt.strftime("%d-%b-%Y") == today_str:
                    curr = str(ev.get("country", "")).strip()
                    t_str = dt.strftime("%I:%M %p")
                    news_map[curr] = f"{news_map[curr]}, {t_str}" if curr in news_map else t_str
            return news_map
        except Exception:
            continue
    return news_map


def body_cover_pct(candles, cover_i, target_i):
    t_lo = min(candles[target_i]["open"], candles[target_i]["close"])
    t_hi = max(candles[target_i]["open"], candles[target_i]["close"])
    c_lo = min(candles[cover_i]["open"], candles[cover_i]["close"])
    c_hi = max(candles[cover_i]["open"], candles[cover_i]["close"])
    size = t_hi - t_lo
    return 0.0 if size <= 0 else max(0.0, min(t_hi, c_hi) - max(t_lo, c_lo)) / size


def wick_ok(c):
    eps = 1e-9
    if c["close"] > c["open"]:
        return (c["high"] - c["close"]) > eps
    if c["close"] < c["open"]:
        return (c["close"] - c["low"]) > eps
    return (c["high"] - c["close"]) > eps and (c["close"] - c["low"]) > eps


def detect_fresh_zones(candles, item, tf, news_map):
    zones = []
    n = len(candles)
    if n < 20:
        return zones

    d = item["decimals"]
    current_price = candles[-1]["close"]
    rng_arr, tr_arr, atr_arr, body_ratio_arr = [], [], [], []
    alpha = 1.0 / 14.0

    for i in range(n):
        c = candles[i]
        r = 0.0001 if (c["high"] - c["low"]) == 0 else (c["high"] - c["low"])
        prev_c = c["open"] if i == 0 else candles[i - 1]["close"]
        tr = max(c["high"] - c["low"], abs(c["high"] - prev_c), abs(c["low"] - prev_c))
        rng_arr.append(r)
        tr_arr.append(tr)
        body_ratio_arr.append(abs(c["close"] - c["open"]) / r)
        atr_arr.append(tr if i == 0 else (alpha * tr + (1.0 - alpha) * atr_arr[i - 1]))

    has_high_news = any(curr in news_map for curr in item.get("currencies", []))
    is_safe = not has_high_news
    is_htf = tf in ("Daily", "Weekly", "Monthly")
    is_ltf = tf in ("3m", "5m", "15m")

    idx = 15
    while idx < n - 2:
        if body_ratio_arr[idx - 1] < 0.55 or tr_arr[idx - 1] <= atr_arr[idx - 1]:
            idx += 1
            continue

        legin_rng = rng_arr[idx - 1]
        is_legin_bull = candles[idx - 1]["close"] > candles[idx - 1]["open"]

        pidx = idx - 2
        prev_opp = (candles[pidx]["close"] != candles[pidx]["open"]) and (
            (candles[pidx]["close"] > candles[pidx]["open"]) != is_legin_bull
        )
        if prev_opp and body_cover_pct(candles, pidx, idx - 1) > 0.50:
            idx += 1
            continue

        base_count = 0
        for b in range(idx, min(idx + 3, n - 2)):
            if body_ratio_arr[b] <= 0.50 and rng_arr[b] <= BASE_MAX_RANGE_RATIO * legin_rng and tr_arr[b] < atr_arr[b]:
                base_count += 1
            else:
                break
        if base_count == 0:
            idx += 1
            continue

        base_start = idx
        base_end = idx + base_count - 1
        if base_count == 3:
            nb = base_end + 1
            if nb < n and body_ratio_arr[nb] <= 0.50 and rng_arr[nb] <= BASE_MAX_RANGE_RATIO * legin_rng and tr_arr[nb] < atr_arr[nb]:
                idx += 1
                continue

        base_high = max(candles[m]["high"] for m in range(base_start, base_end + 1))
        base_low = min(candles[m]["low"] for m in range(base_start, base_end + 1))
        max_single_base_rng = max(rng_arr[m] for m in range(base_start, base_end + 1))

        legout_start = base_end + 1
        legout_count = 0
        direction = None
        for k in range(legout_start, min(legout_start + 3, n - 1)):
            ck = candles[k]
            is_gap_up = ck["low"] > base_high and ck["close"] >= ck["open"]
            is_gap_dn = ck["high"] < base_low and ck["close"] <= ck["open"]
            is_strong = (body_ratio_arr[k] >= 0.60) and (tr_arr[k] > atr_arr[k])
            if not (is_strong or is_gap_up or is_gap_dn):
                break

            if (ck["close"] > ck["open"] and ck["close"] > base_high) or is_gap_up:
                if direction in (None, "BULL"):
                    direction = "BULL"
                    legout_count += 1
                else:
                    break
            elif (ck["close"] < ck["open"] and ck["close"] < base_low) or is_gap_dn:
                if direction in (None, "BEAR"):
                    direction = "BEAR"
                    legout_count += 1
                else:
                    break
            else:
                break

        if legout_count < 1:
            idx += 1
            continue
        last_legout_idx = legout_start + legout_count - 1
        if last_legout_idx >= n - 1:
            break

        nidx = last_legout_idx + 1
        next_opp = (candles[nidx]["close"] != candles[nidx]["open"]) and (
            (candles[nidx]["close"] > candles[nidx]["open"]) != (candles[last_legout_idx]["close"] > candles[last_legout_idx]["open"])
        )
        if next_opp and body_cover_pct(candles, nidx, last_legout_idx) > 0.80:
            idx += 1
            continue

        if not wick_ok(candles[idx - 1]):
            idx += 1
            continue
        if not all(wick_ok(candles[w]) for w in range(base_start, last_legout_idx + 1)):
            idx += 1
            continue

        legin_body = abs(candles[idx - 1]["close"] - candles[idx - 1]["open"])
        k0 = legout_start
        move_k0 = (candles[k0]["close"] - candles[idx - 1]["close"]) if direction == "BULL" else (candles[idx - 1]["close"] - candles[k0]["close"])
        if not (move_k0 >= 0.80 * legin_body or abs(candles[k0]["close"] - candles[k0]["open"]) > legin_body):
            idx += 1
            continue

        legin_top = max(candles[idx - 1]["open"], candles[idx - 1]["close"])
        legin_bot = min(candles[idx - 1]["open"], candles[idx - 1]["close"])
        beyond = any(
            (candles[sb]["close"] > legin_top if direction == "BULL" else candles[sb]["close"] < legin_bot)
            for sb in range(legout_start, last_legout_idx + 1)
        )
        if not beyond:
            idx += 1
            continue

        legout_high = max(candles[lh]["high"] for lh in range(legout_start, last_legout_idx + 1))
        legout_low = min(candles[lh]["low"] for lh in range(legout_start, last_legout_idx + 1))
        total_legout_move = (legout_high - base_low) if direction == "BULL" else (base_high - legout_low)
        if not (total_legout_move > legin_rng and total_legout_move >= 3.5 * max_single_base_rng):
            idx += 1
            continue

        zt = None
        entry_price = sl_price = target_price = 0.0
        is_reversal = (direction == "BULL" and not is_legin_bull) or (direction == "BEAR" and is_legin_bull)
        sl_from = (idx - 1) if is_reversal else base_start

        if direction == "BULL":
            max_base_body = max(max(candles[b1]["open"], candles[b1]["close"]) for b1 in range(base_start, base_end + 1))
            entry_price = round(max_base_body, d)
            sl_price = round(min(candles[z1]["low"] for z1 in range(sl_from, last_legout_idx + 1)), d)
            risk = entry_price - sl_price
            if risk <= 0:
                idx += 1
                continue
            target_price = round(entry_price + 3.0 * risk, d)
            min_after = min(candles[a1]["low"] for a1 in range(last_legout_idx + 1, n))
            if legout_high >= target_price and min_after > base_high:
                zt = "RBR" if is_legin_bull else "DBR"
        else:
            min_base_body = min(min(candles[b2]["open"], candles[b2]["close"]) for b2 in range(base_start, base_end + 1))
            entry_price = round(min_base_body, d)
            sl_price = round(max(candles[z2]["high"] for z2 in range(sl_from, last_legout_idx + 1)), d)
            risk = sl_price - entry_price
            if risk <= 0:
                idx += 1
                continue
            target_price = round(entry_price - 3.0 * risk, d)
            max_after = max(candles[a2]["high"] for a2 in range(last_legout_idx + 1, n))
            if legout_low <= target_price and max_after < base_low:
                zt = "RBD" if is_legin_bull else "DBD"

        if not zt:
            idx += 1
            continue

        dist = abs(current_price - entry_price) / current_price
        if is_htf and dist > 0.15:
            idx += 1
            continue

        is_opp_base = False
        is_special = True
        for ob in range(base_start, base_end + 1):
            if direction == "BULL" and candles[ob]["close"] < candles[ob]["open"]:
                is_opp_base = True
            if direction == "BEAR" and candles[ob]["close"] > candles[ob]["open"]:
                is_opp_base = True
            b_max = max(candles[ob]["open"], candles[ob]["close"])
            b_min = min(candles[ob]["open"], candles[ob]["close"])
            if not (body_ratio_arr[ob] <= SPECIAL_BASE_MAX_BODY_RATIO and (candles[ob]["high"] - b_max) > 0 and (b_min - candles[ob]["low"]) > 0):
                is_special = False

        is_gap = (candles[legout_start]["open"] > candles[base_end]["high"]) if direction == "BULL" else (candles[legout_start]["open"] < candles[base_end]["low"])
        zlabel = zt + (" ⚡Gap" if is_gap else "")
        is_multi = legout_count >= 2
        legin_ist = candles[idx - 1]["time"].astimezone(IST).strftime("%Y-%m-%d %H:%M")

        clean_sym = item["ticker"].replace("=X", "").replace("=F", "").replace("-USD", "")
        stable_key = "".join(ch for ch in legin_ist if ch.isdigit())
        zone_id = f"{clean_sym}-{tf}-{zt}-{stable_key}"

        max_dist = 0.0025 if is_ltf else 0.01
        if dist <= max_dist and is_safe:
            score = 1 + (2 if is_special else 0) + (1 if is_multi else 0) + (1 if is_gap else 0) + (1 if is_opp_base else 0)
            if not (is_ltf and score < 4):
                grade = "A+" if score >= 5 else ("A" if score == 4 else ("B+" if score == 3 else "B"))
                zones.append({
                    "zone_id": zone_id, "clean_sym": clean_sym, "name": item["name"],
                    "tf": tf, "zlabel": zlabel, "grade": grade, "dist": dist,
                    "entry": f"{entry_price:.{d}f}", "sl": f"{sl_price:.{d}f}",
                    "target": f"{target_price:.{d}f}", "legin_ist": legin_ist,
                    "tv_url": get_tv_chart_url(item["tv"], tf)
                })

        idx = last_legout_idx + 1
    return zones
def send_tg(html_text):
    if not BOT_TOKEN or not CHAT_IDS:
        print("Missing Telegram credentials")
        return False
    url = "https://api.telegram" + ".org/bot" + BOT_TOKEN + "/sendMessage"
    ok_any = False
    for cid in CHAT_IDS:
        payload = json.dumps({
            "chat_id": cid, "text": html_text,
            "parse_mode": "HTML", "disable_web_page_preview": True
        }).encode("utf-8")
        try:
            res = fetch_json(url, {"Content-Type": "application/json"}, payload)
            if res.get("ok"):
                ok_any = True
        except Exception as e:
            print(f"TG Error [{cid}]: {e}")
    return ok_any


def scan_one_symbol(item, tf_configs, news_map):
    found = []
    for tf, y_int, y_rng in tf_configs:
        candles = []
        if item["asset"] == "CRYPTO" and item.get("binance"):
            candles = fetch_binance_candles(item["binance"], tf)
        if not candles:
            candles = fetch_yahoo_candles(item["ticker"], y_int, y_rng)
            if tf == "3m" and candles:
                candles = aggregate_to_3m(candles)
            elif tf == "4h" and candles:
                candles = aggregate_to_4h(candles)
        if candles and len(candles) >= 20:
            found.extend(detect_fresh_zones(candles, item, tf, news_map))
    return found


def main():
    now_ist = datetime.now(IST)
    dow = now_ist.isoweekday()  # 1=Mon ... 6=Sat, 7=Sun
    is_weekend = dow in (6, 7)

    # Weekend (Sat & Sun): Sirf 24/7 Crypto coins scan honge; Forex/Commodities band rehte hain
    active_symbols = [s for s in SYMBOLS if s["asset"] == "CRYPTO"] if is_weekend else SYMBOLS

    if SCAN_MODE == "swing":
        tf_configs = [("4h", "1h", "6mo"), ("Daily", "1d", "2y"), ("Weekly", "1wk", "5y"), ("Monthly", "1mo", "max")]
    else:
        tf_configs = [("3m", "1m", "5d"), ("5m", "5m", "1mo"), ("15m", "15m", "1mo"), ("1h", "1h", "3mo")]

    print(f"Running {SCAN_MODE.upper()} scan | Weekend={is_weekend} | Symbols={len(active_symbols)}")
    news_map = fetch_today_high_news(now_ist)
    candidates = []

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(scan_one_symbol, item, tf_configs, news_map) for item in active_symbols]
        for fut in as_completed(futures):
            try:
                candidates.extend(fut.result())
            except Exception as e:
                print(f"Worker error: {e}")

    candidates.sort(key=lambda z: z["dist"])

    state = load_state()
    sent_map = state["sent"]
    cd_map = state["cooldown"]
    now_ts = int(now_ist.timestamp())
    sent_count = 0

    for z in candidates:
        if sent_count >= MAX_TG_ALERTS_PER_RUN:
            break
        if z["zone_id"] in sent_map:
            continue

        cd_key = f"{z['clean_sym']}_{z['tf']}"
        if now_ts - int(cd_map.get(cd_key, 0)) < ZONE_COOLDOWN_SEC:
            continue

        msg = (
            f"🔥 <b>GLOBAL ZONE ALERT</b>\n\n"
            f"📌 <b>Asset:</b> <code>{z['name']}</code> | <b>TF:</b> <code>{z['tf'].upper()}</code>\n\n"
            f"📊 <b>Zone:</b> <code>{z['zlabel']}</code> | <b>GRADE {z['grade']}</b>\n\n"
            f"🔵 <b>Entry:</b> <code>{z['entry']}</code>\n\n"
            f"🛑 <b>Stop Loss:</b> <code>{z['sl']}</code>\n\n"
            f"🎯 <b>Target (1:3):</b> <code>{z['target']}</code>\n\n"
            f"📰 <b>News:</b> ✅ SAFE\n\n"
            f"🕒 <b>Zone Date &amp; Time (Legin):</b> <code>{z['legin_ist']} IST</code>\n\n"
            f"🔗 <a href=\"{z['tv_url']}\">View Chart</a>\n\n"
            f"⚠️ <i>Disclaimer: Educational purpose only. Not financial advice; consult a SEBI-registered advisor before making any investment decisions.</i>"
        )

        if send_tg(msg):
            sent_map[z["zone_id"]] = now_ts
            cd_map[cd_key] = now_ts
            sent_count += 1
            print(f"Alert sent: {z['zone_id']} (Grade {z['grade']})")

    save_state(state)
    print(f"Scan complete. Total candidates={len(candidates)}, Alerts sent={sent_count}")


if __name__ == "__main__":
    main()
def main():
    if os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch":
        test_msg = (
            f"🔥 <b>GLOBAL ZONE ALERT (TEST)</b>\n\n"
            f"📌 <b>Asset:</b> <code>BITCOIN (BTC)</code> | <b>TF:</b> <code>15M</code>\n\n"
            f"📊 <b>Zone:</b> <code>RBR ⚡Gap</code> | <b>GRADE A+</b>\n\n"
            f"🔵 <b>Entry:</b> <code>98540.00</code>\n\n"
            f"🛑 <b>Stop Loss:</b> <code>98310.00</code>\n\n"
            f"🎯 <b>Target (1:3):</b> <code>99230.00</code>\n\n"
            f"📰 <b>News:</b> ✅ SAFE\n\n"
            f"🕒 <b>Zone Date &amp; Time (Legin):</b> <code>{datetime.now(IST).strftime('%Y-%m-%d %H:%M')} IST</code>\n\n"
            f"🔗 <a href=\"{get_tv_chart_url('BINANCE:BTCUSDT', '15m')}\">View Chart</a>\n\n"
            f"⚠️ <i>Disclaimer: Educational purpose only. Not financial advice; consult a SEBI-registered advisor before making any investment decisions.</i>"
        )
        send_tg(test_msg)
        print("Manual test alert sent!")
        return

    now_ist = datetime.now(IST)
