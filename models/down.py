"""bullbear-lab2 賽道 A 的模型。autoresearch 只能改這個檔案。

模型：市場別水準 × 波動度部分縮放。
- 先把 y 除以 gvol^B_GV × (gvol5/gvol)^C_G5 × (vol20/gvol)^B_VOL × (vol5/vol20)^C_V5 × exp(-D_R20·max(ret20,0)/(vol20·√20))（部分縮放，波動度大時跌幅放大但不成比例），取全體歷史分位數 k。
- q10：k(L10) × vol^B_VOL × (市場中位數 / 全體中位數)^A
- q50：k(L50) × vol^B_VOL × (市場中位數 / 全體中位數)^B
- q90：固定為 0（約 16% 的日子之後 20 天都沒跌破進場價）。
"""
from pathlib import Path

import numpy as np
import pandas as pd

L10, L50 = 0.145, 0.52  # 校準修正後的估計水準
A = 0.35   # q10 的市場比例次方
B = 0.5    # q50 的市場比例次方（波動度已解釋部分市場差異，故調低）
B_VOL = 0.5    # 本市場相對全球波動度 (vol20/gvol) 的次方：橫斷面差異縮放較完整
C_V5 = 0.15    # 短期波動度相對 vol20 的次方（最近幾天波動放大 → 跌幅更深）
VOL_FLOOR = 1e-3
D_R20 = 0.1    # 近 20 日正報酬（以 vol20·√20 標準化）：剛反彈 → 跌幅較淺（負報酬不調整）
B_GV = 0.30    # 全球波動度（各市場 40 日波動度中位數，前一交易日）的次方
C_G5 = 0.25    # 全球短期波動度比（各市場 5 日波動度中位數 / 40 日，前一交易日）的次方
_GV = None


def _rms(r, w):
    """零均值的波動度：sqrt(平均 r^2)。"""
    return np.sqrt((r ** 2).rolling(w).mean())


def _global_vol():
    """各市場 40 日、5 日波動度的中位數，往後移一個日期：t 日只用到 t-1 日以前的資料。"""
    global _GV
    if _GV is None:
        px = pd.read_csv(Path(__file__).resolve().parent / "data" / "prices.csv",
                         index_col=0, parse_dates=True)
        v = pd.DataFrame({m: _rms(np.log(px[m].dropna()).diff(), 40) for m in px.columns})
        g = v.sort_index().ffill().median(axis=1).shift(1)
        v5 = pd.DataFrame({m: _rms(np.log(px[m].dropna()).diff(), 5) for m in px.columns})
        g5 = v5.sort_index().ffill().median(axis=1).shift(1)
        _GV = pd.DataFrame({"g": g, "g5": g5})
    return _GV


def features(px):
    f = pd.DataFrame(index=px.index)
    r = np.log(px).diff()
    f["vol20"] = np.sqrt((r ** 2).ewm(halflife=20, min_periods=20).mean())   # 半衰期 20 天的 EWMA 波動度
    f["vol5"] = _rms(r, 5)
    f["ret20"] = px.pct_change(20)
    G = _global_vol().reindex(px.index)
    f["gvol"] = G["g"].to_numpy()
    f["g5r"] = (G["g5"] / G["g"]).to_numpy()
    return f


def _vol(X, fill):
    v20 = X["vol20"].fillna(fill).clip(lower=VOL_FLOOR)
    v5r = (X["vol5"].fillna(v20) / v20).clip(0.2, 5)
    r20 = (X["ret20"].fillna(0).clip(lower=0) / (v20 * np.sqrt(20))).clip(0, 5)
    gv = X["gvol"].fillna(v20).clip(lower=VOL_FLOOR)
    g5r = X["g5r"].fillna(1).clip(0.2, 5) ** C_G5
    return g5r * gv ** B_GV * (v20 / gv) ** B_VOL * v5r ** C_V5 * np.exp(-D_R20 * r20)


def fit(X, y):
    mk = X["market"].astype(str)
    med = y.groupby(mk).quantile(L50)
    ratio = med / y.quantile(L50)
    fill = float(X["vol20"].median())
    z = y / _vol(X, fill)
    return {"r10": (ratio ** A).to_dict(), "r50": (ratio ** B).to_dict(),
            "k10": float(z.quantile(L10)), "k50": float(z.quantile(L50)), "fill": fill}


def predict(model, X):
    mk = X["market"].astype(str)
    v = _vol(X, model["fill"])
    out = pd.DataFrame(index=X.index)
    out["q10"] = model["k10"] * v * mk.map(model["r10"]).fillna(1.0).astype(float)
    out["q50"] = model["k50"] * v * mk.map(model["r50"]).fillna(1.0).astype(float)
    out["q90"] = 0.0
    return out
