"""恐懼面板（fear-panel）每日更新程式。

2026-12-22 改版，依 bullbear-round2 的開封結果（commit 34364bd）：
  models/down.py  下跌面：20 個交易日內最深再跌。bb2-d1 commit 8ff3238，一字未改。
  models/up.py    上漲面：60 個交易日後的報酬。bb2-u1 commit 6d48028，一字未改。
  模型 B          舊版下跌面模型，留在背景記錄，2027 年起和新版比較。
兩個新模型用 20 個指數訓練（和檢驗時相同），頁面顯示 16 個市場，加上費城半導體、那斯達克 100。

2026-12-22 加入：還沒收盤的市場不採用盤中價、等風險部位、一週變化、警示。
2026-12-25 加入：檢查交易日有沒有缺漏（gaps.py）、每日收盤紀錄 data/closes.csv。
相關程式：replay.py（對答案）、report.py（每月 PDF）、clock/（Mac mini 準時觸發）。

輸出：
  data/latest.json      網頁用的完整資料
  data/index.json       daily-desk 門面用的索引
  data/predictions.csv  每天的預測紀錄，2027 年起用來追蹤實際準確度
用法：
  python build.py                 抓資料並更新
  python build.py --csv 檔案       用本機的價格檔（測試用）
"""
import argparse
import importlib.util
import json
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

import gaps

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
HORIZON = 20
STRESS_DD = -0.10
TRACK_START = "2027-01-01"
TPE = timezone(timedelta(hours=8))

MARKETS = [
    ("TW", "^TWII", "台股"), ("US", "^GSPC", "美股"), ("JP", "^N225", "日股"),
    ("KR", "^KS11", "韓股"), ("HK", "^HSI", "港股"), ("SG", "^STI", "新加坡"),
    ("IN", "^BSESN", "印度"), ("AU", "^AXJO", "澳洲"), ("DE", "^GDAXI", "德股"),
    ("FR", "^FCHI", "法股"), ("UK", "^FTSE", "英股"), ("CH", "^SSMI", "瑞士"),
    ("EU", "^STOXX50E", "歐元區"), ("CA", "^GSPTSE", "加拿大"), ("BR", "^BVSP", "巴西"),
    ("MX", "^MXX", "墨西哥"),
]
# 只用來訓練和計算全球波動度，不顯示在頁面上
EXTRA = [("TR", "XU100.IS", "土耳其"), ("MY", "^KLSE", "馬來西亞"),
         ("SOX", "^SOX", "費城半導體"), ("NDX", "^NDX", "那斯達克 100")]
SECTORS = [("SOX", "^SOX", "費城半導體"), ("NDX", "^NDX", "那斯達克 100")]
SHOWN = MARKETS + SECTORS   # 頁面上顯示的 18 個指數
NAME = {m: n for m, _, n in MARKETS + EXTRA}
UP_HORIZON = 60
# 各市場收盤時間（交易所當地時間）。收盤後再等 30 分鐘，才把當天價格當成收盤價。
CLOSE = {"TW": ("Asia/Taipei", "13:30"), "JP": ("Asia/Tokyo", "15:30"), "KR": ("Asia/Seoul", "15:30"),
         "HK": ("Asia/Hong_Kong", "16:10"), "SG": ("Asia/Singapore", "17:16"), "IN": ("Asia/Kolkata", "15:30"),
         "AU": ("Australia/Sydney", "16:12"), "DE": ("Europe/Berlin", "17:45"), "FR": ("Europe/Paris", "17:45"),
         "UK": ("Europe/London", "16:35"), "CH": ("Europe/Zurich", "17:45"), "EU": ("Europe/Berlin", "17:50"),
         "CA": ("America/Toronto", "16:20"), "BR": ("America/Sao_Paulo", "18:00"), "MX": ("America/Mexico_City", "15:00"),
         "TR": ("Europe/Istanbul", "18:10"), "MY": ("Asia/Kuala_Lumpur", "17:00"),
         **{m: ("America/New_York", "16:00") for m in ("US", "SOX", "NDX")}}
CLOSE_WAIT = timedelta(minutes=30)
WEEK = 5      # 「一週」是 5 個交易日
JUMP = 0.25   # 近一年單日漲跌超過 25%，視為資料可能有誤（例如分割沒還原）

# ---- 模型 B（與 bb-arm-3 23d1888 相同，僅供背景比較）----
L10, L50 = 0.13, 0.49
A_EXP, B_EXP = 0.4, 0.85


def model_fit(y, mk):
    med = y.groupby(mk).quantile(L50)
    ratio = med / y.quantile(L50)
    return {"r10": (ratio ** A_EXP).to_dict(), "r50": (ratio ** B_EXP).to_dict(),
            "q10": float(y.quantile(L10)), "q50": float(y.quantile(L50))}


def model_predict(model, m):
    return (model["q10"] * model["r10"].get(m, 1.0),
            model["q50"] * model["r50"].get(m, 1.0))


# ---- 共用 ----
def forward_mae(px):
    fut_min = px.shift(-1)[::-1].rolling(HORIZON, min_periods=HORIZON).min()[::-1]
    return ((fut_min / px - 1).clip(upper=0)) * 100


def forward_ret(px):
    return (px.shift(-UP_HORIZON) / px - 1) * 100


def load_model(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "models" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_model(name, px, target):
    """用全部歷史訓練，回傳每個市場 (最新一天, 一週前) 的預測。做法和封存檢驗相同。"""
    mod, cats, frames = load_model(name), list(px.columns), []
    for m in cats:
        s = px[m].dropna()
        f = mod.features(s).astype(float)
        f["market"] = pd.Categorical([m] * len(f), categories=cats)
        f["y"] = target(s)
        f["ago"] = np.arange(len(s))[::-1]   # 距離最新一天幾個交易日
        frames.append(f)
    panel = pd.concat(frames, ignore_index=True)
    cols = [c for c in panel.columns if c not in ("y", "ago")]
    tr = panel[panel["y"].notna()]
    fitted, res = mod.fit(tr[cols], tr["y"]), []
    for ago in (0, WEEK):
        te = panel[panel["ago"] == ago]
        out = mod.predict(fitted, te[cols])
        if len(out) != len(cats) or not np.isfinite(out.to_numpy(dtype=float)).all():
            sys.exit(f"模型 {name} 的預測有缺漏，停止，不覆寫舊資料")
        out.index = te["market"].astype(str)
        res.append(out)
    return res


def drawdown(px):
    return px / px.rolling(252, min_periods=60).max() - 1


def closed(m, day, now):
    """這個市場在 day 這一天收盤了嗎。"""
    tz, hm = CLOSE[m]
    end = datetime.strptime(f"{pd.Timestamp(day):%Y-%m-%d} {hm}", "%Y-%m-%d %H:%M").replace(tzinfo=ZoneInfo(tz))
    return now >= end + CLOSE_WAIT


def drop_open(px, now):
    """拿掉還沒收盤的那一天。回傳 (價格, 還在交易的市場)。"""
    px, live = px.copy(), []
    for m in px.columns:
        last = px[m].last_valid_index()
        if last is not None and not closed(m, last, now):
            px.loc[last, m] = np.nan
            live.append(m)
    return px.dropna(how="all"), live


def last_quote(yf, tk):
    """Yahoo 的最新報價：(交易所當地日期, 價格)。拿不到就回傳 None。"""
    try:
        md = yf.Ticker(tk).get_history_metadata()
        t, price = md["regularMarketTime"], float(md["regularMarketPrice"])
        if not isinstance(t, pd.Timestamp):
            t = pd.to_datetime(t, unit="s", utc=True).tz_convert(md["exchangeTimezoneName"])
        return t.tz_localize(None).normalize(), price
    except Exception as e:
        print(f"{tk} 最新報價讀取失敗：{e}")
        return None


def fill_last(s, quote):
    """台北清晨時，Yahoo 亞洲日線的最後一筆常是空值，用最新報價補。中間缺的日子由 gaps.py 處理。"""
    if quote and quote[0] > s.index[-1] and abs(quote[1] / s.iloc[-1] - 1) < JUMP:
        return pd.concat([s, pd.Series([quote[1]], index=[quote[0]])])
    return s


def to_series(df):
    """yfinance 的表格轉成 日期→收盤價。"""
    s = df["Close"]
    if isinstance(s, pd.DataFrame):
        s = s.iloc[:, 0]
    s = s.dropna()
    idx = pd.DatetimeIndex(s.index)
    if idx.tz is not None:
        idx = idx.tz_localize(None)
    s.index = idx.normalize()
    return s[~s.index.duplicated(keep="last")]


def short_closes(m):
    """Yahoo 短期日線。和長期日線是不同的查詢，長期漏掉時常常還在。"""
    import yfinance as yf
    tk = {k: t for k, t, _ in MARKETS + EXTRA}[m]
    return to_series(yf.download(tk, period="1mo", progress=False, auto_adjust=False, threads=False)).to_dict()


def fetch():
    import yfinance as yf
    frames, failed, src = {}, [], {}
    for m, tk, _ in MARKETS + EXTRA:
        df = None
        for attempt in range(2):
            try:
                df = yf.download(tk, start="1960-01-01", progress=False,
                                 auto_adjust=False, threads=False)
                if df is not None and not df.empty:
                    break
            except Exception as e:
                print(f"{tk} 第 {attempt + 1} 次失敗：{e}")
            time.sleep(20)
        if df is None or df.empty:
            failed.append(m)
            continue
        s = to_series(df)
        n = len(s)
        s = fill_last(s, last_quote(yf, tk))
        if len(s) > n:
            src[(m, s.index[-1])] = "quote"
        frames[m] = s
        time.sleep(1)
    print("用最新報價補上最後一天：", "、".join(NAME[m] for m, _ in src) or "無")
    if len(failed) * 2 >= len(MARKETS + EXTRA):
        sys.exit(f"{len(failed)} 個市場抓不到，停止更新，保留舊資料")
    return pd.DataFrame(frames).sort_index(), failed, src


PRED_COLS = ["date", "market", "dd", "stress", "q10", "q50", "b10", "b50", "u10", "u50", "u90", "gap"]


def load_predictions():
    f = DATA / "predictions.csv"
    if not f.exists():
        return pd.DataFrame(columns=PRED_COLS)
    p = pd.read_csv(f, dtype={"date": str})
    if "b10" not in p.columns:   # 改版前的紀錄全部是模型 B
        p = p.rename(columns={"q10": "b10", "q50": "b50"})
    p = p.reindex(columns=PRED_COLS)
    p["gap"] = p["gap"].fillna(0).astype(int)
    return p


def pin(y, q, tau):
    d = y - q
    return np.maximum(tau * d, (tau - 1) * d)


def tracking(px):
    """2027 年起：用實際走勢檢查過去的預測。只算壓力日、只算已經到期的預測。"""
    p = load_predictions()
    p["date"] = pd.to_datetime(p["date"])
    p = p[(p["date"] >= TRACK_START) & (p["stress"] == 1) & (p["gap"] == 0)]   # 缺資料那天的預測不列入成績
    down, up = [], []
    for m, g in p.groupby("market"):
        if m not in px:
            continue
        s = px[m].dropna()
        down.append(g.assign(y=g["date"].map(forward_mae(s))).dropna(subset=["y", "q10", "b10"]))
        up.append(g.assign(y=g["date"].map(forward_ret(s))).dropna(subset=["y", "u10"]))
    d = pd.concat(down) if down else pd.DataFrame()
    u = pd.concat(up) if up else pd.DataFrame()
    out = {"start": TRACK_START, "n": int(len(d)), "nUp": int(len(u))}
    if len(d):
        out.update(cover_q10=round(float((d["y"] <= d["q10"]).mean()), 3),
                   cover_q50=round(float((d["y"] <= d["q50"]).mean()), 3),
                   loss_new=round(float((pin(d["y"], d["q10"], .1) + pin(d["y"], d["q50"], .5)).mean() / 2), 4),
                   loss_b=round(float((pin(d["y"], d["b10"], .1) + pin(d["y"], d["b50"], .5)).mean() / 2), 4))
    if len(u):
        out.update(up_in=round(float(((u["y"] >= u["u10"]) & (u["y"] <= u["u90"])).mean()), 3),
                   up_above=round(float((u["y"] > u["u50"]).mean()), 3))
    return out


def alert_until(now):
    """這次才出現的消息要顯示到哪一天：下一次早上更新（週二到週六 06:45）那天為止。

    中午前出現的，顯示到當天。中午後出現的（收盤後手動更新、月報延遲），隔天早上還要看得到。
    """
    d = now.date() if now.hour < 12 else now.date() + timedelta(days=1)
    while d.weekday() not in (1, 2, 3, 4, 5):   # 週日、週一早上不更新
        d += timedelta(days=1)
    return d.strftime("%Y-%m-%d")


def keep_first(old, new):
    """合併預測紀錄。開始計算成績（TRACK_START）以後，同一市場同一天只留第一次寫下的預測。

    重跑和休市期間的更新都不能改寫，只有「缺資料」的註記可以補上。之前的日子照舊用最新結果。
    """
    key = ["date", "market"]
    allp = pd.concat([old, new])
    allp["flag"] = allp.groupby(key)["gap"].transform("max")
    late = allp["date"] >= TRACK_START
    before = allp[~late].drop_duplicates(key, keep="last")
    after = allp[late].drop_duplicates(key, keep="first")
    return pd.concat([before, after.assign(gap=after["flag"])]).drop(columns="flag")


def mark_new(rows, old, now):
    """記下每個市場這一天的收盤價，警示要顯示到哪一天（until）。過了那天就不再發，休市才不會重複。

    同一天重跑（例如每月 1 日的月報）時沿用原本的日期，警示不會被洗掉。
    上次因為缺資料沒算漲跌、這次補齊了，也當成第一次出現。
    """
    f, until = DATA / "latest.json", alert_until(now)
    prev = json.loads(f.read_text()) if f.exists() else {}
    last = {r["m"]: r for r in prev.get("markets", []) if r.get("date")}
    had = set(zip(old["market"], old["date"].astype(str)))   # 預測紀錄裡有，代表以前就出現過
    for r in rows:
        if r.get("missing"):
            continue
        p = last.get(r["m"])
        if (r["m"], r["date"]) not in had:
            r["until"] = until
        elif p and p["date"] == r["date"]:
            late = p.get("chg1") is None and r["chg1"] is not None
            r["until"] = until if late else p.get("until", p.get("seen", prev["meta"]["built"][:10]))
        else:
            r["until"] = ""


def make_alerts(rows, px, preds, today):
    """把今天的變化寫成警示。只看這次才出現的收盤價，休市的市場不重複；同類合併成一句。"""
    hit, who = {}, {}
    def add(key, r, text=None):
        hit.setdefault(key, []).append(text or r["name"])
        who.setdefault(key, []).append(r["name"])
    for r in rows:
        if r.get("missing"):
            continue
        if r["gap"]:
            add("gap", r, f'{r["name"]}缺 {"、".join(r["gap"])}')
        if r["chg1"] is None:   # 前一個交易日的收盤價不明，不能判斷今天發生了什麼
            continue
        if r["until"] < today:   # 休市，收盤價以前就看過了
            continue
        s = px[r["m"]].dropna()
        d = drawdown(s) * 100
        now, prev = float(d.iloc[-1]), float(d.iloc[-2])
        if prev > -10 >= now:
            add("in", r)
        elif now > -10 >= prev:
            add("out", r)
        for lv in (-40, -30, -20):
            if prev > lv >= now:
                add("deep", r, f'{r["name"]}跌破 {-lv}%')
                break
        if -10 < now <= -8 and prev > -10:
            add("near", r, f'{r["name"]}（{now:.1f}%）')
        if r["chg1"] is not None and r["chg1"] <= -3:
            add("drop", r, f'{r["name"]} {r["chg1"]:.1f}%')
        if r["wide5"] is not None and r["wide5"] >= 20:
            add("wide", r, f'{r["name"]} +{r["wide5"]:.0f}%')
        # 過去 20 個交易日的預測，有沒有今天第一次跌破一成數字的
        g = preds[(preds["market"] == r["m"]) & preds["q10"].notna()].set_index("date")["q10"]
        for t in s.index[-HORIZON - 1:-1]:
            k = str(t.date())
            if k in g.index:
                line = float(s[t]) * (1 + float(g[k]) / 100)
                since = s[s.index > t]
                if since.iloc[-1] < line and not (since.iloc[:-1] < line).any():
                    add("breach", r, f'{r["name"]}（{t:%m-%d} 的預測）')
                    break
    text = {"breach": ("hot", "跌破一成數字，比模型預期的更深："), "in": ("hot", "進入壓力區："), "deep": ("hot", "距一年高點再下一階："),
            "drop": ("hot", "單日跌幅超過 3%："), "wide": ("warn", "60 日後範圍一週內明顯變寬："),
            "near": ("warn", "接近壓力區門檻 −10%："), "gap": ("warn", "收盤價有缺漏，相關數字先不顯示："), "out": ("good", "離開壓力區：")}
    # 負號統一用「−」；breach 和 gap 的內容有日期，連字號不能換
    show = lambda k, t: t if k in ("breach", "gap") else t.replace("-", "−")
    return [{"level": text[k][0], "kind": k, "items": {m: show(k, t) for m, t in zip(who[k], hit[k])},
             "text": text[k][1] + show(k, "、".join(hit[k]))} for k in text if k in hit]


def merge_log(old, alerts):
    """把這一天出現過的警示累積起來：{警示種類: {市場: 內容}}。同一市場重算時用新的內容。"""
    log = {k: dict(v) for k, v in (old or {}).items()}
    for a in alerts:
        if a["kind"] != "gap":   # 缺資料是暫時的狀態，補齊後就不成立，不留紀錄
            log.setdefault(a["text"].split("：")[0], {}).update(a["items"])
    return log


def build(px, failed, now=None, src=None, missing=None):
    now, src, missing = now or datetime.now(TPE), src or {}, missing or {}
    px, live = drop_open(px, now)
    panel = []
    for m in [m for m, _, _ in MARKETS if m in px]:   # 模型 B 維持原本 16 個市場
        s = px[m].dropna()
        panel.append(pd.DataFrame({"market": m, "y": forward_mae(s)}).dropna())
    hist = pd.concat(panel)
    model = model_fit(hist["y"], hist["market"])

    (ROOT / "models" / "data").mkdir(parents=True, exist_ok=True)
    pxs = px.sort_index()
    pxs.index.name = "date"
    pxs.to_csv(ROOT / "models" / "data" / "prices.csv")   # 兩個模型從這裡讀全球波動度
    down, down5 = run_model("down", pxs, forward_mae)
    up, up5 = run_model("up", pxs, forward_ret)
    width = up["q90"] - up["q10"]       # 60 日後八成範圍的寬度，代表風險大小
    width5 = up5["q90"] - up5["q10"]
    suspect = [m for m in px.columns
               if (px[m].dropna().pct_change().iloc[-252:].abs() > JUMP).any()]

    rows, pred_rows = [], []
    sector = {m for m, _, _ in SECTORS}
    for m, tk, name in SHOWN:
        if m not in px or px[m].dropna().empty:
            rows.append({"m": m, "name": name, "sector": m in sector, "missing": True})
            continue
        s = px[m].dropna()
        dd = drawdown(s)
        last = s.index[-1]
        b10, b50 = model_predict(model, m) if m not in sector else (np.nan, np.nan)
        q10, q50 = float(down.loc[m, "q10"]), float(down.loc[m, "q50"])
        u10, u50, u90 = (float(up.loc[m, c]) for c in ("q10", "q50", "q90"))
        stress = bool(dd.iloc[-1] <= STRESS_DD)
        lost = [d for d in missing.get(m, []) if d < last]        # 補不到的交易日
        since = lambda n: any(d > s.index[-1 - n] for d in lost)  # 最近 n 筆之間有沒有缺
        near = [d for d in lost if d > s.index[-1 - gaps.NEAR]]
        streak = 0
        for v in dd.iloc[::-1]:
            if v <= STRESS_DD:
                streak += 1
            else:
                break
        rows.append({
            "m": m, "name": name, "sector": m in sector, "ticker": tk, "date": str(last.date()),
            "close": round(float(s.iloc[-1]), 2),
            "gate": round(float(s.iloc[-252:].max()) * (1 + STRESS_DD), 2),   # 壓力區門檻換算成點位
            "gap": [f"{d:%m-%d}" for d in near + [d for d in missing.get(m, []) if d > last]],
            "dd5": None if since(WEEK) else round(float(dd.iloc[-1] - dd.iloc[-1 - WEEK]) * 100, 2),
            "risk": round(float(width["US"] / width[m]) * 100),               # 等風險部位，美股 = 100
            "wide5": None if since(WEEK) else round(float(width[m] / width5[m] - 1) * 100, 1),
            "chg1": None if since(1) else round(float(s.iloc[-1] / s.iloc[-2] - 1) * 100, 2),
            "dd": round(float(dd.iloc[-1]) * 100, 2),
            "stress": stress, "streak": streak,
            "q10": round(q10, 2), "q50": round(q50, 2),
            "b10": None if m in sector else round(b10, 2), "b50": None if m in sector else round(b50, 2),
            "u10": round(u10, 2), "u50": round(u50, 2), "u90": round(u90, 2),
            "spark": [round(float(v) * 100, 2) for v in dd.iloc[-120:].to_numpy()],
        })
        pred_rows.append({"date": str(last.date()), "market": m, "dd": round(float(dd.iloc[-1]), 4),
                          "stress": int(stress), "q10": round(q10, 4), "q50": round(q50, 4),
                          "b10": round(b10, 4), "b50": round(b50, 4),
                          "u10": round(u10, 4), "u50": round(u50, 4), "u90": round(u90, 4), "gap": int(bool(near))})

    f = DATA / "predictions.csv"
    new, old = pd.DataFrame(pred_rows, columns=PRED_COLS), load_predictions()
    mark_new(rows, old, now)
    if len(old):   # 還沒收盤的日子不該有紀錄；有的話是舊版用盤中價寫的，刪掉
        old = old[[m not in CLOSE or closed(m, d, now) for m, d in zip(old["market"], old["date"])]]
        new = keep_first(old, new)
    new = new.sort_values(["date", "market"])
    new.to_csv(f, index=False)
    alerts = make_alerts(rows, px, new, now.strftime("%Y-%m-%d"))

    hot = [r for r in rows if r.get("stress") and not r["sector"]]
    hot.sort(key=lambda r: r["dd"])
    if hot:
        names = "、".join(r["name"] for r in hot[:4]) + ("等" if len(hot) > 4 else "")
        headline = f"{len(hot)} 個市場在壓力區：{names}"
    else:
        headline = "沒有市場在壓力區"
    tw = next(r for r in rows if r["m"] == "TW")
    us = next(r for r in rows if r["m"] == "US")
    data_date = max(r["date"] for r in rows if r.get("date"))
    latest = {
        "meta": {"built": now.strftime("%Y-%m-%d %H:%M"), "dataDate": data_date,
                 "failed": [NAME[m] for m in failed], "suspect": [NAME[m] for m in suspect],
                 "live": [NAME[m] for m in live],
                 "gaps": {NAME[m]: [f"{d:%Y-%m-%d}" for d in v] for m, v in missing.items()},
                 "model": "down 8ff3238、up 6d48028", "horizon": HORIZON, "upHorizon": UP_HORIZON},
        "headline": headline, "nStress": len(hot), "nMarkets": len(MARKETS), "alerts": alerts, "markets": rows,
        "validation": {"period": "2010–2026", "markets": "印尼、以色列、台股電子",
                       "down": {"n": 3217, "new": 0.9910, "B": 1.0055, "C": 0.9989, "cover_q10": 0.132, "cover_q50": 0.504},
                       "up": {"n": 3135, "new": 2.2559, "P": 2.3606, "C": 2.3833, "cover_q10": 0.104, "cover_q50": 0.543, "cover_q90": 0.898}},
        "tracking": tracking(px),
    }
    (DATA / "latest.json").write_text(json.dumps(latest, ensure_ascii=False, indent=1))

    idx_f = DATA / "index.json"
    days = []
    if idx_f.exists():
        days = json.loads(idx_f.read_text()).get("days", [])
    entry = {"date": data_date, "headline": headline, "nStress": len(hot),
             "stress": [r["name"] for r in hot], "alerts": [a["text"] for a in alerts],
             **{k: {c: r.get(c) for c in ("dd", "stress", "q10", "q50", "u10", "u50", "u90", "risk")}
                for k, r in (("tw", tw), ("us", us))}}
    same = next((d for d in days if d.get("date") == data_date), {})
    entry["log"] = merge_log(same.get("log"), alerts)   # 休市那天資料日不變，舊警示仍留在這裡
    days = [d for d in days if d.get("date", "") < data_date]
    days.insert(0, entry)
    idx_f.write_text(json.dumps({"checked": now.strftime("%Y-%m-%d"), "updated": now.strftime("%Y-%m-%d %H:%M"),
                                 "days": days[:60]}, ensure_ascii=False, indent=1))
    gaps.save_log(DATA / "closes.csv", px, src)
    return latest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv")
    a = ap.parse_args()
    DATA.mkdir(exist_ok=True)
    if a.csv:
        px, failed, src, missing = pd.read_csv(a.csv, index_col=0, parse_dates=True), [], {}, {}
    else:
        now = datetime.now(TPE)
        px, failed, src = fetch()
        px, filled, missing = gaps.complete(px, src, gaps.load_log(DATA / "closes.csv"), now, closed, JUMP, short_closes)
        say = lambda t: "；".join(f'{NAME[m]} {"、".join(f"{d:%m-%d}" for d in v)}' for m, v in t.items()) or "無"
        print("補上的缺日：", "；".join(f"{NAME[m]} {d:%m-%d}（{src[(m, d)]}）" for m, v in filled.items() for d in v) or "無")
        print("補不到的缺日：", say(missing))
    if px.empty or "TW" not in px or "US" not in px:
        sys.exit("台股或美股抓不到，停止，不覆寫舊資料")
    lt = build(px, failed, src=src, missing=missing)
    print(lt["headline"], "｜資料日", lt["meta"]["dataDate"], "｜失敗", "、".join(lt["meta"]["failed"]) or "無",
          "｜可疑跳動", "、".join(lt["meta"]["suspect"]) or "無")
    print("還在交易，先用前一天收盤價：", "、".join(lt["meta"]["live"]) or "無")
    print("警示：", "；".join(a["text"] for a in lt["alerts"]) or "無")
    for r in lt["markets"]:
        if not r.get("missing"):
            print(f'{r["name"]:4s} 跌幅 {r["dd"]:7.2f}%  {"壓力" if r["stress"] else "    "}  q10 {r["q10"]:6.2f} q50 {r["q50"]:6.2f}  60日 {r["u10"]:6.1f} / {r["u50"]:5.1f} / {r["u90"]:5.1f}  等風險部位 {r["risk"]:4d}')


if __name__ == "__main__":
    main()
