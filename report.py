"""每月台美 PDF。讀 build.py 和 replay.py 的輸出，產生 reports/fear-YYYY-MM.pdf 和 data/reports.json。

文字全部由規則產生：先回顧，再展望，最後寫什麼情況會改變看法。
它不寫新聞和行情原因，那部分要由人補。
用法：python report.py（需要 Google Chrome；中文字型在 fonts/）
加刊由 special.py 呼叫 main(sp)，沿用同一套版面。
"""
import base64
import html
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pandas as pd

import build as B

RED, INK, MUTE, LINE, SOFT = "#e63946", "#0b0b0b", "#5b615e", "#d9dedb", "#f3f6f4"


def pc(v, d=1):
    return f"{'+' if v > 0 else '−' if v < 0 else ''}{abs(v):.{d}f}%"


def lv(v):
    return f"{v:,.0f}"


def dd_chart(px, items, w=680, h=255):
    """近一年距高點的跌幅。items: [(代號, 名稱, 顏色, 線寬)]"""
    data = {m: (B.drawdown(px[m].dropna()) * 100).iloc[-252:] for m, *_ in items}
    lo = min(float(s.min()) for s in data.values())
    mn = -10 * (int(-lo // 10) + 1)
    d0, d1 = min(s.index[0] for s in data.values()), max(s.index[-1] for s in data.values())
    L, R, T, Bt = 40, 92, 8, 22
    X = lambda d: L + (d - d0).days / (d1 - d0).days * (w - L - R)
    Y = lambda v: T + v / mn * (h - T - Bt)
    g = ""
    step = 10 if mn >= -50 else 20
    for v in range(0, mn - 1, -step):
        g += f'<line x1="{L}" x2="{w - R}" y1="{Y(v):.1f}" y2="{Y(v):.1f}" stroke="{LINE}"/><text x="{L - 6}" y="{Y(v) + 4:.1f}" text-anchor="end">{"−" if v else ""}{-v}%</text>'
    g += f'<line x1="{L}" x2="{w - R}" y1="{Y(-10):.1f}" y2="{Y(-10):.1f}" stroke="{RED}" stroke-width="1.5" stroke-dasharray="4 4"/>'
    for d in pd.date_range(d0, d1, freq="MS"):
        if d.month % 2 and X(d) < w - R - 20:
            g += f'<text x="{X(d):.1f}" y="{h - 6}">{d.year}/{d.month}</text>'
    ends = []
    for m, name, col, sw in items:
        s = data[m]
        p = "M" + "L".join(f"{X(d):.1f} {Y(v):.1f}" for d, v in s.items())
        g += f'<path d="{p}" fill="none" stroke="{col}" stroke-width="{sw}" stroke-linejoin="round"/>'
        ends.append([Y(float(s.iloc[-1])) + 4, name, float(s.iloc[-1])])
    ends.sort()
    for a, b in zip(ends, ends[1:]):
        b[0] = max(b[0], a[0] + 14)
    for y, name, v in ends:
        g += f'<text x="{w - R + 6}" y="{y:.1f}" class="lab">{name} {pc(v, 0)}</text>'
    return f'<svg viewBox="0 0 {w} {h}">{g}</svg>'


def fan_chart(s, r, w=330, h=285):
    """近 90 日收盤價，加上 20 日內再跌、60 日後範圍換算成的點位。右半邊只是標示位置，不照時間比例。"""
    s = s.dropna().iloc[-90:]
    c, n, f = float(s.iloc[-1]), len(s), 90
    at = lambda p: c * (1 + p / 100)
    vals = [float(s.min()), float(s.max()), at(r["u10"]), at(r["u90"]), at(r["q10"]), r["gate"]]
    lo, hi = min(vals), max(vals)
    lo, hi = lo - (hi - lo) * .06, hi + (hi - lo) * .06
    L, R, T, Bt = 4, 78, 8, 34
    X = lambda i: L + i / (n - 1 + f) * (w - L - R)
    Y = lambda v: T + (hi - v) / (hi - lo) * (h - T - Bt)
    x0, x20, x60 = X(n - 1), X(n - 1 + 40), X(n - 1 + 82)
    g = f'<line x1="{L}" x2="{x60 + 6:.1f}" y1="{Y(r["gate"]):.1f}" y2="{Y(r["gate"]):.1f}" stroke="{RED}" stroke-width="1.5" stroke-dasharray="4 4"/>'
    g += '<path d="M' + "L".join(f"{X(i):.1f} {Y(v):.1f}" for i, v in enumerate(s)) + f'" fill="none" stroke="{INK}" stroke-width="2" stroke-linejoin="round"/>'
    g += f'<text x="{L}" y="{Y(r["gate"]) - 6:.1f}" class="halo">壓力區門檻 {lv(r["gate"])}</text>'
    g += f'<rect x="{x60 - 6:.1f}" y="{Y(at(r["u90"])):.1f}" width="12" height="{Y(at(r["u10"])) - Y(at(r["u90"])):.1f}" fill="{RED}" opacity=".85"/>'
    g += f'<circle cx="{x60:.1f}" cy="{Y(at(r["u50"])):.1f}" r="4" fill="{INK}" stroke="#fff" stroke-width="1.5"/>'
    g += f'<path d="M{x20 - 6:.1f} {Y(at(r["q10"])):.1f}h12" stroke="{INK}" stroke-width="3"/><circle cx="{x0:.1f}" cy="{Y(c):.1f}" r="3.5" fill="{INK}"/>'
    g += f'<text x="{x20:.1f}" y="{Y(at(r["q10"])) + 15:.1f}" text-anchor="middle" class="lab">{lv(at(r["q10"]))}</text>'
    ys = [Y(at(r["u90"])) + 5, Y(at(r["u50"])) + 4, Y(at(r["u10"])) + 2]
    for y, v in zip(ys, (r["u90"], r["u50"], r["u10"])):
        g += f'<text x="{x60 + 11:.1f}" y="{y:.1f}" class="lab">{lv(at(v))}</text>'
    for x, t in ((x0, "今天"), (x20, "20 日內"), (x60, "60 日後")):
        g += f'<text x="{x:.1f}" y="{h - 8}" text-anchor="middle">{t}</text>'
    return f'<svg viewBox="0 0 {w} {h}">{g}</svg>'


def range_bar(r):
    X = lambda v: max(0, min(100, (v + 40) / 80 * 100))
    col = RED if r["stress"] else "#a9aeab"
    return (f'<div class="rg"><i style="left:{X(r["u10"]):.1f}%;width:{X(r["u90"]) - X(r["u10"]):.1f}%;background:{col}"></i><u></u>'
            f'<b style="left:{X(r["u50"]):.1f}%"></b></div>')


def month_facts(s, month):
    s = s.dropna()
    cur, prev = s[s.index.to_period("M") == month], s[s.index.to_period("M") < month]
    dd = B.drawdown(s) * 100
    d = dd[dd.index.to_period("M") == month]
    return {"ret": (float(cur.iloc[-1]) / float(prev.iloc[-1]) - 1) * 100, "low": float(d.min()), "lowday": d.idxmin(),
            "days": int((d <= -10).sum()), "n": len(d), "start": float(dd[dd.index < cur.index[0]].iloc[-1])}


def font_css():
    """中文字型放在 fonts/，直接嵌進網頁，不必在每台機器上安裝。"""
    css = ""
    for w, name in ((400, "Regular"), (700, "Bold"), (900, "Black")):
        b = base64.b64encode((Path(__file__).resolve().parent / "fonts" / f"NotoSansTC-{name}.woff2").read_bytes()).decode()
        css += f"@font-face{{font-family:'FP TC';font-weight:{w};src:url(data:font/woff2;base64,{b}) format('woff2')}}"
    return css


def print_pdf(doc, out):
    out.parent.mkdir(exist_ok=True)
    chrome = os.environ.get("CHROME") or next((c for c in ("google-chrome", "chromium", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome") if shutil.which(c)), None)
    if not chrome:
        sys.exit("找不到 Chrome，無法產生 PDF")
    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "r.html"
        f.write_text(doc.replace("<style>", "<style>" + font_css(), 1))
        subprocess.run([chrome, "--headless=new", "--no-sandbox", "--disable-gpu", f"--user-data-dir={td}/u", "--no-pdf-header-footer", "--virtual-time-budget=10000",
                        f"--print-to-pdf={out}", f.as_uri()], check=True, capture_output=True, timeout=120)


def main(sp=None):
    lt = json.loads((B.DATA / "latest.json").read_text())
    px = pd.read_csv(B.ROOT / "models" / "data" / "prices.csv", index_col=0, parse_dates=True).sort_index()
    R = {r["m"]: r for r in lt["markets"] if not r.get("missing")}
    tw, us, sox, ndx = R["TW"], R["US"], R.get("SOX"), R.get("NDX")
    for m, r in R.items():   # 圖用 prices.csv，數字用 latest.json，兩邊必須是同一次更新
        if abs(float(px[m].dropna().iloc[-1]) / r["close"] - 1) > 1e-4:
            sys.exit(f"{r['name']} 的價格檔和 latest.json 對不上，停止")
    data_date = pd.Timestamp(lt["meta"]["dataDate"])
    # 月報在每月 1 日產生。用台美兩邊較早的日期決定月份，排程延遲到亞洲收盤後也不會跳到新的月份
    month = min(pd.Timestamp(tw["date"]), pd.Timestamp(us["date"])).to_period("M")
    F = {m: month_facts(px[m], month) for m in R}
    at = lambda r, p: lv(r["close"] * (1 + p / 100))

    # ---- 觀點（規則產生）
    head = {(True, False): "壓力在台股，美股還沒進入壓力區", (True, True): "台股和美股都在壓力區",
            (False, True): "壓力在美股，台股還沒進入壓力區", (False, False): "台股和美股都不在壓力區"}[(tw["stress"], us["stress"])]
    k = tw["risk"]
    if k <= 90:
        v1 = ("台股的部位要比美股小", f"美股放 100 元，台股放 {k} 元，震盪才會比較接近。台股 60 日後的範圍是 {pc(tw['u10'], 0)} 到 {pc(tw['u90'], 0)}，美股是 {pc(us['u10'], 0)} 到 {pc(us['u90'], 0)}。")
    elif k >= 110:
        v1 = ("台股的部位可以比美股大", f"美股放 100 元，台股放 {k} 元，震盪才會比較接近。這只換算風險，不代表台股比較值得買。")
    else:
        v1 = ("台股和美股的部位可以接近", f"兩邊的範圍寬度差不多。美股放 100 元，台股放 {k} 元。")
    low20 = f"一成機率，20 個交易日內會跌破 {at(tw, tw['q10'])} 點（再跌 {abs(tw['q10']):.0f}% 以上）。"
    if tw["stress"]:
        v2 = ("台股如果要加碼，分批比一次到位合適", low20 + "模型看不出底部，只看得出範圍很寬。" if tw["u90"] - tw["u10"] >= 25 else low20 + "模型看不出底部。")
    else:
        v2 = ("台股目前沒有壓力區的加碼條件", low20 + "模型只在壓力日驗證過，這個數字僅供參考。")
    if sox and sox["dd"] <= us["dd"] - 10:
        v3 = ("壓力集中在半導體，不是整個美股", f"費城半導體距一年高點 {pc(sox['dd'])}，那斯達克 100 是 {pc(ndx['dd'])}，美股只有 {pc(us['dd'])}。台股權值集中在半導體，走勢會比較像費城半導體。")
    elif sox:
        v3 = ("半導體和大盤的跌幅接近", f"費城半導體距一年高點 {pc(sox['dd'])}，美股是 {pc(us['dd'])}。目前看不出壓力只集中在半導體。")
    trig = []
    trig.append(f"美股收盤跌破 <b>{lv(us['gate'])}</b> 點：進入壓力區，兩邊的部位都要重算。" if not us["stress"] else f"美股收盤站回 <b>{lv(us['gate'])}</b> 點：離開壓力區。")
    trig.append(f"台股收盤站回 <b>{lv(tw['gate'])}</b> 點：離開壓力區。" if tw["stress"] else f"台股收盤跌破 <b>{lv(tw['gate'])}</b> 點：進入壓力區。")
    trig.append(f"台股在 20 個交易日內跌破 <b>{at(tw, tw['q10'])}</b> 點：比模型預期的更深，部位要重新檢查。")
    views = "".join(f'<li><b>{a}。</b>{b}</li>' for a, b in (v1, v2, v3) if a)

    def kv(name, a, b):
        return f"<tr><td>{name}</td><td class='n'>{a}</td><td class='n'>{b}</td></tr>"
    key = "".join([
        kv("收盤", f"{lv(tw['close'])}<small>{tw['date'][5:]}</small>", f"{lv(us['close'])}<small>{us['date'][5:]}</small>"),
        kv("本月漲跌", pc(F["TW"]["ret"]), pc(F["US"]["ret"])),
        kv("距一年高點", f"<b class='{'hot' if tw['stress'] else ''}'>{pc(tw['dd'])}</b>", f"<b class='{'hot' if us['stress'] else ''}'>{pc(us['dd'])}</b>"),
        kv("20 日內再跌，一半機率更深", f"{pc(tw['q50'])}<small>{at(tw, tw['q50'])}</small>", f"{pc(us['q50'])}<small>{at(us, us['q50'])}</small>"),
        kv("20 日內再跌，一成機率更深", f"{pc(tw['q10'])}<small>{at(tw, tw['q10'])}</small>", f"{pc(us['q10'])}<small>{at(us, us['q10'])}</small>"),
        kv("60 日後，八成機率的範圍", f"{pc(tw['u10'], 0)}～{pc(tw['u90'], 0)}<small>{at(tw, tw['u10'])}～{at(tw, tw['u90'])}</small>",
           f"{pc(us['u10'], 0)}～{pc(us['u90'], 0)}<small>{at(us, us['u10'])}～{at(us, us['u90'])}</small>"),
        kv("等風險部位", f"<b>{tw['risk']}</b>", "<b>100</b>（基準）")])

    # ---- 回顧
    def rv(r, f):
        a = f"<b>{r['name']}本月{'上漲' if f['ret'] >= 0 else '下跌'} {abs(f['ret']):.1f}%。</b>距一年高點從 {pc(f['start'])} 變成 {pc(r['dd'])}。"
        a += f"本月最深是 {f['lowday']:%m/%d} 的 {pc(f['low'])}。"
        a += f"{f['n']} 個交易日裡，{f['days']} 天在壓力區。" if f["days"] else "整個月都不在壓力區。"
        return f"<p>{a}</p>"
    ctry = sorted((r for r in R.values() if not r["sector"]), key=lambda r: F[r["m"]]["ret"])
    nm = lambda rs: "、".join(f"{r['name']} {pc(F[r['m']]['ret'])}" for r in rs)
    glob = f"<p><b>全球 16 個市場，{lt['nStress']} 個在壓力區。</b>本月最強：{nm(ctry[::-1][:3])}。本月最弱：{nm(ctry[:3])}。</p>"
    items = [("SOX", "費半", "#a9aeab", 2), ("US", "美股", INK, 2), ("TW", "台股", RED, 2.5)]
    dd_svg = dd_chart(px, [i for i in items if i[0] in R])

    # ---- 全球表
    order = sorted((r for r in R.values() if not r["sector"]), key=lambda r: r["dd"]) + [r for r in R.values() if r["sector"]]
    gt = "".join(f"<tr><td><b>{r['name']}</b></td><td class='n{' hot' if r['stress'] else ''}'>{pc(r['dd'])}</td><td class='n'>{pc(F[r['m']]['ret'])}</td>"
                 f"<td class='n'>{pc(r['q10'])}</td><td>{range_bar(r)}</td><td class='n'>{pc(r['u10'], 0)}～{pc(r['u90'], 0)}</td><td class='n'><b>{r['risk']}</b></td></tr>" for r in order)

    # ---- 對答案：60 個交易日前畫的範圍，今天到期
    ans, rp_f = "", B.DATA / "replay.json"
    if rp_f.exists():
        rp = json.loads(rp_f.read_text())
        for m in ("TW", "US"):
            q = rp["markets"].get(m)
            i = max((i for i, v in enumerate(q["ret"]) if v is not None), default=None) if q else None
            if i is None:
                continue
            lo, hi, y = q["u10"][i], q["u90"][i], q["ret"][i]
            res = "落在範圍內" if lo <= y <= hi else ("跌破範圍下緣" if y < lo else "超過範圍上緣")
            ans += (f"<p><b>{q['name']}：{res}。</b>用 {q['d'][i]} 當時的資料畫，範圍是 {pc(lo)} 到 {pc(hi)}，60 個交易日後實際是 {pc(y)}。"
                    f"{rp['from']} 年起，落在範圍內的比例是 {q['in80']:.0f}%，理想值 80%。</p>")
        t, s = rp["markets"]["TW"], rp["markets"].get("SOX")
        ans += f"<p><b>等風險部位只能縮小差距。</b>{rp['from']} 年起回放，台股的震盪原本是美股的 {t['raw']} 倍，換算後仍有 {t['adj']} 倍。</p>"

    title = f"{month.year} 年 {month.month} 月"
    css = f"""@page{{size:A4;margin:0}}*{{box-sizing:border-box}}body{{margin:0;color:{INK};font:11pt/1.7 "FP TC","Noto Sans CJK TC","Noto Sans TC","PingFang TC",sans-serif;-webkit-print-color-adjust:exact}}
.p{{width:210mm;height:297mm;padding:0 15mm;position:relative;break-after:page;overflow:hidden}}.p:last-child{{break-after:auto}}
.hd{{background:{RED};margin:0 -15mm;padding:13mm 15mm 9mm}}.hd small{{font-size:10.5pt;font-weight:500}}h1{{font-size:25pt;line-height:1.25;margin:3mm 0 0;font-weight:900}}
.rh{{padding:11mm 0 0;font-size:9.5pt;color:{MUTE};display:flex;justify-content:space-between}}
h2{{font-size:15pt;line-height:1.3;margin:7mm 0 2.5mm;font-weight:900}}p{{margin:0 0 2mm}}ol{{margin:0;padding-left:6mm}}li{{margin:0 0 3mm}}
table{{width:100%;border-collapse:collapse;font-size:10.5pt}}th{{font-size:9pt;color:{MUTE};text-align:left;padding:1.2mm 1.5mm;border-bottom:1.5px solid {INK}}}td{{padding:2.3mm 1.5mm;border-top:1px solid {LINE}}}
.n{{text-align:right;white-space:nowrap;font-variant-numeric:tabular-nums}}td small{{color:{MUTE};font-size:9pt;margin-left:2.5mm}}.hot{{color:#b3261e;font-weight:700}}
.g td{{padding:.8mm 1.5mm;font-size:9.5pt}}svg{{display:block;width:100%}}svg text{{font-size:11px;fill:{MUTE}}}svg .halo{{fill:#b3261e;stroke:#fff;stroke-width:4px;paint-order:stroke}}svg .lab{{fill:{INK};font-weight:700}}
.k td{{padding:1.35mm 1.5mm}}.s h2{{margin-top:4.5mm}}.s li{{margin-bottom:1.6mm}}.s .k td{{padding:1mm 1.5mm}}.s .hd{{padding:10mm 15mm 7mm}}.s .box{{margin-top:3mm;padding:3mm 5mm}}.s h1{{font-size:23pt}}.two{{display:grid;grid-template-columns:1fr 1fr;gap:8mm}}.two h3{{font-size:11.5pt;margin:0 0 1mm}}
.box{{background:{SOFT};padding:4mm 5mm;margin-top:4mm}}.box ul{{margin:1mm 0 0;padding-left:5mm}}.box li{{margin:0 0 1mm}}
.rg{{position:relative;height:3mm;background:{SOFT};min-width:44mm}}.rg i{{position:absolute;top:0;bottom:0}}.rg u{{position:absolute;left:50%;top:-1mm;bottom:-1mm;width:1px;background:{MUTE}}}.rg b{{position:absolute;top:.5mm;width:2mm;height:2mm;margin-left:-1mm;border-radius:50%;background:{INK}}}
.cap{{font-size:9pt;color:{MUTE};margin:1mm 0 0}}.ft{{position:absolute;left:15mm;right:15mm;bottom:8mm;font-size:8.5pt;color:{MUTE};display:flex;justify-content:space-between;border-top:1px solid {LINE};padding-top:2mm}}"""
    foot = lambda n: f'<div class="ft"><span>資料：Yahoo Finance 指數收盤價，截至 {data_date:%Y-%m-%d}。僅供參考，不是投資建議。</span><span>{n} / 3</span></div>'
    rh = f'<div class="rh"><span>恐懼面板{"加刊" if sp else "月報"}</span><span>{sp["date"] if sp else title}</span></div>'
    doc = f"""<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><title>恐懼面板月報 {title}</title><style>{css}</style><body>
<div class="p"><div class="hd"><small>恐懼面板月報　{title}　台股與美股</small><h1>{head}</h1></div>
<h2>三個看法</h2><ol>{views}</ol>
<h2>關鍵數字</h2><table><thead><tr><th></th><th class="n">台股</th><th class="n">美股</th></tr></thead><tbody>{key}</tbody></table>
<p class="cap">小字是換算後的指數點位。日數都是交易日。等風險部位：美股放 100 元時，震盪比較接近的金額。</p>
<div class="box"><b>什麼情況會改變看法</b><ul>{''.join(f'<li>{t}</li>' for t in trig)}</ul></div>{foot(1)}</div>
<div class="p">{rh}<h2>回顧：這個月發生什麼事</h2>{rv(tw, F['TW'])}{rv(us, F['US'])}{glob}
{dd_svg}<p class="cap">近一年距高點的跌幅。紅色虛線是壓力區門檻 −10%。</p>
<h2>展望：接下來的範圍</h2><div class="two"><div><h3>台股</h3>{fan_chart(px['TW'], tw)}</div><div><h3>美股</h3>{fan_chart(px['US'], us)}</div></div>
<p class="cap">黑線是近 90 個交易日的收盤價，右邊不照時間比例。短橫線：20 日內有一成機率跌得更低。紅柱：60 日後有八成機率落在這裡，圓點是中位數。中位數不是目標價。</p>{foot(2)}</div>
<div class="p">{rh}<h2>全球對照：風險在哪裡</h2><table class="g"><thead><tr><th>市場</th><th class="n">距高點</th><th class="n">本月</th><th class="n">20 日再跌（一成機率）</th><th>60 日後範圍（−40% 到 +40%）</th><th></th><th class="n">等風險部位</th></tr></thead><tbody>{gt}</tbody></table>
<h2>對答案：60 個交易日前的範圍準不準</h2>{ans or '<p>目前沒有資料。</p>'}
<div class="box"><b>使用限制</b><ul><li>模型只在壓力日（距一年高點跌 10% 以上）驗證過。其他時候僅供參考。</li><li>模型描述範圍，不判斷底部，也不是買賣訊號。</li><li>對答案是回放，模型設計時看過這段歷史，成績會偏好。</li></ul></div>{foot(3)}</div></body></html>"""

    if sp:
        doc = f"""<!doctype html><html lang="zh-Hant"><meta charset="utf-8"><title>恐懼面板加刊 {sp['date']}</title><style>{css}</style><body>
<div class="p s"><div class="hd"><small>恐懼面板加刊　{sp['date']}　台股與美股</small><h1>{sp['title']}</h1></div>
<h2>為什麼出這份加刊</h2>{sp['why']}
<h2>三個看法</h2><ol>{views}</ol>
<h2>關鍵數字</h2><table class="k"><thead><tr><th></th><th class="n">台股</th><th class="n">美股</th></tr></thead><tbody>{key}</tbody></table>
<p class="cap">小字是換算後的指數點位。日數都是交易日。等風險部位：美股放 100 元時，震盪比較接近的金額。</p>
<div class="box"><b>什麼情況會改變看法</b><ul>{''.join(f'<li>{t}</li>' for t in trig)}</ul></div>{foot(1)}</div>
<div class="p">{rh}<h2>回顧：以前發生同樣的事，後來怎麼走</h2>{sp['hist']}
<h2>展望：接下來的範圍</h2><div class="two"><div><h3>台股</h3>{fan_chart(px['TW'], tw)}</div><div><h3>美股</h3>{fan_chart(px['US'], us)}</div></div>
<p class="cap">黑線是近 90 個交易日的收盤價，右邊不照時間比例。短橫線：20 日內有一成機率跌得更低。紅柱：60 日後有八成機率落在這裡，圓點是中位數。中位數不是目標價。</p><div class="box"><b>使用限制</b><ul><li>模型描述範圍，不判斷底部，也不是買賣訊號。</li><li>歷史次數很少，只能當參考，不能當預測。</li></ul></div>{foot(2)}</div>
<div class="p">{rh}<h2>全球對照：風險在哪裡</h2><table class="g"><thead><tr><th>市場</th><th class="n">距高點</th><th class="n">本月</th><th class="n">20 日再跌（一成機率）</th><th>60 日後範圍（−40% 到 +40%）</th><th></th><th class="n">等風險部位</th></tr></thead><tbody>{gt}</tbody></table>
<h2>近一年距高點的跌幅</h2>{dd_svg}<p class="cap">紅色虛線是壓力區門檻 −10%。</p>{foot(3)}</div></body></html>"""

    out = B.ROOT / "reports" / (f"special-{sp['date']}.pdf" if sp else f"fear-{month}.pdf")
    print_pdf(doc, out)
    if sp:
        return f"reports/{out.name}"
    idx = B.DATA / "reports.json"
    old = json.loads(idx.read_text()) if idx.exists() else {}
    new = [{"month": str(month), "file": f"reports/{out.name}", "dataDate": str(data_date.date()), "headline": head}]
    old["reports"] = sorted(new + [r for r in old.get("reports", []) if r["month"] != str(month)], key=lambda r: r["month"], reverse=True)
    idx.write_text(json.dumps(old, ensure_ascii=False, indent=1))
    print("月報", out.name, "｜", head)


if __name__ == "__main__":
    main()
