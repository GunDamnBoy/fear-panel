"""對答案：假裝回到過去，用當時已知的資料畫範圍，再和後來的實際走勢比對。

做法：每年年初重新訓練一次，只用當時結果已經揭曉的日子，然後預測那一整年。
注意：模型的寫法是 2026-12 才定案的，設計時看過這段歷史。
所以這不是新的檢驗，成績會比真正上線後好看。真正的成績看 latest.json 的 tracking。

輸出 data/replay.json。由每月排程執行，也可以手動跑：python replay.py
"""
import json
from datetime import datetime

import numpy as np
import pandas as pd

import build as B

STATS_FROM, CHART_FROM = 2010, 2019


def replay(name, px, target, horizon):
    mod, cats, frames = B.load_model(name), list(px.columns), []
    for m in cats:
        s = px[m].dropna()
        f = mod.features(s).astype(float)
        f["market"] = pd.Categorical([m] * len(f), categories=cats)
        f["y"] = target(s)
        f["date"] = s.index
        f["known"] = pd.Series(s.index, index=s.index).shift(-horizon)   # 這一天的結果何時揭曉
        f["dd"] = B.drawdown(s)
        frames.append(f)
    panel = pd.concat(frames, ignore_index=True)
    cols = [c for c in panel.columns if c not in ("y", "date", "known", "dd")]
    out = []
    for yr in range(STATS_FROM, panel["date"].max().year + 1):
        start = pd.Timestamp(yr, 1, 1)
        tr = panel[panel["y"].notna() & (panel["known"] < start)]
        te = panel[panel["date"].dt.year == yr]
        p = mod.predict(mod.fit(tr[cols], tr["y"]), te[cols])
        out.append(pd.concat([te[["market", "date", "y", "dd"]].astype({"market": str}), p], axis=1))
    return pd.concat(out, ignore_index=True)


def pct(x):
    return round(float(x.mean()) * 100, 1) if len(x) else None


def main():
    px = pd.read_csv(B.ROOT / "models" / "data" / "prices.csv", index_col=0, parse_dates=True).sort_index()
    down = replay("down", px, B.forward_mae, B.HORIZON)
    up = replay("up", px, B.forward_ret, B.UP_HORIZON)
    up["w"] = up["q90"] - up["q10"]
    base = up[up["market"] == "US"].set_index("date")[["w", "y"]].rename(columns={"w": "usw", "y": "usy"})
    res = {}
    for m, _, name in B.SHOWN:
        if m not in px:
            continue
        d, u = (x[x["market"] == m].set_index("date").sort_index() for x in (down, up))
        dk, uk = d[d["y"].notna()], u[u["y"].notna()]
        ds, us = dk[dk["dd"] <= B.STRESS_DD], uk[uk["dd"] <= B.STRESS_DD]
        inside = lambda t: (t["y"] >= t["q10"]) & (t["y"] <= t["q90"])
        # 等風險部位有沒有用：換算前後，震盪各是美股的幾倍
        k = uk.join(base, how="inner").dropna()
        raw, adj = (round(float(x.std() / k["usy"].std()), 2) for x in (k["y"], k["y"] * k["usw"] / k["w"]))
        # 每週取最後一個交易日，圖才不會太密
        j = pd.DataFrame({"q10": d["q10"], "mae": d["y"], "u10": u["q10"], "u50": u["q50"], "u90": u["q90"], "ret": u["y"]})
        j = j[j.index.year >= CHART_FROM]
        j = j.groupby(j.index.to_period("W-FRI")).tail(1)
        r1 = lambda s: [None if pd.isna(v) else round(float(v), 1) for v in s]
        res[m] = {"name": name, "n": int(len(uk)), "in80": pct(inside(uk)), "below": pct(uk["y"] < uk["q10"]), "above": pct(uk["y"] > uk["q90"]),
                  "breach": pct(dk["y"] < dk["q10"]), "nS": int(len(us)), "in80S": pct(inside(us)), "breachS": pct(ds["y"] < ds["q10"]),
                  "raw": raw, "adj": adj,
                  "d": [x.strftime("%Y-%m-%d") for x in j.index], **{c: r1(j[c]) for c in j}}
    ku, kd = up[up["y"].notna()], down[down["y"].notna()]
    keep = [m for m, _, _ in B.MARKETS]
    ku, kd = ku[ku["market"].isin(keep)], kd[kd["market"].isin(keep)]
    ok = (ku["y"] >= ku["q10"]) & (ku["y"] <= ku["q90"])
    by_year = {int(y): pct(g) for y, g in ok.groupby(ku["date"].dt.year)}
    out = {"built": datetime.now(B.TPE).strftime("%Y-%m-%d %H:%M"), "from": STATS_FROM, "last": str(ku["date"].max().date()),
           "all": {"in80": pct(ok), "breach": pct(kd["y"] < kd["q10"]), "byYear": by_year}, "markets": res}
    (B.DATA / "replay.json").write_text(json.dumps(out, ensure_ascii=False, separators=(",", ":")))
    print("對答案｜60 日後落在範圍內", out["all"]["in80"], "%（理想 80）｜跌破一成數字", out["all"]["breach"], "%（理想 10）")
    for m, r in res.items():
        print(f'{r["name"]:8s} 範圍內 {r["in80"]}%  壓力日 {r["in80S"]}%（{r["nS"]} 天）  跌破一成 {r["breach"]}%  壓力日 {r["breachS"]}%')


if __name__ == "__main__":
    main()
