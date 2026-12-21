"""bullbear-lab2-up 賽道 B 的模型。autoresearch 只能改這個檔案。
線性分位數迴歸：y ~ 一年波動、短期指數加權波動、1.25–2 年趨勢與其絕對值（只用非壓力日配適）。"""
from pathlib import Path

import numpy as np
import pandas as pd

QS = {"q10": 0.10, "q50": 0.50, "q90": 0.90}
FE = ["v252", "ews", "exc", "excl", "drift", "adrift", "ashp", "lv252", "gexc", "kurt", "gxe"]
_G = None


def _global():
    """各國股市短期波動超出一年波動的平均（不含產業指數），一律用前一個交易日的值。"""
    global _G
    if _G is None:
        P = pd.read_csv(Path(__file__).resolve().parent / "data" / "prices.csv", index_col=0, parse_dates=True)
        P = P.drop(columns=[c for c in ("SOX", "NDX") if c in P.columns])
        R = np.log(P).diff()
        ews = np.sqrt((R ** 2).ewm(halflife=10, min_periods=20).mean())
        v252 = R.rolling(252, min_periods=126).std()
        _G = (np.maximum(ews - v252, 0) * np.sqrt(60) * 100).mean(1).shift(1)
    return _G


def features(px):
    f = pd.DataFrame(index=px.index)
    r = np.log(px).diff()
    f["dd252"] = px / px.rolling(252, min_periods=60).max() - 1
    f["v252"] = r.rolling(252, min_periods=126).std() * np.sqrt(60) * 100
    f["lv252"] = np.log(f["v252"])
    f["kurt"] = r.rolling(252, min_periods=126).kurt()
    # 短期波動：半衰期 7 日的指數加權波動
    f["ews"] = np.sqrt((r ** 2).ewm(halflife=7, min_periods=20).mean()) * np.sqrt(60) * 100
    # 短期波動超出一年波動的部分（只取正值）
    f["exc"] = np.maximum(f["ews"] - f["v252"], 0)
    # 一年波動超出該市場長期（擴張視窗）波動的部分
    vall = r.expanding(1260).std() * np.sqrt(60) * 100
    f["excl"] = np.maximum(f["v252"] - vall, 0)
    # 1.2–2 年平均趨勢（300/400/500 日平均），換算成每 60 交易日的 %
    f["drift"] = np.mean([np.log(px / px.shift(L)) / (L / 60) for L in (300, 400, 500)], axis=0) * 100
    # 趨勢絕對值：讓分佈寬度可以隨趨勢強弱不對稱地變化
    f["adrift"] = f["drift"].abs()
    # 趨勢強度相對波動的絕對值（類似夏普值）
    f["ashp"] = (f["drift"] / f["v252"] * 10).abs()
    f["gexc"] = _global().reindex(px.index, method="ffill").to_numpy()
    # 全球恐慌 × 本地短期波動的交互作用
    f["gxe"] = f["gexc"] * f["ews"] / 10
    return f


def _qfit(A, z, q, it=60, eps=1e-3):
    """IRLS 線性分位數迴歸（確定性）。"""
    A = np.column_stack([np.ones(len(A)), A])
    b = np.linalg.lstsq(A, z, rcond=None)[0]
    for _ in range(it):
        r = z - A @ b
        w = np.where(r >= 0, q, 1 - q) / np.maximum(np.abs(r), eps)
        Aw = A * w[:, None]
        bn = np.linalg.solve(A.T @ Aw + 1e-9 * np.eye(A.shape[1]), Aw.T @ z)
        done = np.max(np.abs(bn - b)) < 1e-7
        b = bn
        if done:
            break
    return b


def fit(X, y):
    A = X[FE].to_numpy(dtype=float)
    # 只用非壓力日配適，再靠波動度外推到壓力日；q90 放寬到跌幅 15% 以內
    dd = X["dd252"].to_numpy()
    fin = np.isfinite(A).all(1)
    z = (np.sqrt(1 + y.to_numpy() / 100) - 1) * 200  # Box-Cox λ=0.5 空間配適（分位數經單調轉換不變）
    b = {}
    for c, q in QS.items():
        ok = fin & (dd > (-0.15 if c == "q90" else -0.10))
        Ac = A[ok].copy()
        # 各分位數略去的特徵：q10 不用一年波動水準；q90 不用短期波動水準與 |趨勢/波動|
        for d in {"q10": ["v252"], "q50": [], "q90": ["ews", "ashp"]}[c]:
            Ac[:, FE.index(d)] = 0.0
        b[c] = _qfit(Ac, z[ok], q)
    return {"b": b, "med": np.nanmedian(A, 0)}


def predict(model, X):
    A = X[FE].to_numpy(dtype=float)
    A = np.where(np.isfinite(A), A, model["med"])
    P = np.column_stack([model["b"][c][0] + A @ model["b"][c][1:] for c in QS])
    P = (np.maximum(1 + np.sort(P, 1) / 200, 1e-6) ** 2 - 1) * 100
    return pd.DataFrame(P, columns=list(QS), index=X.index)
