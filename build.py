"""恐懼面板（fear-panel）每日更新程式。

模型是 bullbear-lab 封存期檢驗通過的 B（bb-arm-3 commit 23d1888）：
不用任何價格特徵，只用各市場自己的歷史再跌幅分佈，校準到 0.13／0.49。
封存期 2023–2026 壓力日：B 0.8911、無資訊基準 C 0.8946，cover_q10 0.103。

輸出：
  data/latest.json      網頁用的完整資料
  data/index.json       daily-desk 門面用的索引
  data/predictions.csv  每天的預測紀錄，2027 年起用來追蹤實際準確度
用法：
  python build.py                 抓資料並更新
  python build.py --csv 檔案       用本機的價格檔（測試用）
"""
import argparse
import json
import sys
import time
from datetime import datetime, timezone, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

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
NAME = {m: n for m, _, n in MARKETS}

# ---- 模型 B（與 bb-arm-3 23d1888 相同）----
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


def drawdown(px):
    return px / px.rolling(252, min_periods=60).max() - 1


def fetch():
    import yfinance as yf
    frames, failed = {}, []
    for m, tk, _ in MARKETS:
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
        s = df["Close"]
        if isinstance(s, pd.DataFrame):
            s = s.iloc[:, 0]
        s = s.dropna()
        idx = pd.DatetimeIndex(s.index)
        if idx.tz is not None:
            idx = idx.tz_localize(None)
        s.index = idx.normalize()
        frames[m] = s
        time.sleep(1)
    return pd.DataFrame(frames).sort_index(), failed


def tracking(px):
    """2027 年起：用實際走勢檢查過去的預測。只算壓力日、只算已經滿 20 個交易日的預測。"""
    f = DATA / "predictions.csv"
    if not f.exists():
        return {"start": TRACK_START, "n": 0}
    p = pd.read_csv(f, parse_dates=["date"])
    p = p[(p["date"] >= TRACK_START) & (p["stress"] == 1)]
    rows = []
    for m, g in p.groupby("market"):
        if m not in px:
            continue
        y = forward_mae(px[m].dropna())
        g = g.assign(y=g["date"].map(y)).dropna(subset=["y"])
        rows.append(g)
    if not rows:
        return {"start": TRACK_START, "n": 0}
    r = pd.concat(rows)
    return {"start": TRACK_START, "n": int(len(r)),
            "cover_q10": round(float((r["y"] <= r["q10"]).mean()), 3),
            "cover_q50": round(float((r["y"] <= r["q50"]).mean()), 3)}


def build(px, failed):
    now = datetime.now(TPE)
    panel = []
    for m in px.columns:
        s = px[m].dropna()
        panel.append(pd.DataFrame({"market": m, "y": forward_mae(s)}).dropna())
    hist = pd.concat(panel)
    model = model_fit(hist["y"], hist["market"])

    rows, pred_rows = [], []
    for m, tk, name in MARKETS:
        if m not in px or px[m].dropna().empty:
            rows.append({"m": m, "name": name, "missing": True})
            continue
        s = px[m].dropna()
        dd = drawdown(s)
        last = s.index[-1]
        q10, q50 = model_predict(model, m)
        stress = bool(dd.iloc[-1] <= STRESS_DD)
        streak = 0
        for v in dd.iloc[::-1]:
            if v <= STRESS_DD:
                streak += 1
            else:
                break
        rows.append({
            "m": m, "name": name, "ticker": tk, "date": str(last.date()),
            "close": round(float(s.iloc[-1]), 2),
            "chg1": round(float(s.iloc[-1] / s.iloc[-2] - 1) * 100, 2) if len(s) > 1 else None,
            "dd": round(float(dd.iloc[-1]) * 100, 2),
            "stress": stress, "streak": streak,
            "q10": round(q10, 2), "q50": round(q50, 2),
            "spark": [round(float(v) * 100, 2) for v in dd.iloc[-120:].to_numpy()],
        })
        pred_rows.append({"date": str(last.date()), "market": m, "dd": round(float(dd.iloc[-1]), 4),
                          "stress": int(stress), "q10": round(q10, 4), "q50": round(q50, 4)})

    f = DATA / "predictions.csv"
    new = pd.DataFrame(pred_rows)
    if f.exists():
        old = pd.read_csv(f, dtype={"date": str})
        new = pd.concat([old, new]).drop_duplicates(["date", "market"], keep="last")
    new.sort_values(["date", "market"]).to_csv(f, index=False)

    hot = [r for r in rows if r.get("stress")]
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
                 "failed": failed, "model": "B（bb-arm-3 23d1888）", "horizon": HORIZON},
        "headline": headline, "nStress": len(hot), "markets": rows,
        "validation": {"period": "2023–2026", "nStress": 2074, "B": 0.8911, "C": 0.8946,
                       "A": 0.9199, "cover_q10": 0.103, "cover_q50": 0.445},
        "tracking": tracking(px),
    }
    (DATA / "latest.json").write_text(json.dumps(latest, ensure_ascii=False, indent=1))

    idx_f = DATA / "index.json"
    days = []
    if idx_f.exists():
        days = json.loads(idx_f.read_text()).get("days", [])
    entry = {"date": data_date, "headline": headline, "nStress": len(hot),
             "stress": [r["name"] for r in hot],
             "tw": {"dd": tw.get("dd"), "stress": tw.get("stress"), "q10": tw.get("q10"), "q50": tw.get("q50")},
             "us": {"dd": us.get("dd"), "stress": us.get("stress"), "q10": us.get("q10"), "q50": us.get("q50")}}
    days = [d for d in days if d.get("date") != data_date]
    days.insert(0, entry)
    idx_f.write_text(json.dumps({"checked": now.strftime("%Y-%m-%d"), "updated": now.strftime("%Y-%m-%d %H:%M"),
                                 "days": days[:60]}, ensure_ascii=False, indent=1))
    return latest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv")
    a = ap.parse_args()
    DATA.mkdir(exist_ok=True)
    if a.csv:
        px, failed = pd.read_csv(a.csv, index_col=0, parse_dates=True), []
    else:
        px, failed = fetch()
    if px.empty or "TW" not in px or "US" not in px:
        sys.exit("台股或美股抓不到，停止，不覆寫舊資料")
    lt = build(px, failed)
    print(lt["headline"], "｜資料日", lt["meta"]["dataDate"], "｜失敗", failed or "無")
    for r in lt["markets"]:
        if not r.get("missing"):
            print(f'{r["name"]:4s} 跌幅 {r["dd"]:7.2f}%  {"壓力" if r["stress"] else "    "}  q10 {r["q10"]:6.2f}  q50 {r["q50"]:6.2f}')


if __name__ == "__main__":
    main()
