"""修復某一天的紀錄：python3 repairs/fix.py 2026-12-23

用補齊後的收盤價重算過的結果，取代 predictions.csv、index.json 裡那一天的紀錄；
latest.json 還停在那一天時也一起換掉。只用標準函式庫，重複執行也安全。
只修 2027-01-01 開始計算成績之前的日子；之後的預測一律不改，只加註記。
"""
import csv
import json
import sys
from pathlib import Path

root = Path(__file__).resolve().parent.parent
day = sys.argv[1]
if day >= "2027-01-01":
    sys.exit("成績已經開始計算，不能改過去的預測")
fix = json.loads((root / "repairs" / f"{day}.json").read_text())
f = root / "data" / "predictions.csv"
with f.open(newline="") as h:
    r = csv.DictReader(h)
    cols, rows = list(r.fieldnames), list(r)
if "gap" not in cols:
    cols.append("gap")
old = {x["market"]: x for x in rows if x["date"] == day}
keep = [x for x in rows if x["date"] != day]
out = sorted(keep + fix["predictions"], key=lambda x: (x["date"], x["market"]))
with f.open("w", newline="") as h:
    w = csv.DictWriter(h, cols, restval="", extrasaction="ignore", lineterminator="\n")
    w.writeheader()
    w.writerows(out)
tw = next(x for x in fix["predictions"] if x["market"] == "TW")
print(f"預測：換掉 {len(old)} 筆，台股一成數字 {old['TW']['q10']} → {tw['q10']}")
f = root / "data" / "index.json"
d = json.loads(f.read_text())
n = 0
for i, x in enumerate(d["days"]):
    if x["date"] == day:
        d["days"][i], n = fix["index"], n + 1
f.write_text(json.dumps(d, ensure_ascii=False, indent=1))
print(f"索引：換掉 {n} 天")
f = root / "data" / "latest.json"
if json.loads(f.read_text())["meta"]["dataDate"] == day:
    f.write_text(json.dumps(fix["latest"], ensure_ascii=False, indent=1))
    print("面板：換成正確數字")
else:
    print("面板：已經是更新的日期，不用換")
