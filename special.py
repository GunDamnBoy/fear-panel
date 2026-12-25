"""加刊：恐懼進入極端時，另外出一份 PDF。每天更新後由 update.yml 執行。

出刊條件（符合任一項）：
  us_in      美股收盤跌進壓力區（從 −10% 以上跌到 −10% 以下）
  us_breach  美股在壓力區裡，又跌破過去 20 個交易日內某一天畫的一成數字
  tw_breach  台股在壓力區裡，又跌破過去 20 個交易日內某一天畫的一成數字
同一波下跌，同一個條件只出一次。那個市場回升到距高點 5% 以內，才算下一波。
跌破一成數字的兩個條件，超過 60 個交易日也算下一波；但離上一份加刊不到 10 個交易日就不出。
2010 年起回放，平均一年約 2 次。「必須已在壓力區」這個限制是 2026-12-22 加的：不加的話一年 4 次以上，很多只是小回檔。

用法：
  python special.py --check   只檢查，印出「要出刊」或「不用出刊」
  python special.py           需要時產生 PDF，並寫進 data/reports.json
"""
import json
import sys
from datetime import datetime

import numpy as np
import pandas as pd

import build as B

HEAL, LIMIT, GAP, LOOKBACK = -0.05, 60, 10, 3   # LOOKBACK：往回看 3 個交易日，漏跑一天也補得到
KEYS = {"us_in": ("US", "美股進入壓力區"), "us_breach": ("US", "美股跌得比模型預期更深"), "tw_breach": ("TW", "台股跌得比模型預期更深")}


def entries(s):
    dd = B.drawdown(s)
    return {t: None for t in s.index[(dd <= B.STRESS_DD) & (dd.shift(1) > B.STRESS_DD)]}


def breaches(s, q):
    """在壓力區裡，第一次跌破過去 20 日內某一天的一成數字。回傳 {日期: 畫線的那一天}。"""
    dd, v, ix, out = B.drawdown(s).to_numpy(), s.to_numpy(), s.index, {}
    line = v * (1 + q.reindex(ix).to_numpy(dtype=float) / 100)
    for i in range(1, len(v)):
        if dd[i] > B.STRESS_DD:
            continue
        for j in range(max(0, i - B.HORIZON), i):
            if np.isfinite(line[j]) and v[i] < line[j] and not (v[j + 1:i] < line[j]).any():
                out[ix[i]] = ix[j]
                break
    return out


def new_wave(key, s, last, t):
    """上次出刊之後，算不算新的一波。"""
    if last is None:
        return True
    seg = B.drawdown(s)[(s.index > last) & (s.index <= t)]
    return bool((seg > HEAL).any() or (key != "us_in" and len(seg) > LIMIT))


def all_events(px, q):
    us, tw = px["US"].dropna(), px["TW"].dropna()
    return {"us_in": entries(us), "us_breach": breaches(us, q["US"]), "tw_breach": breaches(tw, q["TW"])}


def waves(key, s, ev):
    """歷史上每一波只留第一次。"""
    keep = []
    for t in sorted(ev):
        if new_wave(key, s, keep[-1] if keep else None, t):
            keep.append(t)
    return keep


def load():
    px = pd.read_csv(B.ROOT / "models" / "data" / "prices.csv", index_col=0, parse_dates=True).sort_index()
    p = B.load_predictions()
    p = p[p["gap"] == 0].assign(date=lambda t: pd.to_datetime(t["date"]))   # 缺資料那天畫的線不用
    q = {m: p[p["market"] == m].dropna(subset=["q10"]).set_index("date")["q10"].astype(float) for m in ("US", "TW")}
    f = B.DATA / "reports.json"
    return px, q, json.loads(f.read_text()) if f.exists() else {}


def due(px, q, rep, gap=()):
    """gap：最近收盤價有缺漏的市場。資料不完整就先不出刊，補齊後往回看 3 天仍抓得到。"""
    ev, out = all_events(px, q), []
    issued = max((pd.Timestamp(x["dataDate"]) for x in rep.get("specials", [])), default=None)
    for key, (m, _) in KEYS.items():
        if m in gap:
            continue
        s = px[m].dropna()
        last = max((pd.Timestamp(x["triggers"][key]) for x in rep.get("specials", []) if key in x["triggers"]), default=None)
        hits = [t for t in ev[key] if t in s.index[-LOOKBACK:] and (last is None or t > last)]
        if hits and new_wave(key, s, last, hits[-1]):
            out.append((key, hits[-1], ev[key][hits[-1]]))
    near = issued is not None and (px["US"].dropna().index > issued).sum() < GAP
    return [] if near and not any(k == "us_in" for k, *_ in out) else out


def why(px, q, items):
    h = ""
    for key, t, t0 in items:
        m = KEYS[key][0]
        s = px[m].dropna()
        name, c, dd = B.NAME[m], float(s[t]), float(B.drawdown(s)[t]) * 100
        if key == "us_in":
            gate = float(s[:t].iloc[-252:].max()) * (1 + B.STRESS_DD)
            h += f"<p><b>{KEYS[key][1]}。</b>{t:%Y-%m-%d} 收在 {c:,.0f} 點，低於門檻 {gate:,.0f} 點，距一年高點 −{abs(dd):.1f}%。</p>"
        else:
            line = float(s[t0]) * (1 + float(q[m][t0]) / 100)
            h += (f"<p><b>{KEYS[key][1]}。</b>{t:%Y-%m-%d} 收在 {c:,.0f} 點，跌破 {t0:%m-%d} 畫的一成數字 {line:,.0f} 點。"
                  f"從那天起跌了 {abs(c / float(s[t0]) - 1) * 100:.1f}%，現在距一年高點 −{abs(dd):.1f}%。</p>")
    return h


def history(px, key):
    """以前每一波第一次觸發之後，後來怎麼走。跌破一成數字的歷史用回放的預測。"""
    import replay
    from report import pc
    m = KEYS[key][0]
    s = px[m].dropna()
    if key == "us_in":
        ev = {t: None for t in entries(s) if t.year >= replay.STATS_FROM}
    else:
        d = replay.replay("down", px, B.forward_mae, B.HORIZON)
        ev = breaches(s, d[d["market"] == m].set_index("date")["q10"])
    mae, ret, dd = B.forward_mae(s), B.forward_ret(s), B.drawdown(s) * 100
    t = pd.DataFrame([{"d": x, "dd": dd[x], "mae": mae[x], "ret": ret[x]} for x in waves(key, s, ev)]).dropna()
    if len(t) < 5:
        return "<p>歷史次數不到 5 次，不做比較。</p>"
    up, worst = int((t["ret"] > 0).sum()), t.loc[t["ret"].idxmin()]
    if up / len(t) >= .65:
        view = "多數時候後來會回升，但途中通常還會再跌。要加碼就分批，不要搶第一天。"
    elif up / len(t) <= .35:
        view = "多數時候後來繼續跌。部位先照等風險部位降下來，不要急著加碼。"
    else:
        view = "後來漲跌都有，歷史給不出方向。部位照範圍的寬度決定。"
    rows = "".join(f"<tr><td class='num'>{r.d:%Y-%m-%d}</td><td class='n'>{pc(r.dd)}</td><td class='n'>{pc(r.mae)}</td><td class='n'>{pc(r.ret)}</td></tr>" for r in t.iloc[::-1].head(8).itertuples())
    return (f"<p><b>{view}</b>{replay.STATS_FROM} 年起，「{KEYS[key][1]}」有 {len(t)} 波。60 個交易日後，{up} 波上漲，報酬中位數 {pc(t['ret'].median())}。"
            f"最差的是 {worst['d']:%Y-%m} 那次，{pc(worst['ret'])}。20 日內最深再跌的中位數是 {pc(t['mae'].median())}。</p>"
            f"<table class='g'><thead><tr><th>觸發日（最近 {min(8, len(t))} 波）</th><th class='n'>當時距高點</th><th class='n'>20 日內最深再跌</th><th class='n'>60 日後報酬</th></tr></thead><tbody>{rows}</tbody></table>")


def today():
    return datetime.now(B.TPE).strftime("%Y-%m-%d")


def sync_index(rep):
    """出刊後，在 daily-desk 讀的索引裡加一句。每次更新都重做，因為 build.py 會重寫索引。

    顯示到 until 那天為止，規則和警示相同（build.alert_until）。
    """
    f, sp = B.DATA / "index.json", rep.get("specials", [])
    if not sp:
        return
    d = json.loads(f.read_text())
    day, text = d["days"][0], "已出加刊：" + sp[0]["headline"]
    if sp[0].get("until", "") >= today() and text not in day.get("alerts", []):
        day["alerts"] = [text] + day.get("alerts", [])
        day.setdefault("log", {}).setdefault("已出加刊", {})[sp[0]["dataDate"]] = sp[0]["headline"]
        f.write_text(json.dumps(d, ensure_ascii=False, indent=1))


def main():
    px, q, rep = load()
    lt = json.loads((B.DATA / "latest.json").read_text())
    items = due(px, q, rep, [r["m"] for r in lt["markets"] if r.get("gap")])
    if "--check" in sys.argv:
        print("要出刊：" + "、".join(KEYS[k][1] for k, *_ in items) if items else "不用出刊")
        return
    if items:
        import report
        date = lt["meta"]["dataDate"]
        ks = [k for k, *_ in items]
        title = KEYS[ks[0]][1]
        if "tw_breach" in ks[1:]:
            title += "，台股跌得比模型預期更深"
        elif "us_breach" in ks[1:]:
            title += "，跌得比模型預期更深"
        file = report.main({"date": date, "title": title, "why": why(px, q, items), "hist": history(px, items[0][0])})
        old = rep.get("specials", [])
        trig = {k: v for x in old if x["dataDate"] == date for k, v in x["triggers"].items()}   # 同一天重出，保留先前的觸發紀錄
        trig.update({k: str(t.date()) for k, t, _ in items})
        rep["specials"] = [{"dataDate": date, "file": file, "headline": title, "issued": today(), "until": B.alert_until(datetime.now(B.TPE)), "triggers": trig}] + [x for x in old if x["dataDate"] != date]
        (B.DATA / "reports.json").write_text(json.dumps(rep, ensure_ascii=False, indent=1))
        print("加刊", file, "｜", title)
    sync_index(rep)


if __name__ == "__main__":
    main()
