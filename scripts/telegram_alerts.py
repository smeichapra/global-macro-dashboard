import os
import json
import html
import urllib.request
import urllib.parse
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
STATE_FILE = "data/alert_state.json"

BOT_TOKEN = os.environ.get("TG_BOT_TOKEN_1", "").strip()
CHAT_IDS = [c.strip() for c in os.environ.get("TG_CHAT_ID_1", "").split(",") if c.strip()]
FRED_KEY = os.environ.get("FRED_API_KEY", "").strip()


def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"sent": {}, "last_cal_msg": {}}


def save_state(state):
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    cutoff = (datetime.now(IST) - timedelta(days=7)).strftime("%Y-%m-%d")
    state["sent"] = {k: v for k, v in state.get("sent", {}).items() if k[:10] >= cutoff}
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def fetch_json(url, headers=None, data=None):
    req_headers = {"User-Agent": "Mozilla/5.0"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, data=data, headers=req_headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        return json.loads(resp.read().decode("utf-8"))


def send_tg(html_text, reply_to=None):
    if not BOT_TOKEN or not CHAT_IDS:
        print("Missing Telegram credentials")
        return None
    url = "https://api.telegram" + ".org/bot" + BOT_TOKEN + "/sendMessage"
    first_id = None
    for cid in CHAT_IDS:
        payload = {
            "chat_id": cid,
            "text": html_text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True
        }
        if reply_to:
            payload["reply_to_message_id"] = int(reply_to)
        try:
            res = fetch_json(
                url,
                headers={"Content-Type": "application/json"},
                data=json.dumps(payload).encode("utf-8")
            )
            if res.get("ok") and not first_id:
                first_id = res["result"]["message_id"]
        except Exception as e:
            print(f"TG Error [{cid}]: {e}")
    return first_id


def get_all_market_quotes():
    tv_tickers = [
        "SP:SPX", "NASDAQ:IXIC", "DJ:DJI", "CBOE:VIX", "NSE:INDIAVIX",
        "NASDAQ:NVDA", "NASDAQ:MSFT", "NASDAQ:AAPL", "NASDAQ:META", "NASDAQ:TSLA", "NASDAQ:AMZN",
        "INDEX:NKY", "XETR:DAX", "FX:EURUSD", "FX:USDJPY",
        "TVC:US10Y", "TVC:DXY", "FX_IDC:USDINR",
        "COMEX:GC1!", "COMEX:SI1!", "NYMEX:CL1!", "COMEX:HG1!", "NSE:NIFTY"
    ]
    out = {t: {"price": 0.0, "pct": 0.0} for t in tv_tickers}
    try:
        tv_url = "https://scanner.tradingview" + ".com/global/scan"
        payload = json.dumps({
            "symbols": {"tickers": tv_tickers},
            "columns": ["close", "change"]
        }).encode("utf-8")
        res = fetch_json(tv_url, {"Content-Type": "application/json"}, payload)
        for row in res.get("data", []):
            sym = row.get("s")
            d = row.get("d", [])
            if sym in out and len(d) >= 2 and d[0] is not None:
                out[sym] = {"price": float(d[0]), "pct": float(d[1] or 0.0)}
    except Exception as e:
        print(f"TV Batch Error: {e}")

    # India VIX backup scan (India endpoint)
    if out["NSE:INDIAVIX"]["price"] == 0.0:
        try:
            in_url = "https://scanner.tradingview" + ".com/india/scan"
            p_in = json.dumps({"symbols": {"tickers": ["NSE:INDIAVIX"]}, "columns": ["close", "change"]}).encode("utf-8")
            r_in = fetch_json(in_url, {"Content-Type": "application/json"}, p_in)
            d = r_in["data"][0]["d"]
            if d and d[0]:
                out["NSE:INDIAVIX"] = {"price": float(d[0]), "pct": float(d[1] or 0.0)}
        except Exception:
            pass
    return out



def get_fred_latest(series_id):
    if not FRED_KEY:
        return None
    try:
        base = "https://api.stlouisfed" + ".org/fred/series/observations?series_id="
        url = f"{base}{series_id}&api_key={FRED_KEY}&file_type=json&sort_order=desc&limit=5"
        data = fetch_json(url)
        for obs in data.get("observations", []):
            if obs.get("value") != ".":
                return round(float(obs["value"]), 2)
    except Exception:
        pass
    return None


def get_gift_nifty(nifty_spot, sp_pct, nq_pct):
    try:
        tv_url = "https://scanner.tradingview" + ".com/global/scan"
        payload = json.dumps({
            "symbols": {"tickers": ["NSEIX:NIFTY1!"]},
            "columns": ["close", "change", "change_abs"]
        }).encode("utf-8")
        res = fetch_json(tv_url, {"Content-Type": "application/json"}, payload)
        d = res["data"][0]["d"]
        if float(d[0]) > 10000:
            return {"price": float(d[0]), "pct": float(d[1]), "pts": round(float(d[2]))}
    except Exception:
        pass
    spot = nifty_spot if nifty_spot > 10000 else 25920.0
    ov_pct = (sp_pct * 0.20) + (nq_pct * 0.10)
    pts = round(spot * (ov_pct / 100))
    return {"price": spot + pts, "pct": ov_pct, "pts": pts}


def icon(val):
    return "🟢" if val > 0.01 else ("🔴" if val < -0.01 else "⚪")


def f_num(val, dec=2):
    return f"{val:,.{dec}f}"


def f_pct(val):
    return f"({'+' if val >= 0 else ''}{val:.2f}%)"
def send_morning_summary(today_pretty):
        q = get_all_market_quotes()
    sp, nq, dj, vx, ivx = q["SP:SPX"], q["NASDAQ:IXIC"], q["DJ:DJI"], q["CBOE:VIX"], q["NSE:INDIAVIX"]
    nvda, msft, aapl = q["NASDAQ:NVDA"], q["NASDAQ:MSFT"], q["NASDAQ:AAPL"]
    meta, tsla, amzn = q["NASDAQ:META"], q["NASDAQ:TSLA"], q["NASDAQ:AMZN"]
    nk, dx, eu, uj = q["INDEX:NKY"], q["XETR:DAX"], q["FX:EURUSD"], q["FX:USDJPY"]
    yld, dxy, inr = q["TVC:US10Y"], q["TVC:DXY"], q["FX_IDC:USDINR"]
    gld, slv, oil, cop, nft = q["COMEX:GC1!"], q["COMEX:SI1!"], q["NYMEX:CL1!"], q["COMEX:HG1!"], q["NSE:NIFTY"]

    y2 = get_fred_latest("DGS2")
    real10 = get_fred_latest("DFII10")
    hy_oas = get_fred_latest("BAMLH0A0HYM2")
    curve = (yld["price"] - y2) if (yld["price"] and y2 is not None) else None

    gift = get_gift_nifty(nft["price"], sp["pct"], nq["pct"])
    gift_pts = f"{'+' if gift['pts'] >= 0 else ''}{gift['pts']} pts"
    gift_note = "Gap-Up Indication" if gift["pts"] >= 40 else ("Gap-Down Indication" if gift["pts"] <= -40 else "Flat Opening Cue")
    sup_lvl = int((gift["price"] - 75) // 50 * 50)
    res_lvl = int(((gift["price"] + 75 + 49) // 50) * 50)

    is_risk_off = vx["price"] >= 20 or sp["pct"] <= -0.75
    if is_risk_off:
        risk_txt = "🔴 <b>RISK-OFF MODE</b>\n💡 <i>Defensive Tilt — Favor Pharma &amp; FMCG</i>"
    elif sp["pct"] >= 0.4:
        risk_txt = "🟢 <b>RISK-ON MODE</b>\n💡 <i>Momentum Tilt — Favor IT, Metals &amp; Banks</i>"
    else:
        risk_txt = "⚪ <b>BALANCED / SELECTIVE</b>\n💡 <i>Stock-Specific &amp; Sector Rotation</i>"

    fx_filter = "Real 10Y tight — Gold longs selective" if (real10 is not None and real10 >= 2.0) else "Real 10Y supportive — Gold zones cleaner"
    nifty_filter = "Carry/Credit stress — gap-up chase avoid" if (uj["pct"] <= -0.6 or (hy_oas is not None and hy_oas >= 4.0)) else "Carry/Credit calm — normal zone execution"
    bias_lbl = f"🟢 Gap-Up ({gift_pts})" if gift["pts"] >= 40 else (f"🔴 Gap-Down ({gift_pts})" if gift["pts"] <= -40 else f"⚪ Flat Open ({gift_pts})")

    sectors = []
    if nq["pct"] >= 0.5 or nvda["pct"] >= 1.0:
        sectors.append("🟢 <b>IT Rally</b> (NVDA/MSFT Cue) — TCS, Infosys, Persistent")
    elif nq["pct"] <= -0.5 or nvda["pct"] <= -1.0:
        sectors.append("🔴 <b>IT Caution</b> (NASDAQ Drag) — TCS, Infosys, HCLTech")
    if cop["pct"] >= 0.5:
        sectors.append("🟢 <b>Metals Momentum</b> (Copper Up) — Hindalco, Tata Steel, NALCO")
    elif cop["pct"] <= -0.5:
        sectors.append("🔴 <b>Metals Soft</b> (Copper Dip) — Hindalco, Tata Steel, Vedanta")
    if oil["pct"] <= -0.5:
        sectors.append("🟢 <b>Aviation &amp; Paints</b> (Crude Dip) — IndiGo, Asian Paints, BPCL")
    elif oil["pct"] >= 1.0:
        sectors.append("🟢 <b>Upstream Oil</b> (Crude Surge) — ONGC, Oil India")
    if not sectors:
        sectors.append("🟢 <b>Banks &amp; Domestic Cyclicals</b> — HDFC Bank, ICICI Bank, L&amp;T")

    real10_s = f"{real10:.2f}%" if real10 is not None else "-"
    curve_s = f"{curve:+.2f}%" if curve is not None else "-"
    hy_s = f"{hy_oas:.2f}%" if hy_oas is not None else "-"
    ivx_s = f"{f_num(ivx['price'])} {f_pct(ivx['pct'])}" if ivx["price"] > 0 else "N/A"
    vx_icon = "⚠️" if vx["pct"] > 3 else icon(-vx["pct"])

    msg = (
        f"🌎 <b>GLOBAL &amp; US MARKET CLOSING SUMMARY</b>\n"
        f"🕒 <i>{today_pretty} • 07:30 AM IST</i>\n\n"
        f"🧭 <b>GLOBAL RISK METER:</b>\n{risk_txt}\n\n"
        f"🇺🇸 <b>US INDICES &amp; VOLATILITY:</b>\n"
        f"{icon(sp['pct'])} <b>S&amp;P 500:</b> {f_num(sp['price'])} {f_pct(sp['pct'])}\n"
        f"{icon(nq['pct'])} <b>NASDAQ:</b> {f_num(nq['price'])} {f_pct(nq['pct'])}\n"
        f"{icon(dj['pct'])} <b>Dow Jones:</b> {f_num(dj['price'])} {f_pct(dj['pct'])}\n"
        f"{vx_icon} <b>US VIX:</b> {f_num(vx['price'])} {f_pct(vx['pct'])}\n\n"
        f"💻 <b>US MEGA-CAP TECH (HIGH WEIGHTAGE):</b>\n"
        f"{icon(nvda['pct'])} <b>NVIDIA (NVDA):</b> ${f_num(nvda['price'])} {f_pct(nvda['pct'])}\n"
        f"{icon(msft['pct'])} <b>Microsoft (MSFT):</b> ${f_num(msft['price'])} {f_pct(msft['pct'])}\n"
        f"{icon(aapl['pct'])} <b>Apple (AAPL):</b> ${f_num(aapl['price'])} {f_pct(aapl['pct'])}\n"
        f"{icon(meta['pct'])} <b>Meta (META):</b> ${f_num(meta['price'])} {f_pct(meta['pct'])}\n"
        f"{icon(tsla['pct'])} <b>Tesla (TSLA):</b> ${f_num(tsla['price'])} {f_pct(tsla['pct'])}\n"
        f"{icon(amzn['pct'])} <b>Amazon (AMZN):</b> ${f_num(amzn['price'])} {f_pct(amzn['pct'])}\n\n"
        f"🌐 <b>ASIA &amp; EUROPE CUES:</b>\n"
        f"{icon(gift['pts'])} <b>GIFT Nifty:</b> {f_num(gift['price'])} ({gift_pts} | {gift['pct']:+.2f}%) — <i>{gift_note}</i>\n"
        f"{icon(nk['pct'])} <b>Nikkei 225:</b> {f_num(nk['price'])} {f_pct(nk['pct'])}\n"
        f"{icon(dx['pct'])} <b>DAX Germany:</b> {f_num(dx['price'])} {f_pct(dx['pct'])}\n\n"
        f"💱 <b>YDG, FOREX &amp; COMMODITIES:</b>\n"
        f"{icon(yld['pct'])} <b>US 10Y Yield:</b> {f_num(yld['price'])}% {f_pct(yld['pct'])}\n"
        f"{icon(dxy['pct'])} <b>DXY Index:</b> {f_num(dxy['price'])} {f_pct(dxy['pct'])}\n"
        f"{icon(inr['pct'])} <b>USD / INR:</b> ₹{f_num(inr['price'])} {f_pct(inr['pct'])}\n"
        f"{icon(eu['pct'])} <b>EUR / USD:</b> {f_num(eu['price'], 4)} {f_pct(eu['pct'])}\n"
        f"{icon(uj['pct'])} <b>USD / JPY:</b> {f_num(uj['price'])} {f_pct(uj['pct'])}\n"
        f"🧪 <b>FX/Gold:</b> Real 10Y <b>{real10_s}</b> | 2s10s <b>{curve_s}</b> — <i>{fx_filter}</i>\n"
        f"🛡 <b>Nifty/Risk:</b> HY Spread <b>{hy_s}</b> — <i>{nifty_filter}</i>\n"
        f"{icon(gld['pct'])} <b>Gold Spot:</b> ${f_num(gld['price'])} {f_pct(gld['pct'])}\n"
        f"{icon(slv['pct'])} <b>Silver Spot:</b> ${f_num(slv['price'])} {f_pct(slv['pct'])}\n"
        f"{icon(oil['pct'])} <b>WTI Crude:</b> ${f_num(oil['price'])} {f_pct(oil['pct'])}\n"
        f"{icon(cop['pct'])} <b>Copper:</b> ${f_num(cop['price'])} {f_pct(cop['pct'])}\n\n"
        f"🇮🇳 <b>GIFT NIFTY &amp; INDIA OPENING VERDICT:</b>\n"
        f"📌 <b>Opening Bias:</b> {bias_lbl}\n"
        f"📊 <b>India VIX:</b> {ivx_s}\n"
        f"📐 <b>Intraday Levels:</b> Support <b>{sup_lvl:,}</b> • Resistance <b>{res_lvl:,}</b>\n\n"
        f"🎯 <b>FOCUS SECTORS &amp; NSE STOCKS:</b>\n" + "\n".join(sectors)
    )
    return bool(send_tg(msg))
def fetch_live_calendar(now_ist):
    from_iso = (now_ist - timedelta(days=1)).astimezone(timezone.utc).strftime("%Y-%m-%dT00:00:00.000Z")
    to_iso = (now_ist + timedelta(days=7)).astimezone(timezone.utc).strftime("%Y-%m-%dT23:59:59.000Z")
    tv_base = "https://economic-calendar.tradingview" + ".com/events"
    url = f"{tv_base}?from={urllib.parse.quote(from_iso)}&to={urllib.parse.quote(to_iso)}&countries=IN,US,CN,JP,GB,EU"
    c_map = {
        "IN": ("India", "🇮🇳"), "US": ("USA", "🇺🇸"), "CN": ("China", "🇨🇳"),
        "JP": ("Japan", "🇯🇵"), "GB": ("United Kingdom", "🇬🇧"), "UK": ("United Kingdom", "🇬🇧"),
        "EU": ("Eurozone", "🇪🇺")
    }
    try:
        origin_url = "https://www.tradingview" + ".com"
        res = fetch_json(url, {"Origin": origin_url, "Referer": origin_url + "/"})
        out = []
        for ev in res.get("result", []):
            code = str(ev.get("country", "")).upper()
            if code not in c_map:
                continue
            imp_num = int(ev.get("importance") or 0)
            imp = "High" if imp_num >= 1 else ("Medium" if imp_num == 0 else "Low")
            if imp not in ("High", "Medium"):
                continue
            dt = datetime.fromisoformat(ev["date"].replace("Z", "+00:00")).astimezone(IST)
            unit = str(ev.get("unit") or "")
            act = f"{ev['actual']}{unit}" if ev.get("actual") not in (None, "") else "Pending"
            fore = f"{ev['forecast']}{unit}" if ev.get("forecast") not in (None, "") else "-"
            prev = f"{ev['previous']}{unit}" if ev.get("previous") not in (None, "") else "-"
            cname, flag = c_map[code]
            out.append({
                "date": dt.strftime("%Y-%m-%d"), "time": dt.strftime("%I:%M %p"),
                "country": cname, "flag": flag, "impact": imp,
                "name": html.escape(str(ev.get("title", "")).strip()),
                "actual": act, "forecast": fore, "previous": prev
            })
        return out
    except Exception as e:
        print(f"Calendar fetch error: {e}")
        return []


def send_weekly_cftc_report(today_pretty, now_ist):
        q = get_all_market_quotes()
    sp, nq, nvda, msft, tsla, nft = q["SP:SPX"], q["NASDAQ:IXIC"], q["NASDAQ:NVDA"], q["NASDAQ:MSFT"], q["NASDAQ:TSLA"], q["NSE:NIFTY"]

    gift = get_gift_nifty(nft["price"], sp["pct"], nq["pct"])
    gift_pts = f"{'+' if gift['pts'] >= 0 else ''}{gift['pts']} pts"

    labels = {
        "GOLD -": "Gold", "SILVER -": "Silver", "COPPER- #1": "Copper",
        "WTI-PHYSICAL": "WTI Crude", "USD INDEX": "USD Index (DXY)",
        "E-MINI S&P 500": "E-Mini S&P 500", "BITCOIN -": "Bitcoin"
    }
    cftc_lines, bulls, bears = [], [], []
    try:
        cftc_url = "https://publicreporting.cftc" + ".gov/resource/6dca-aqww.json?$limit=250&$order=report_date_as_yyyy_mm_dd%20DESC"
        recs = fetch_json(cftc_url)
        seen = set()
        for r in recs:
            mname = str(r.get("market_and_exchange_names", ""))
            match = next((k for k in labels if mname.startswith(k)), None)
            if match and match not in seen:
                seen.add(match)
                nice = labels[match]
                net = int(float(r.get("noncomm_positions_long_all", 0))) - int(float(r.get("noncomm_positions_short_all", 0)))
                chg = int(float(r.get("change_in_noncomm_long_all", 0))) - int(float(r.get("change_in_noncomm_short_all", 0)))
                c_icon = "🟢" if chg > 1500 else ("🔴" if chg < -1500 else "⚪")
                if chg > 1500:
                    bulls.append(nice)
                elif chg < -1500:
                    bears.append(nice)
                cftc_lines.append(f"{c_icon} <b>{nice}:</b> {net:+,} ({chg:+,} Wk Chg)")
    except Exception as e:
        print(f"CFTC error: {e}")

    if not cftc_lines:
        cftc_lines.append("⚪ CFTC Weekly Report syncing...")

    if bulls and bears:
        bias = f"Hedge funds are adding Longs in <b>{', '.join(bulls)}</b> while trimming <b>{', '.join(bears)}</b>."
    elif bulls:
        bias = f"Hedge funds are aggressively adding Longs in <b>{', '.join(bulls)}</b>."
    elif bears:
        bias = f"Hedge funds are reducing exposure and building Shorts in <b>{', '.join(bears)}</b>."
    else:
        bias = "Hedge funds are maintaining balanced positioning across major futures."

    mon_str = (now_ist + timedelta(days=2)).strftime("%Y-%m-%d")
    fri_str = (now_ist + timedelta(days=6)).strftime("%Y-%m-%d")
    events = fetch_live_calendar(now_ist)
    cal_lines = [
        f"🔴 <code>{e['date'][5:]} {e['time']}</code> {e['flag']} {e['name']} (Est: <code>{e['forecast']}</code>)"
        for e in events if mon_str <= e["date"] <= fri_str and e["impact"] == "High"
    ][:10]
    if not cal_lines:
        cal_lines.append("⚪ No High-impact events listed yet")

    msg = (
        f"📊 <b>WEEKLY US MARKET &amp; CFTC SMART MONEY REPORT</b>\n"
        f"📅 <i>Saturday, {today_pretty} • 09:00 AM IST</i>\n\n"
        f"🇺🇸 <b>US MARKET WEEKLY CLOSE:</b>\n"
        f"{icon(sp['pct'])} <b>S&amp;P 500:</b> {f_num(sp['price'])} {f_pct(sp['pct'])}\n"
        f"{icon(nq['pct'])} <b>NASDAQ:</b> {f_num(nq['price'])} {f_pct(nq['pct'])}\n"
        f"{icon(nvda['pct'])} <b>NVIDIA (NVDA):</b> ${f_num(nvda['price'])} {f_pct(nvda['pct'])}\n"
        f"{icon(msft['pct'])} <b>Microsoft (MSFT):</b> ${f_num(msft['price'])} {f_pct(msft['pct'])}\n"
        f"{icon(tsla['pct'])} <b>Tesla (TSLA):</b> ${f_num(tsla['price'])} {f_pct(tsla['pct'])}\n"
        f"{icon(gift['pct'])} <b>GIFT Nifty:</b> {f_num(gift['price'])} ({gift_pts} | {gift['pct']:+.2f}%)\n\n"
        f"🏦 <b>CFTC INSTITUTIONAL POSITIONING (NET SPECULATIVE):</b>\n" + "\n".join(cftc_lines) + "\n\n"
        f"🎯 <b>NEXT WEEK INSTITUTIONAL BIAS:</b>\n📌 {bias}\n\n"
        f"🗓 <b>NEXT WEEK HIGH-IMPACT (MON–FRI, IST):</b>\n" + "\n".join(cal_lines)
    )
    return bool(send_tg(msg))


def main():
    now = datetime.now(IST)
    dow = now.isoweekday()  # 1=Mon ... 6=Sat, 7=Sun
    today_str = now.strftime("%Y-%m-%d")
    today_pretty = now.strftime("%d %b %Y")
    hhmm = int(now.strftime("%H%M"))
    is_manual = os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"

    if is_manual:
        send_morning_summary(today_pretty)
        return

    if dow == 7:
        print("Sunday: Skipping alerts.")
        return


    today_str = now.strftime("%Y-%m-%d")
    today_pretty = now.strftime("%d %b %Y")
    hhmm = int(now.strftime("%H%M"))
    state = load_state()
    sent = state["sent"]

    # 1. Mon-Sat 07:30 - 08:15 AM IST: Global & US Closing Summary
    morn_key = f"{today_str}_MORNING_SUMMARY"
    if 730 <= hhmm <= 815 and not sent.get(morn_key):
        if send_morning_summary(today_pretty):
            sent[morn_key] = True

    # 2. Saturday 09:00 - 09:45 AM IST: Weekly Report (and stop rest of Saturday)
    if dow == 6:
        sat_key = f"{today_str}_WEEKLY_REPORT"
        if 900 <= hhmm <= 945 and not sent.get(sat_key):
            if send_weekly_cftc_report(today_pretty, now):
                sent[sat_key] = True
        save_state(state)
        return

    # 3. Mon-Fri Calendar Alerts
    events = fetch_live_calendar(now)
    tomorrow_str = (now + timedelta(days=1)).strftime("%Y-%m-%d")

    # 07:00 - 07:30 PM IST Evening Briefing
    eve_key = f"{today_str}_EVENING_CAL"
    if 1900 <= hhmm <= 1930 and not sent.get(eve_key):
        by_cntry = {}
        for e in events:
            if e["date"] in (today_str, tomorrow_str):
                by_cntry.setdefault(e["country"], []).append(e)
        if by_cntry:
            blocks = []
            for cntry, items in by_cntry.items():
                flag = items[0]["flag"]
                lines = [
                    f"{'🔴' if x['impact'] == 'High' else '🟠'} <b>{'Today' if x['date'] == today_str else 'Tomorrow'} ({x['time']}):</b> {x['name']} "
                    f"(Est: <code>{x['forecast']}</code> | Prev: <code>{x['previous']}</code>)"
                    for x in items
                ]
                blocks.append(f"{flag} <b>{cntry.upper()}:</b>\n" + "\n".join(lines))
            e_msg = (
                f"🌍 <b>MACRO CALENDAR BRIEFING (EVENING UPDATE)</b>\n"
                f"📅 <code>{today_pretty} • 07:00 PM IST</code> (High &amp; Medium Impact)\n\n" +
                "\n______________\n\n".join(blocks)
            )
            msg_id = send_tg(e_msg)
            if msg_id:
                sent[eve_key] = True
                state["last_cal_msg"] = {"date": today_str, "msg_id": msg_id}

    # Live High-Impact Actual Releases
    reply_id = state["last_cal_msg"].get("msg_id") if state["last_cal_msg"].get("date") == today_str else None
    for e in events:
        if e["date"] == today_str and e["impact"] == "High" and e["actual"] not in ("Pending", "-", ""):
            act_key = f"{today_str}_ACT_{e['country']}_{e['name']}"
            if not sent.get(act_key):
                act_msg = (
                    f"🚨 <b>LIVE DATA RELEASE • {e['flag']} {e['country'].upper()}</b>\n"
                    f"📅 <code>{today_pretty} • {e['time']} IST</code>\n\n"
                    f"<b>{e['name']}</b>\n"
                    f"✅ <b>Actual:</b> <code>{e['actual']}</code>\n"
                    f"🎯 <b>Est:</b> <code>{e['forecast']}</code>\n"
                    f"⏮ <b>Prev:</b> <code>{e['previous']}</code>"
                )
                if send_tg(act_msg, reply_to=reply_id):
                    sent[act_key] = True

    save_state(state)


if __name__ == "__main__":
    main()
