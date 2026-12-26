# -*- coding: utf-8 -*-
import argparse
import html
import json
import os
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "..", "assets", "template.html")

LOCKED = [
    "RANGE", "TYPE", "S1", "S2", "S3", "S4", "S5", "TOTAL",
    "D1", "D2", "D3", "D4", "D5", "hours",
    "L1", "L2", "L3", "LNOTE",
]
BANNED = ["只是", "但是", "不過", "從沒", "卻"]
HEADLINE_MAX = 45


def esc(v) -> str:
    return html.escape(str(v), quote=False)


def stop(msg: str) -> None:
    print(msg)
    sys.exit(1)


def check(data: dict, plain: list[str], rich: list[str]) -> None:
    empty = [k for k in plain + rich if str(data.get(k, "")).strip() == ""]
    if empty:
        stop("這些欄位還沒填：" + ", ".join(empty))
    facts = data.get("facts")
    if not isinstance(facts, list) or len(facts) != 4:
        stop("facts 要剛好四筆")
    for i, f in enumerate(facts, 1):
        for k in ("num", "unit", "title", "sub"):
            if str(f.get(k, "")).strip() == "":
                stop("facts 第 %d 筆少了 %s" % (i, k))
    lock = data.get("_lock")
    if isinstance(lock, dict):
        changed = [k for k in LOCKED if k in lock and data.get(k) != lock[k]]
        if changed:
            stop("這些數字和 stats.py 算的不一樣：" + ", ".join(changed) + "。請重新執行 stats.py，不要手改數字。")
    head = re.sub(r"<[^>]+>", "", str(data["HEADLINE"])).strip()
    count = len(re.sub(r"\s", "", head))
    if count > HEADLINE_MAX:
        stop("HEADLINE 現在 %d 字（不算空格），要在 %d 字以內。" % (count, HEADLINE_MAX))
    hit = [w for w in BANNED if w in head]
    if hit:
        stop("HEADLINE 要是純肯定句，不能出現：" + "、".join(hit))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("report_json")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    report_path = os.path.abspath(args.report_json)
    out_path = os.path.abspath(args.out) if args.out else os.path.join(os.path.dirname(report_path), "agy-健檢報告.html")

    with open(report_path, encoding="utf-8") as fh:
        data = json.load(fh)
    with open(TEMPLATE, encoding="utf-8") as fh:
        tpl = fh.read()

    hours = data.get("hours")
    if not isinstance(hours, list) or len(hours) != 24:
        stop("hours 要有 24 個整數（0 點到 23 點）")
    mx = max(hours) or 1
    top3 = sorted(range(24), key=lambda h: -hours[h])[:3]
    bars, axis = [], []
    for h, n in enumerate(hours):
        pct = max(1, round(n / mx * 100, 1)) if n else 0
        cls = " top" if h in top3 and n else ""
        bars.append(f'<div class="bar{cls}"><b>{n}</b><i style="height:{pct}%"></i></div>')
        axis.append(f'<span class="{"top" if h in top3 and n else ""}">{h}</span>')
    fill = {"BARS": "".join(bars), "AXIS": "".join(axis)}

    plain = [
        "NAME", "EXAM_NO", "RANGE", "TYPE", "S1", "S2", "S3", "S4", "S5", "TOTAL",
        "D1", "D2", "D3", "D4", "D5", "L1", "L2", "L3", "LNOTE", "CHART_NOTE", "VERSION",
        "T1H", "T2H", "T3H",
    ]
    rich = ["HEADLINE", "SUBLINE", "T1P", "T2P", "T3P"]
    check(data, plain, rich)

    for k in plain:
        fill[k] = esc(data[k]).replace("\n", "<br>")
    for k in rich:
        v = esc(data[k])
        fill[k] = v.replace("&lt;b&gt;", "<b>").replace("&lt;/b&gt;", "</b>")
    for i in range(1, 5):
        f = data["facts"][i - 1]
        fill[f"F{i}N"] = esc(f["num"])
        fill[f"F{i}U"] = esc(f["unit"])
        fill[f"F{i}T"] = esc(f["title"])
        fill[f"F{i}S"] = esc(f["sub"])
        fill[f"F{i}C"] = " red" if f.get("red") else ""

    out = tpl
    for k, v in fill.items():
        out = out.replace("{{" + k + "}}", v)
    left = re.findall(r"\{\{(\w+)\}\}", out)
    if left:
        stop("還有沒填到的欄位：" + ", ".join(sorted(set(left))))

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(out)
    print("已產出：" + out_path)


if __name__ == "__main__":
    main()
