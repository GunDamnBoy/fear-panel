"""缺日處理：找出漏掉的交易日，依序補值；補不到就回報，不讓後面的程式拿錯的前一天來算。

起因：2026-12-24 06:46，Yahoo 的長期日線漏了 12-22，18 個指數的單日漲跌都變成兩日跌幅。
判斷缺日：交易所行事曆說有開盤，或自己的收盤紀錄（data/closes.csv）有這一天，但價格裡沒有。
補值順序：Yahoo 短期日線 → 官方來源（台股：證交所；美股、那斯達克 100、日股：FRED）→ 自己的收盤紀錄。
官方來源有回應、卻沒有這一天，代表臨時休市（例如颱風假），不算缺日。
半數以上的市場缺同一天，就停止更新，保留舊資料，等下一次重試。

python gaps.py --probe   測試官方來源連不連得到
"""
import io
import sys

import pandas as pd

LOOK = 30          # 檢查最近 30 個交易日
SKIP_MIN = 5       # 至少 5 個市場缺同一天，才可能停止更新
NEAR = 10          # 缺日在最近 10 個交易日內，預測就加註記
CAL = {"TW": "XTAI", "US": "XNYS", "SOX": "XNYS", "NDX": "XNYS", "JP": "XTKS", "KR": "XKRX", "HK": "XHKG",
       "SG": "XSES", "IN": "XBOM", "AU": "XASX", "DE": "XETR", "FR": "XPAR", "UK": "XLON", "CH": "XSWX",
       "EU": "XETR,XSWX", "CA": "XTSE", "BR": "BVMF", "MX": "XMEX", "TR": "XIST", "MY": "XKLS"}
# 行事曆不知道的臨時休市。之後遇到再加。
# 台股 2027 年依證交所休市表（2026-12-25 核對）：2-02、2-03 只辦結算交割，4-06、12-24、12-31 是補假。
CLOSED_DAYS = {"TW": ["2026-07-10", "2026-10-23", "2027-02-02", "2027-02-03", "2027-04-06", "2027-12-24", "2027-12-31"], "KR": ["2026-07-17"], "MY": ["2026-03-20", "2026-06-02"]}
FRED = {"US": "SP500", "NDX": "NASDAQ100", "JP": "NIKKEI225"}
LOG_COLS = ["date", "market", "close", "src"]
_CAL = {}


def sessions(m, start, end):
    """行事曆上的交易日。套件不能用、或日期超出行事曆範圍時，回傳空的，改靠收盤紀錄判斷。"""
    try:
        import exchange_calendars as xc
        days = None
        for code in CAL[m].split(","):
            k = _CAL.setdefault(code, xc.get_calendar(code))
            if end > k.last_session:
                print(f"{m} 的行事曆只到 {k.last_session:%Y-%m-%d}")
            s = k.sessions
            s = s[(s >= start) & (s <= end)]
            days = s if days is None else days.intersection(s)
        return days.difference(pd.to_datetime(CLOSED_DAYS.get(m, [])))
    except Exception as e:
        print(f"{m} 的行事曆不能用：{e}")
        return pd.DatetimeIndex([])


def _get(url):
    import requests
    r = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0 (fear-panel)"})
    r.raise_for_status()
    return r


def twse(start, end):
    out = {}
    for p in pd.period_range(start, end, freq="M"):
        j = _get(f"https://www.twse.com.tw/rwd/zh/TAIEX/MI_5MINS_HIST?date={p.year}{p.month:02d}01&response=json").json()
        for row in j.get("data", []):
            y, mo, d = (int(x) for x in row[0].split("/"))
            out[pd.Timestamp(y + 1911, mo, d)] = float(row[4].replace(",", ""))
    return out


def fred(series, start):
    t = pd.read_csv(io.StringIO(_get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}&cosd={start:%Y-%m-%d}").text))
    v = pd.to_numeric(t.iloc[:, 1], errors="coerce")
    return {d: float(x) for d, x in zip(pd.to_datetime(t.iloc[:, 0]), v) if x == x}


def official(m, start, end):
    """官方收盤價。回傳 (來源名稱, {日期: 收盤價})；沒有官方來源就回傳 None。"""
    if m == "TW":
        return "twse", twse(start, end)
    if m in FRED:
        return "fred", fred(FRED[m], start)
    return None


def fill(m, s, have, days, src, name, jump):
    """用 have 補 days。和前一筆差太多的不採用。"""
    for d in days:
        if d in have and d not in s.index:
            before = s[s.index < d]
            v = float(have[d])
            if len(before) and abs(v / float(before.iloc[-1]) - 1) < jump:
                s = pd.concat([s, pd.Series([v], index=[d])]).sort_index()
                src[(m, d)] = name
            else:
                print(f"{m} {d:%Y-%m-%d} 的 {name} 數字不合理（{v}），不採用")
    return s


def complete(px, src, log, now, closed, jump, short=None, get_official=official):
    """回傳 (補好的價格, 補了哪些, 還缺哪些)。src 會記下每一筆補值的來源。"""
    cols, filled, missing, expect = {}, {}, {}, {}
    for m in px.columns:
        s = px[m].dropna()
        if s.empty:
            cols[m] = s
            continue
        start = s.index[-LOOK] if len(s) >= LOOK else s.index[0]
        end = pd.Timestamp(now.date())
        g = log[log["market"] == m]
        mine = {d: float(v) for d, v in zip(g["date"], g["close"]) if d >= start}
        want = sessions(m, start, end).union(pd.DatetimeIndex(sorted(mine)))
        want = [d for d in want if closed(m, d, now)]
        expect[m] = set(want)
        need = lambda: [d for d in want if d not in s.index]
        todo = need()
        if todo:
            if short:
                try:
                    s = fill(m, s, short(m), todo, src, "yahoo_short", jump)
                except Exception as e:
                    print(f"{m} 短期日線失敗：{e}")
            if need():
                try:
                    o = get_official(m, start, end)
                except Exception as e:
                    print(f"{m} 官方來源失敗：{e}")
                    o = None
                if o:
                    s = fill(m, s, o[1], need(), src, o[0], jump)
                    later = max(o[1], default=None)   # 官方有更晚的日子、卻沒有這一天，就是休市
                    want = [d for d in want if d in s.index or d in mine or later is None or d > later]
                    expect[m] = set(want)
            s = fill(m, s, mine, need(), src, "log", jump)
            done = [d for d in todo if d in s.index]
            if done:
                filled[m] = done
            if need():
                missing[m] = need()
        cols[m] = s
    for d in sorted({d for v in missing.values() for d in v}):
        miss, exp = [m for m in missing if d in missing[m]], [m for m in expect if d in expect[m]]
        if len(miss) >= SKIP_MIN and len(miss) * 2 >= len(exp):
            sys.exit(f"{d:%Y-%m-%d} 有 {len(miss)}／{len(exp)} 個市場缺收盤價，停止更新，保留舊資料")
    return pd.DataFrame(cols).reindex(columns=px.columns).sort_index(), filled, missing


def load_log(f):
    if not f.exists():
        return pd.DataFrame(columns=LOG_COLS)
    t = pd.read_csv(f)
    t["date"] = pd.to_datetime(t["date"])
    return t


def save_log(f, px, src):
    """記下最近 60 天已收盤的價格。每次重寫：正式收盤價出來後，會蓋掉先前暫用的報價。"""
    rows = []
    for m in px.columns:
        for d, v in px[m].dropna().iloc[-60:].items():
            rows.append((f"{d:%Y-%m-%d}", m, round(float(v), 4), src.get((m, d), "yahoo")))
    pd.DataFrame(rows, columns=LOG_COLS).sort_values(["date", "market"]).to_csv(f, index=False)


def probe():
    end = pd.Timestamp.now().normalize()
    for m in ("TW", "US", "NDX", "JP"):
        try:
            name, v = official(m, end - pd.Timedelta(days=12), end)
            print(f"官方來源 {m}（{name}）可用：", "、".join(f"{d:%m-%d} {v[d]:,.2f}" for d in sorted(v)[-3:]))
        except Exception as e:
            print(f"官方來源 {m} 連不到：{type(e).__name__} {str(e)[:120]}")


if __name__ == "__main__" and "--probe" in sys.argv:
    probe()
