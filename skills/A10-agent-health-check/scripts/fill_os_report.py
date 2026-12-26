# -*- coding: utf-8 -*-
import argparse
import html
import json
import math
import os
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "..", "assets", "template2.html")
RING_CIRC = round(2 * math.pi * 54, 2)
HEADLINE_MAX = 45

REQUIRED_TEXT = ["HOST", "OS_INFO", "OS_SHORT", "EXAM_NO", "VERSION", "STATUS_STAMP", "HEADLINE", "SUBLINE"]
STATUS_CLASS = {
    "正常": ("pill-ok", "#1f6f50"),
    "注意": ("pill-info", "#176b87"),
    "警告": ("pill-warn", "#b45309"),
    "危險": ("pill-high", "#c43a30"),
}


def esc(v) -> str:
    return html.escape(str(v), quote=False)


def esc_attr(v) -> str:
    return html.escape(str(v), quote=True)


def esc_rich(v) -> str:
    return esc(v).replace("&lt;b&gt;", "<b>").replace("&lt;/b&gt;", "</b>")


def stop(msg: str) -> None:
    print(msg)
    sys.exit(1)


def normalize_risk(raw: str) -> tuple[str, str, str]:
    txt = str(raw or "").strip()
    if txt in ("高", "高風險", "high"):
        return "high", "高風險", "pill-high"
    if txt in ("中", "中風險", "med", "medium"):
        return "med", "中風險", "pill-warn"
    if txt in ("低", "低風險", "low"):
        return "low", "低風險", "pill-ok"
    stop("culprits.risk 必須是 高風險／中風險／低風險，收到：" + txt)


def validate(data: dict) -> int:
    empty = [k for k in REQUIRED_TEXT if str(data.get(k, "")).strip() == ""]
    if empty:
        stop("這些欄位還沒填：" + ", ".join(empty))

    score = data.get("SCORE")
    if isinstance(score, bool) or not isinstance(score, int) or not (0 <= score <= 100):
        stop("SCORE 必須是 0 到 100 的整數")

    head = re.sub(r"<[^>]+>", "", str(data["HEADLINE"])).strip()
    if len(re.sub(r"\s", "", head)) > HEADLINE_MAX:
        stop("HEADLINE 不可超過 %d 字（不算空格）" % HEADLINE_MAX)

    layers = data.get("layers")
    if not isinstance(layers, list) or len(layers) != 5:
        stop("layers 必須剛好 5 筆（對應 5 層體檢）")
    layer_sum = 0
    for i, item in enumerate(layers, 1):
        if not isinstance(item, dict):
            stop("layers 第 %d 筆格式錯誤" % i)
        for k in ("name", "status", "metric", "note"):
            if str(item.get(k, "")).strip() == "":
                stop("layers 第 %d 筆少了 %s" % (i, k))
        ls = item.get("score")
        if isinstance(ls, bool) or not isinstance(ls, int) or not (0 <= ls <= 20):
            stop("layers 第 %d 筆 score 必須是 0 到 20 的整數" % i)
        if str(item["status"]).strip() not in STATUS_CLASS:
            stop("layers 第 %d 筆 status 必須是 正常／注意／警告／危險" % i)
        layer_sum += ls
    if layer_sum != score:
        stop("SCORE（%d）與 5 層分數加總（%d）不一致" % (score, layer_sum))

    culprits = data.get("culprits")
    if not isinstance(culprits, list) or not (1 <= len(culprits) <= 5):
        stop("culprits 必須有 1 到 5 筆")
    for i, c in enumerate(culprits, 1):
        if not isinstance(c, dict):
            stop("culprits 第 %d 筆格式錯誤" % i)
        for k in ("name", "usage", "reason", "risk"):
            if str(c.get(k, "")).strip() == "":
                stop("culprits 第 %d 筆少了 %s" % (i, k))
        normalize_risk(c["risk"])

    fixes = data.get("fixes")
    if not isinstance(fixes, list) or len(fixes) != 3:
        stop("fixes 必須剛好 3 筆（3 個見效最快止血步驟）")
    for i, fx in enumerate(fixes, 1):
        if not isinstance(fx, dict):
            stop("fixes 第 %d 筆格式錯誤" % i)
        for k in ("title", "desc", "stop_cmd", "restore_cmd"):
            if str(fx.get(k, "")).strip() == "":
                stop("fixes 第 %d 筆少了 %s（止血指令必須同時提供停用與還原）" % (i, k))

    return score


def render_layers(layers: list[dict]) -> str:
    parts = []
    for item in layers:
        pill_cls, bar_color = STATUS_CLASS[str(item["status"]).strip()]
        pct = max(4, round(item["score"] / 20.0 * 100, 1)) if item["score"] > 0 else 0
        parts.append(
            f'<article class="layer-card">'
            f'<div class="layer-top"><span class="layer-name">{esc(item["name"])}</span>'
            f'<span class="pill {pill_cls}">{esc(item["status"])}</span></div>'
            f'<div class="layer-score" style="color:{bar_color}">{item["score"]}<b>/20</b></div>'
            f'<div class="meter"><i style="width:{pct}%;background:{bar_color}"></i></div>'
            f'<div class="layer-metric">{esc(item["metric"])}</div>'
            f'<p class="layer-note">{esc(item["note"])}</p>'
            f'</article>'
        )
    return "".join(parts)


def render_culprits(culprits: list[dict]) -> str:
    rows = []
    for idx, c in enumerate(culprits, 1):
        risk_key, risk_label, pill_cls = normalize_risk(c["risk"])
        rows.append(
            f'<tr data-rank="{idx}" data-risk="{risk_key}">'
            f'<td class="rank-num">#{idx}</td>'
            f'<td class="proc-name">{esc(c["name"])}</td>'
            f'<td class="usage-col">{esc(c["usage"])}</td>'
            f'<td>{esc(c["reason"])}</td>'
            f'<td><span class="pill {pill_cls}">{risk_label}</span></td>'
            f'</tr>'
        )
    return "".join(rows)


def render_fixes(fixes: list[dict]) -> str:
    cards = []
    for idx, fx in enumerate(fixes, 1):
        stop_cmd = str(fx["stop_cmd"])
        restore_cmd = str(fx["restore_cmd"])
        cards.append(
            f'<article class="tip">'
            f'<div class="no">0{idx}</div>'
            f'<h4>{esc(fx["title"])}</h4>'
            f'<p class="desc">{esc_rich(fx["desc"])}</p>'
            f'<div class="cmd-group">'
            f'<div class="cmd-block cmd-stop">'
            f'<div class="cmd-bar"><span>停用指令（止血）</span>'
            f'<button type="button" class="copy-btn" data-cmd="{esc_attr(stop_cmd)}">複製</button></div>'
            f'<code class="cmd-code">{esc(stop_cmd)}</code>'
            f'</div>'
            f'<div class="cmd-block cmd-restore">'
            f'<div class="cmd-bar"><span>還原指令（復原）</span>'
            f'<button type="button" class="copy-btn" data-cmd="{esc_attr(restore_cmd)}">複製</button></div>'
            f'<code class="cmd-code">{esc(restore_cmd)}</code>'
            f'</div>'
            f'</div>'
            f'</article>'
        )
    return "".join(cards)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("os_report_json")
    parser.add_argument("--out", default="")
    args = parser.parse_args()

    report_path = os.path.abspath(args.os_report_json)
    out_path = os.path.abspath(args.out) if args.out else os.path.join(os.path.dirname(report_path), "OS-健檢報告.html")

    with open(report_path, encoding="utf-8") as fh:
        data = json.load(fh)
    with open(TEMPLATE, encoding="utf-8") as fh:
        tpl = fh.read()

    score = validate(data)
    score_color = "#1f6f50" if score >= 80 else "#b45309" if score >= 60 else "#c43a30"
    ring_offset = round(RING_CIRC * (1 - score / 100.0), 2)

    fill = {
        "HOST": esc(data["HOST"]),
        "OS_INFO": esc(data["OS_INFO"]),
        "OS_SHORT": esc(data["OS_SHORT"]),
        "EXAM_NO": esc(data["EXAM_NO"]),
        "VERSION": esc(data["VERSION"]),
        "SCORE": str(score),
        "SCORE_COLOR": score_color,
        "RING_OFFSET": str(ring_offset),
        "STATUS_STAMP": esc(data["STATUS_STAMP"]),
        "HEADLINE": esc(data["HEADLINE"]),
        "SUBLINE": esc_rich(data["SUBLINE"]),
        "LAYER_CARDS": render_layers(data["layers"]),
        "CULPRIT_ROWS": render_culprits(data["culprits"]),
        "FIX_CARDS": render_fixes(data["fixes"]),
    }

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
