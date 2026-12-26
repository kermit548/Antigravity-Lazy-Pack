# -*- coding: utf-8 -*-
import argparse
import getpass
import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

VERSION = "2026.12"
WINDOW_DAYS = 30
TZ = timezone(timedelta(hours=8))
NIGHT_HOURS = (0, 1, 2, 3, 4)
HEAVY = 500000
MEDIUM = 200000
LONG_SESSION = 30
IDLE_SECONDS = 3600
RECOPY_MIN = 10000
LEAK_HIGH_COUNT = 10
LEAK_HIGH_SHARE = 30
SHORT_DATA_DAYS = 25
SELF_MARKER = "A10-agent-health-check"
SELF_WINDOW_SECONDS = 300

USER_REQ_RE = re.compile(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", re.S)
CMD_RE = re.compile(r"^/(compact|clear)(?:\s|$)", re.I)
UUID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)


def default_agy_dir() -> str:
    return os.environ.get("AGY_DATA_DIR") or os.path.join(os.path.expanduser("~"), ".gemini", "antigravity")


def parse_ts(s):
    if not isinstance(s, str):
        return None
    m = re.match(r"(\d{4})-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)", s)
    if not m:
        return None
    try:
        dt = datetime(*[int(x) for x in m.groups()], tzinfo=timezone.utc)
    except ValueError:
        return None
    tail = s[m.end():]
    off = re.search(r"([+-])(\d\d):?(\d\d)$", tail)
    if off:
        delta = timedelta(hours=int(off.group(2)), minutes=int(off.group(3)))
        dt = dt - delta if off.group(1) == "+" else dt + delta
    return dt.astimezone(TZ)


def number(v) -> int:
    return int(v) if isinstance(v, (int, float)) else 0


def copy_reason(prev, model: str, ts, inp: int, read: int) -> str:
    if prev is None or inp < RECOPY_MIN or inp <= read:
        return ""
    if model and prev[0] and model != prev[0]:
        return "switch"
    if (ts - prev[1]).total_seconds() > IDLE_SECONDS:
        return "idle"
    return ""


def load_db_metadata(agy_dir: str):
    db_subagents = set()
    db_workspaces = {}
    db_path = os.path.join(agy_dir, "conversation_summaries.db")
    if not os.path.isfile(db_path):
        return db_subagents, db_workspaces
    try:
        uri = Path(db_path).resolve().as_uri() + "?mode=ro"
        con = sqlite3.connect(uri, uri=True, timeout=3.0)
        try:
            cur = con.execute(
                "SELECT conversation_id, parent_conversation_id, nesting_depth, agent_name, workspace_uris "
                "FROM conversation_summaries"
            )
            for cid, parent_id, depth, agent_name, ws in cur.fetchall():
                cid_norm = str(cid or "").strip().lower()
                if not cid_norm:
                    continue
                if (depth and int(depth) > 0) or str(parent_id or "").strip() or str(agent_name or "").strip():
                    db_subagents.add(cid_norm)
                if ws:
                    db_workspaces[cid_norm] = str(ws)
        finally:
            con.close()
    except sqlite3.Error:
        return set(), {}
    return db_subagents, db_workspaces


def read_session(path: str, cid_norm: str):
    s = {
        "id": cid_norm,
        "msgs": [],
        "commands": [],
        "assistants": [],
        "checkpoints": [],
        "copies": [],
        "model_switches": 0,
        "last_user_text": "",
        "last_user_ts": None,
        "discovered_subagents": set(),
    }
    prev = None
    pending_manual_compact = False
    try:
        fh = open(path, encoding="utf-8", errors="replace")
    except OSError:
        return None
    with fh:
        for line in fh:
            line = line.strip()
            if not line or line[0] != "{":
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if not isinstance(e, dict):
                continue
            kind = e.get("type")
            ts = parse_ts(e.get("created_at"))
            if kind == "GENERIC":
                content = str(e.get("content") or "")
                if "conversationId" in content:
                    for found in UUID_RE.findall(content):
                        f_norm = found.lower()
                        if f_norm != cid_norm:
                            s["discovered_subagents"].add(f_norm)
                continue
            if ts is None:
                continue
            if kind == "USER_INPUT":
                if e.get("source") != "USER_EXPLICIT":
                    continue
                content = str(e.get("content") or "")
                if "<USER_SETTINGS_CHANGE>" in content and "Model Selection" in content:
                    s["model_switches"] += 1
                m_req = USER_REQ_RE.search(content)
                req = (m_req.group(1) if m_req else content).strip()
                s["last_user_text"] = req
                s["last_user_ts"] = ts
                m_cmd = CMD_RE.match(req)
                if m_cmd:
                    cmd = m_cmd.group(1).lower()
                    s["commands"].append((ts, cmd))
                    if cmd == "compact":
                        pending_manual_compact = True
                elif req or e.get("media"):
                    s["msgs"].append(ts)
                    pending_manual_compact = False
            elif kind == "CHECKPOINT":
                # 重設 prev 以避免壓縮後的第一次高 input_tokens 被誤判為換模型或閒置漏水
                prev = None
                s["checkpoints"].append((ts, "manual" if pending_manual_compact else "auto"))
                pending_manual_compact = False
            elif kind == "PLANNER_RESPONSE":
                inp = number(e.get("input_tokens"))
                cr = number(e.get("cache_read_tokens"))
                total = inp + cr
                if total > 0:
                    model = str(e.get("model") or "")
                    s["assistants"].append((ts, total))
                    s["copies"].append((ts, inp, copy_reason(prev, model, ts, inp, cr)))
                    prev = (model, ts)
    s["msgs"].sort()
    return s


def collect(agy_dir: str, exclude_ids: set[str], now: datetime):
    brain = os.path.join(agy_dir, "brain")
    db_subagents, db_workspaces = load_db_metadata(agy_dir)
    raw_sessions = []
    discovered_subagents = set()
    for entry in sorted(os.listdir(brain)):
        tpath = os.path.join(brain, entry, ".system_generated", "logs", "transcript.jsonl")
        if not os.path.isfile(tpath):
            continue
        cid_norm = entry.lower()
        s = read_session(tpath, cid_norm)
        if not s:
            continue
        discovered_subagents.update(s["discovered_subagents"])
        s["workspace"] = db_workspaces.get(cid_norm, "")
        raw_sessions.append(s)

    excluded = db_subagents | discovered_subagents | exclude_ids
    kept = []
    for s in raw_sessions:
        if s["id"] in excluded:
            continue
        last_ts = s["last_user_ts"]
        if (
            last_ts is not None
            and SELF_MARKER in s["last_user_text"]
            and 0 <= (now - last_ts).total_seconds() <= SELF_WINDOW_SECONDS
        ):
            continue
        kept.append(s)
    return kept


def median(values):
    v = sorted(values)
    n = len(v)
    if not n:
        return 0
    return v[n // 2] if n % 2 else (v[n // 2 - 1] + v[n // 2]) / 2.0


def fmt(x) -> str:
    return str(int(x)) if float(x) == int(x) else ("%.1f" % x)


def wan(tokens: int) -> str:
    return str(int(round(tokens / 10000.0)))


def workspace_set(sessions) -> int:
    seen = set()
    for s in sessions:
        raw = s.get("workspace") or ""
        if not raw:
            continue
        try:
            items = json.loads(raw)
            if isinstance(items, list):
                for item in items:
                    if item:
                        seen.add(str(item))
                continue
        except ValueError:
            pass
        seen.add(raw)
    return len(seen)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--agy-dir", default=default_agy_dir())
    parser.add_argument("--out-dir", default=os.path.join(os.getcwd(), "output", "agent-health-check"))
    parser.add_argument("--exclude-id", action="append", default=[])
    parser.add_argument("--now", default="")
    args = parser.parse_args()

    agy_dir = args.agy_dir
    brain = os.path.join(agy_dir, "brain")
    if not os.path.isdir(brain):
        print("找不到 AntiGravity 的對話紀錄資料夾：" + brain)
        sys.exit(1)

    if args.now:
        now = parse_ts(args.now)
        if now is None:
            print("無法解析 --now 時間格式：" + args.now)
            sys.exit(1)
    else:
        now = datetime.now(TZ)

    today = now.date()
    start = datetime(today.year, today.month, today.day, tzinfo=TZ) - timedelta(days=WINDOW_DAYS - 1)
    exclude_ids = {cid.strip().lower() for cid in args.exclude_id if cid.strip()}

    sessions = collect(agy_dir, exclude_ids, now)
    active = []
    for s in sessions:
        s["in_window"] = [t for t in s["msgs"] if start <= t <= now]
        if s["in_window"]:
            active.append(s)
    if not active:
        print("最近 %d 天沒有找到任何你送出的訊息，沒辦法鑑定。" % WINDOW_DAYS)
        sys.exit(1)

    lengths = [len(s["msgs"]) for s in active]
    med = median(lengths)
    longest = max(lengths)
    single = sum(1 for n in lengths if n == 1)
    top = sorted(active, key=lambda s: (-len(s["msgs"]), s["id"]))[:3]
    top_sessions = [{"messages": len(s["msgs"]), "date": s["msgs"][0].strftime("%m/%d")} for s in top]

    ends = [s["assistants"][-1][1] if s["assistants"] else 0 for s in active]
    heavy = sum(1 for v in ends if v > HEAVY)
    medium = sum(1 for v in ends if v > MEDIUM)
    heavy_ratio = heavy / float(len(active))

    cmd = {"compact": 0, "clear": 0}
    compact_manual = 0
    model_switches = 0
    for s in sessions:
        typed = 0
        for ts, name in s["commands"]:
            if start <= ts <= now:
                if name in cmd:
                    cmd[name] += 1
                if name == "compact":
                    typed += 1
        marked = sum(1 for ts, t in s["checkpoints"] if t == "manual" and start <= ts <= now)
        compact_manual += max(typed, marked)
        if s in active:
            model_switches += s["model_switches"]
    tidy = compact_manual + cmd["clear"]

    auto_sessions = auto_times = 0
    for s in active:
        n = sum(1 for ts, t in s["checkpoints"] if t == "auto" and start <= ts <= now)
        if n:
            auto_sessions += 1
            auto_times += n

    copies = [c for s in active for c in s["copies"] if start <= c[0] <= now]
    written = sum(c[1] for c in copies)
    switches = [c[1] for c in copies if c[2] == "switch"]
    idles = [c[1] for c in copies if c[2] == "idle"]
    share = int(round(100.0 * (sum(switches) + sum(idles)) / written)) if written else 0
    if len(switches) + len(idles) == 0:
        leak, leak_note = "", "這 %d 天沒有漏，繼續保持"
    elif max(len(switches), len(idles)) < LEAK_HIGH_COUNT and share < LEAK_HIGH_SHARE:
        leak, leak_note = "", "漏得不多，維持現在的習慣就好"
    elif sum(switches) >= sum(idles):
        leak, leak_note = "換模型", "先改這個：一場對話從頭到尾用同一個模型"
    else:
        leak, leak_note = "放太久", "先改這個：離開超過 1 小時前，先收尾"

    stamps = [t for s in active for t in s["in_window"]]
    hours = [0] * 24
    for t in stamps:
        hours[t.hour] += 1
    total_msgs = len(stamps)
    night = sum(hours[h] for h in NIGHT_HOURS)
    night_ratio = night / float(total_msgs)
    days = len(set(t.date() for t in stamps))
    span = (today - min(stamps).date()).days + 1
    span = WINDOW_DAYS if span >= SHORT_DATA_DAYS else span

    s1 = 20 if med <= 3 else 14 if med <= 10 else 8 if med <= 20 else 3
    s2 = 20 if heavy == 0 else 15 if heavy_ratio < 0.05 else 10 if heavy_ratio <= 0.15 else 4
    s3 = 20 if tidy >= 5 else 12 if tidy >= 1 else 4
    s4 = 20 if night_ratio < 0.10 else 13 if night_ratio < 0.25 else 7 if night_ratio <= 0.40 else 3
    s5 = 20 if days >= 20 else 14 if days >= 10 else 8 if days >= 4 else 3
    total = s1 + s2 + s3 + s4 + s5

    if total >= 80:
        kind = "全勤模範型"
    elif s1 >= 15 and s2 >= 15:
        kind = "一事一場型"
    elif s3 <= 4 and s2 <= 10 and longest > LONG_SESSION:
        kind = "馬拉松囤積型"
    elif s4 <= 7 and longest > LONG_SESSION:
        kind = "夜貓衝刺型"
    elif s5 <= 8:
        kind = "偶爾路過型"
    else:
        kind = "穩紮穩打型"

    try:
        name = getpass.getuser() or "你"
    except Exception:
        name = "你"
    night_pct = int(round(night_ratio * 100))
    top_hours = sorted(range(24), key=lambda h: (-hours[h], h))[:3]

    report = {
        "NAME": name,
        "EXAM_NO": today.strftime("%Y%m%d"),
        "RANGE": "最近 %d 天・%d 場對話" % (span, len(active)),
        "HEADLINE": "",
        "SUBLINE": "",
        "TYPE": kind,
        "S1": s1,
        "S2": s2,
        "S3": s3,
        "S4": s4,
        "S5": s5,
        "TOTAL": total,
        "D1": "中位數 %s 則" % fmt(med),
        "D2": "%d 場超過 50 萬" % heavy,
        "D3": "主動整理 %d 次" % tidy,
        "D4": "0 到 5 點佔 %d%%" % night_pct,
        "D5": "%d 天裡用了 %d 天" % (span, days),
        "hours": hours,
        "L1": len(switches),
        "L2": len(idles),
        "L3": share,
        "LNOTE": leak_note % span if "%d" in leak_note else leak_note,
        "CHART_NOTE": "",
        "facts": [],
        "T1H": "",
        "T1P": "",
        "T2H": "",
        "T2P": "",
        "T3H": "",
        "T3P": "",
        "VERSION": VERSION,
        "_stats": {
            "說明": "這一區是寫文字用的參考數字，成績單不會直接印出來。",
            "區間": "%s 到 %s（台北時間）" % (start.strftime("%Y-%m-%d"), today.strftime("%Y-%m-%d")),
            "紀錄跨度天數": span,
            "場數": len(active),
            "專案工作區數": workspace_set(active),
            "訊息總數": total_msgs,
            "每場訊息數中位數": med,
            "只講一句的場數": single,
            "只講一句的佔比百分比": int(round(single * 100.0 / len(active))),
            "最長一場訊息數": longest,
            "訊息最多的前三場": top_sessions,
            "收尾記憶超過50萬的場數": heavy,
            "收尾記憶超過20萬的場數": medium,
            "收尾記憶最高值": max(ends),
            "收尾記憶最高值_萬": wan(max(ends)),
            "自動壓縮場數": auto_sessions,
            "自動壓縮次數": auto_times,
            "主動compact次數": compact_manual,
            "主動clear次數": cmd["clear"],
            "手動切換模型次數": model_switches,
            "換模型後整份重抄次數": len(switches),
            "放超過1小時整份重抄次數": len(idles),
            "兩者占重抄與新增總量的百分比": share,
            "額度提醒": leak,
            "有使用的天數": days,
            "深夜訊息數": night,
            "深夜訊息佔比百分比": night_pct,
            "訊息最多的三個小時": top_hours,
        },
    }
    n = float(len(active))
    report["_stats"]["facts候選"] = [
        {"num": str(single), "unit": "場", "是什麼": "只講一句就結束的對話", "red": False},
        {"num": str(heavy), "unit": "場", "是什麼": "收尾記憶超過 50 萬（超重）", "red": heavy > 0},
        {"num": str(medium), "unit": "場", "是什麼": "收尾記憶超過 20 萬（偏重，回應變慢也比較吃用量）", "red": medium / n >= 0.25},
        {"num": str(auto_sessions), "unit": "場", "是什麼": "做到被系統自動壓縮，共 %d 次" % auto_times, "red": auto_sessions > 0},
        {"num": str(longest), "unit": "則", "是什麼": "最長一場的訊息數", "red": False},
        {"num": str(days), "unit": "天", "是什麼": "區間內有使用的天數", "red": False},
        {"num": str(night_pct), "unit": "%", "是什麼": "訊息落在 0 到 5 點的佔比", "red": night_ratio >= 0.25},
    ]
    report["_lock"] = dict(
        (k, report[k])
        for k in (
            "RANGE", "TYPE", "S1", "S2", "S3", "S4", "S5", "TOTAL",
            "D1", "D2", "D3", "D4", "D5", "hours",
            "L1", "L2", "L3", "LNOTE",
        )
    )

    os.makedirs(args.out_dir, exist_ok=True)
    target = os.path.join(args.out_dir, "report.json")
    with open(target, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=2)

    st = report["_stats"]
    print("統計完成，數字已寫進：%s（文字欄位還是空的，等你填）。" % target)
    print("區間：%s，%d 場對話，%d 則訊息，%d 天有用" % (st["區間"], len(active), total_msgs, days))
    print("類型：%s，總分 %d（分場 %d、輕裝 %d、整理 %d、作息 %d、穩定 %d）" % (kind, total, s1, s2, s3, s4, s5))
    print("中位數 %s 則、最長一場 %d 則、只講一句 %d 場" % (fmt(med), longest, single))
    print("收尾記憶：超過 50 萬 %d 場、超過 20 萬 %d 場、最高 %s 萬" % (heavy, medium, st["收尾記憶最高值_萬"]))
    print("自動壓縮 %d 場共 %d 次；主動 /compact %d 次、/clear %d 次、手動切換模型 %d 次"
          % (auto_sessions, auto_times, compact_manual, cmd["clear"], model_switches))
    print("額度漏在哪：換模型重抄 %d 次、放太久重抄 %d 次，合計占 %d%%" % (len(switches), len(idles), share))
    print("0 到 5 點佔 %d%%；最熱的三個小時：%s 點" % (night_pct, "、".join(str(h) for h in top_hours)))


if __name__ == "__main__":
    main()
