# -*- coding: utf-8 -*-
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

SCRIPTS_DIR = Path(__file__).resolve().parent
STATS_SCRIPT = SCRIPTS_DIR / "stats.py"
FILL_SCRIPT = SCRIPTS_DIR / "fill_report.py"
FILL_OS_SCRIPT = SCRIPTS_DIR / "fill_os_report.py"
SCAN_ORPHANS_SCRIPT = SCRIPTS_DIR / "scan_orphans.py"

NOW_ISO = "2026-12-26T12:00:00+08:00"

CID_TOP_A = "11111111-1111-1111-1111-111111111111"
CID_TOP_B = "22222222-2222-2222-2222-222222222222"
CID_SUB_DEPTH = "33333333-3333-3333-3333-333333333333"
CID_SUB_PARENT = "44444444-4444-4444-4444-444444444444"
CID_SUB_AGENT = "55555555-5555-5555-5555-555555555555"
CID_SUB_REF = "66666666-6666-6666-6666-666666666666"
CID_EXCLUDED = "77777777-7777-7777-7777-777777777777"
CID_SELF_AUTO = "88888888-8888-8888-8888-888888888888"


def write_jsonl(agy_dir: Path, cid: str, events: list[dict]) -> None:
    log_dir = agy_dir / "brain" / cid / ".system_generated" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    with (log_dir / "transcript.jsonl").open("w", encoding="utf-8") as fh:
        for ev in events:
            fh.write(json.dumps(ev, ensure_ascii=False) + "\n")


def init_db(agy_dir: Path, rows: list[tuple]) -> None:
    db_path = agy_dir / "conversation_summaries.db"
    con = sqlite3.connect(str(db_path))
    con.execute(
        """
        CREATE TABLE conversation_summaries (
            conversation_id TEXT PRIMARY KEY,
            parent_conversation_id TEXT NOT NULL DEFAULT '',
            nesting_depth INTEGER NOT NULL DEFAULT 0,
            agent_name TEXT NOT NULL DEFAULT '',
            workspace_uris TEXT NOT NULL DEFAULT ''
        )
        """
    )
    con.executemany(
        "INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?)",
        rows,
    )
    con.commit()
    con.close()


def user_ev(ts: str, text: str, settings: str = "", source: str = "USER_EXPLICIT") -> dict:
    content = f"<USER_REQUEST>\n{text}\n</USER_REQUEST>"
    if settings:
        content += f"\n<USER_SETTINGS_CHANGE>\n{settings}\n</USER_SETTINGS_CHANGE>"
    return {"type": "USER_INPUT", "source": source, "created_at": ts, "content": content}


def plan_ev(ts: str, model: str, inp: int, cr: int, out: int = 100) -> dict:
    return {
        "type": "PLANNER_RESPONSE",
        "source": "MODEL",
        "created_at": ts,
        "model": model,
        "input_tokens": inp,
        "cache_read_tokens": cr,
        "output_tokens": out,
        "content": "PRIVATE_AGENT_REPLY_SENTINEL",
        "thinking": "PRIVATE_THINKING_SENTINEL",
    }


def cp_ev(ts: str) -> dict:
    return {
        "type": "CHECKPOINT",
        "source": "SYSTEM",
        "created_at": ts,
        "content": "# Resuming from a compaction\nPRIVATE_CP_SENTINEL",
    }


def run_stats(agy_dir: Path, out_dir: Path, extra: list[str] | None = None) -> subprocess.CompletedProcess:
    cmd = [
        sys.executable,
        str(STATS_SCRIPT),
        "--agy-dir",
        str(agy_dir),
        "--out-dir",
        str(out_dir),
        "--now",
        NOW_ISO,
    ] + (extra or [])
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def run_fill(report_path: Path, extra: list[str] | None = None) -> subprocess.CompletedProcess:
    cmd = [sys.executable, str(FILL_SCRIPT), str(report_path)] + (extra or [])
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def run_fill_os(report_path: Path, extra: list[str] | None = None) -> subprocess.CompletedProcess:
    cmd = [sys.executable, str(FILL_OS_SCRIPT), str(report_path)] + (extra or [])
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")


def run_scan_orphans(
    agy_dir: Path,
    extra: list[str] | None = None,
    env_extra: dict[str, str] | None = None,
) -> subprocess.CompletedProcess:
    cmd = [sys.executable, str(SCAN_ORPHANS_SCRIPT), "--agy-dir", str(agy_dir)] + (extra or [])
    env = os.environ.copy()
    env.pop("ANTIGRAVITY_LS_ADDRESS", None)
    env.pop("ANTIGRAVITY_CSRF_TOKEN", None)
    env.pop("ANTIGRAVITY_CONVERSATION_ID", None)
    if env_extra:
        env.update(env_extra)
    return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env)


def start_mock_conv_server(conversations: dict[str, dict], csrf_token: str = "test-csrf"):
    deleted_ids: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def do_POST(self):
            if (
                self.headers.get("x-antigravity-csrf-token") != csrf_token
                or self.headers.get("Connect-Protocol-Version") != "1"
            ):
                self.send_response(403)
                self.end_headers()
                return
            length = int(self.headers.get("Content-Length", "0"))
            body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
            cid = str(body.get("conversationId", "")).lower()
            if self.path == "/product.v1.ConversationService/GetConversation":
                payload = conversations.get(cid)
                if payload is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                raw = json.dumps(payload).encode("utf-8")
            elif self.path == "/product.v1.ConversationService/DeleteConversation":
                deleted_ids.append(cid)
                raw = b"{}"
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    addr = f"127.0.0.1:{server.server_address[1]}"
    return server, addr, deleted_ids


def make_valid_os_data() -> dict:
    return {
        "HOST": "WORKSTATION-01",
        "OS_INFO": "Windows 11 Pro 24H2",
        "OS_SHORT": "Windows",
        "EXAM_NO": "20261226",
        "VERSION": "2026.12",
        "SCORE": 68,
        "STATUS_STAMP": "需要止血",
        "HEADLINE": "整體堪用，抓出 2 個拖慢介面的背景元兇",
        "SUBLINE": "記憶體餘裕充足。<b>優先處理：</b>關閉異常重啟的背景服務與高重繪視窗。",
        "layers": [
            {"name": "核心負載", "score": 16, "status": "正常", "metric": "Queue 1 / DPC 2%", "note": "排程佇列穩定，無明顯核心競爭"},
            {"name": "長時空轉", "score": 10, "status": "警告", "metric": "3 行程 > 60 分", "note": "部分 Electron 助手長期累積 CPU"},
            {"name": "無限閃退循環", "score": 12, "status": "注意", "metric": "12 次／24 小時", "note": "某背景更新排程持續觸發重試"},
            {"name": "記憶體與磁碟 I/O", "score": 16, "status": "正常", "metric": "Pagefile 4%", "note": "以正常快取為主，無嚴重換頁風暴"},
            {"name": "UI 渲染", "score": 14, "status": "注意", "metric": "dwm.exe CPU 6%", "note": "背景動態元件造成額外合成重繪"},
        ],
        "culprits": [
            {"name": "UpdaterHelper.exe", "usage": "24 小時重啟 12 次", "reason": "持續崩潰重試並拉高核心排程", "risk": "高風險"},
            {"name": "DemoElectron.exe", "usage": "累計 CPU 1 小時 45 分", "reason": "常駐網頁渲染行程占用前景排程", "risk": "高風險"},
            {"name": "SearchIndexer.exe", "usage": "磁碟寫入 45 MB/s", "reason": "尖峰時段與編輯器爭搶 I/O", "risk": "中風險"},
            {"name": "dwm.exe", "usage": "GPU 18% / CPU 6%", "reason": "受背景高更新率視窗拖累重繪", "risk": "中風險"},
            {"name": "WidgetHost.exe", "usage": "RAM 320 MB", "reason": "偶發喚醒網路輪詢 <script>&x", "risk": "低風險"},
        ],
        "fixes": [
            {
                "title": "暫停異常重啟的更新服務",
                "desc": "先停止<b>重複閃退</b>的背景服務，立刻消除無效 CPU 抖動。",
                "stop_cmd": 'Stop-Service -Name "DemoUpdater"; Set-Service -Name "DemoUpdater" -StartupType Disabled',
                "restore_cmd": 'Set-Service -Name "DemoUpdater" -StartupType Automatic; Start-Service -Name "DemoUpdater"',
            },
            {
                "title": "關閉非必要的背景索引",
                "desc": "在大型建置期間暫停<b>索引掃描</b>，減少磁碟寫入競爭。",
                "stop_cmd": 'Stop-Service -Name "WSearch"',
                "restore_cmd": 'Start-Service -Name "WSearch"',
            },
            {
                "title": "關閉常駐小工具面板",
                "desc": "停止背景透明視窗，<b>釋放合成器</b>與 GPU 重繪負擔。",
                "stop_cmd": 'Stop-Process -Name "WidgetHost" -Force',
                "restore_cmd": 'Start-Process "WidgetHost.exe"',
            },
        ],
    }


def fill_valid_text(data: dict) -> dict:
    data["HEADLINE"] = "你把 AI 用成日常幫手：30 天用了 2 天、6 則訊息"
    data["SUBLINE"] = "你的對話都很輕裝。<b>唯一的扣分：</b>可以試著維持同一模型。"
    data["CHART_NOTE"] = "橫軸是台北時間，直條是那一小時送出的訊息數。紅色是前三名：10 點、14 點、15 點。"
    data["facts"] = [
        {"num": "1", "unit": "場", "title": "只講一句就結束", "sub": "代表很習慣分開提問", "red": False},
        {"num": "1", "unit": "場", "title": "系統自動壓縮", "sub": "長任務觸發一次壓縮", "red": True},
        {"num": "5", "unit": "則", "title": "最長一場訊息數", "sub": "完整走完一個小任務", "red": False},
        {"num": "2", "unit": "天", "title": "有使用的天數", "sub": "測試區間內有互動 <tag>&ok", "red": False},
    ]
    data["T1H"] = "同一任務維持同模型"
    data["T1P"] = "下次換模型前<b>先開新對話</b>並帶上簡短重點，避免整份對話重抄。"
    data["T2H"] = "離開前先收尾"
    data["T2P"] = "預計休息超過 1 小時前<b>先打 /compact</b> 或請它寫交接筆記，回來更輕盈。"
    data["T3H"] = "把常用規則寫進專案檔"
    data["T3P"] = "把固定要求放進 <b>AGENTS.md</b>，每次開新對話不用重複貼長背景。"
    return data


class HealthCheckTest(unittest.TestCase):
    def _build_fixture(self, root: Path) -> Path:
        agy_dir = root / "agy"
        agy_dir.mkdir()
        init_db(
            agy_dir,
            [
                (CID_TOP_A, "", 0, "", '["file:///proj/a"]'),
                (CID_TOP_B, "", 0, "", '["file:///proj/b"]'),
                (CID_SUB_DEPTH, "", 1, "", '["file:///proj/a"]'),
                (CID_SUB_PARENT, CID_TOP_A, 0, "", '["file:///proj/a"]'),
                (CID_SUB_AGENT, "", 0, "research", '["file:///proj/a"]'),
                (CID_EXCLUDED, "", 0, "", '["file:///proj/a"]'),
                (CID_SELF_AUTO, "", 0, "", '["file:///proj/a"]'),
            ],
        )

        # Top A: 5 human msgs (incl. slash skill call), 1 manual /compact + CP, 1 auto CP, 1 L1 switch, 1 L2 idle
        write_jsonl(
            agy_dir,
            CID_TOP_A,
            [
                user_ev("2026-12-20T02:00:00Z", "SECRET_USER_TEXT_ALPHA"),  # 10:00 TPE
                plan_ev("2026-12-20T02:00:10Z", "model-a", 15000, 0),
                user_ev("2026-12-20T02:01:00Z", "/K05-Skill2Gemini 幫我分析"),
                plan_ev("2026-12-20T02:01:10Z", "model-a", 2000, 15000),  # normal cache hit
                {
                    "type": "GENERIC",
                    "source": "MODEL",
                    "created_at": "2026-12-20T02:01:20Z",
                    "content": f'{{"conversationId": "{CID_SUB_REF}"}}',
                },
                user_ev("2026-12-20T02:02:00Z", "換模型繼續做", settings="Model Selection: model-a -> model-b"),
                plan_ev("2026-12-20T02:02:10Z", "model-b", 25000, 0),  # L1 switch (25000)
                user_ev("2026-12-20T02:05:00Z", "/compact"),
                cp_ev("2026-12-20T02:05:10Z"),  # manual checkpoint -> resets prev
                plan_ev("2026-12-20T02:05:20Z", "model-c", 30000, 0),  # post-CP, must NOT count L1/L2
                user_ev("2026-12-20T04:00:00Z", "回來繼續"),  # 12:00 TPE
                plan_ev("2026-12-20T04:00:10Z", "model-c", 40000, 5000),  # L2 idle > 3600s (40000)
                cp_ev("2026-12-20T04:05:00Z"),  # auto checkpoint -> resets prev
                plan_ev("2026-12-20T04:05:10Z", "model-c", 20000, 0),  # post-CP, must NOT count L1/L2
                user_ev("2026-12-20T04:10:00Z", "收尾確認"),
                plan_ev("2026-12-20T04:10:10Z", "model-c", 1000, 20000),
            ],
        )

        # Top B: 1 human msg at 02:00 TPE (night hour 2)
        write_jsonl(
            agy_dir,
            CID_TOP_B,
            [
                user_ev("2026-12-20T18:00:00Z", "夜裡快速查詢"),  # 2026-12-21 02:00 TPE
                plan_ev("2026-12-20T18:00:10Z", "model-a", 12000, 0),
            ],
        )

        # Subagents & excluded conversations
        for cid in (CID_SUB_DEPTH, CID_SUB_PARENT, CID_SUB_AGENT, CID_SUB_REF, CID_EXCLUDED):
            write_jsonl(
                agy_dir,
                cid,
                [
                    user_ev("2026-12-21T03:00:00Z", f"SUB_OR_EXCL_{cid[:6]}"),
                    plan_ev("2026-12-21T03:00:10Z", "model-a", 600000, 0),
                ],
            )

        # Auto self-excluded: mentions A10-agent-health-check within 5 min of NOW_ISO
        write_jsonl(
            agy_dir,
            CID_SELF_AUTO,
            [
                user_ev("2026-12-26T03:58:00Z", "執行 A10-agent-health-check"),
                plan_ev("2026-12-26T03:58:10Z", "model-a", 600000, 0),
            ],
        )
        return agy_dir

    def test_stats_filtering_metrics_and_privacy(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            agy_dir = self._build_fixture(root)
            out_dir = root / "out" / "nested"

            proc = run_stats(agy_dir, out_dir, ["--exclude-id", CID_EXCLUDED])
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)

            report_path = out_dir / "report.json"
            self.assertTrue(report_path.is_file())
            raw_text = report_path.read_text(encoding="utf-8")
            for secret in (
                "SECRET_USER_TEXT_ALPHA",
                "PRIVATE_AGENT_REPLY_SENTINEL",
                "PRIVATE_THINKING_SENTINEL",
                "PRIVATE_CP_SENTINEL",
            ):
                self.assertNotIn(secret, raw_text)

            data = json.loads(raw_text)
            st = data["_stats"]
            self.assertEqual(st["場數"], 2)
            self.assertEqual(st["專案工作區數"], 2)
            self.assertEqual(st["訊息總數"], 6)
            self.assertEqual(st["每場訊息數中位數"], 3.0)
            self.assertEqual(st["只講一句的場數"], 1)
            self.assertEqual(st["最長一場訊息數"], 5)
            self.assertEqual(st["主動compact次數"], 1)
            self.assertEqual(st["自動壓縮場數"], 1)
            self.assertEqual(st["自動壓縮次數"], 1)
            self.assertEqual(st["手動切換模型次數"], 1)
            self.assertEqual(data["L1"], 1)
            self.assertEqual(data["L2"], 1)
            # written = 15000+2000+25000+30000+40000+20000+1000+12000 = 145000
            # leak = 25000+40000 = 65000 -> round(65000/145000*100) = 45
            self.assertEqual(data["L3"], 45)
            self.assertEqual(st["額度提醒"], "放太久")

            # Scores: S1=20(med 3), S2=20(heavy 0), S3=12(tidy 1), S4=13(night 1/6=16.7%), S5=3(days 2)
            self.assertEqual(
                (data["S1"], data["S2"], data["S3"], data["S4"], data["S5"], data["TOTAL"]),
                (20, 20, 12, 13, 3, 68),
            )
            # TYPE: total < 80, s1>=15 & s2>=15 -> 一事一場型
            self.assertEqual(data["TYPE"], "一事一場型")
            self.assertEqual(len(data["_lock"]), 18)

    def test_fill_report_render_and_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            agy_dir = self._build_fixture(root)
            out_dir = root / "out"
            proc = run_stats(agy_dir, out_dir, ["--exclude-id", CID_EXCLUDED])
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            report_path = out_dir / "report.json"

            # Valid render
            data = fill_valid_text(json.loads(report_path.read_text(encoding="utf-8")))
            report_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            res = run_fill(report_path)
            self.assertEqual(res.returncode, 0, msg=res.stdout + res.stderr)
            html_path = out_dir / "agy-健檢報告.html"
            self.assertTrue(html_path.is_file())
            html_text = html_path.read_text(encoding="utf-8")
            self.assertNotIn("{{", html_text)
            self.assertIn("<b>唯一的扣分：</b>", html_text)
            self.assertIn("&lt;tag&gt;&amp;ok", html_text)
            self.assertNotIn("<tag>&ok", html_text)

            # Tampered _lock field
            bad_lock = json.loads(json.dumps(data))
            bad_lock["S1"] = 19
            p_lock = out_dir / "bad_lock.json"
            p_lock.write_text(json.dumps(bad_lock, ensure_ascii=False), encoding="utf-8")
            res_lock = run_fill(p_lock)
            self.assertNotEqual(res_lock.returncode, 0)

            # Headline too long
            bad_len = json.loads(json.dumps(data))
            bad_len["HEADLINE"] = "你" * 46
            p_len = out_dir / "bad_len.json"
            p_len.write_text(json.dumps(bad_len, ensure_ascii=False), encoding="utf-8")
            res_len = run_fill(p_len)
            self.assertNotEqual(res_len.returncode, 0)

            # Headline banned word
            bad_word = json.loads(json.dumps(data))
            bad_word["HEADLINE"] = "你很常用 AI，但是對話太長了"
            p_word = out_dir / "bad_word.json"
            p_word.write_text(json.dumps(bad_word, ensure_ascii=False), encoding="utf-8")
            res_word = run_fill(p_word)
            self.assertNotEqual(res_word.returncode, 0)

    def test_os_report_render_and_escaping(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "out"
            out_dir.mkdir()
            data = make_valid_os_data()
            report_path = out_dir / "os_report.json"
            report_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

            res = run_fill_os(report_path)
            self.assertEqual(res.returncode, 0, msg=res.stdout + res.stderr)
            html_path = out_dir / "OS-健檢報告.html"
            self.assertTrue(html_path.is_file())
            html_text = html_path.read_text(encoding="utf-8")
            self.assertNotIn("{{", html_text)
            self.assertIn("<b>優先處理：</b>", html_text)
            self.assertIn("<b>重複閃退</b>", html_text)
            self.assertIn("&lt;script&gt;&amp;x", html_text)
            self.assertNotIn("<script>&x", html_text)
            self.assertIn('aria-live="polite"', html_text)
            self.assertIn("prefers-reduced-motion: reduce", html_text)
            for layer in data["layers"]:
                self.assertIn(layer["name"], html_text)
            for c in data["culprits"]:
                self.assertIn(c["name"], html_text)
            for fix in data["fixes"]:
                self.assertIn(fix["title"], html_text)
                self.assertIn("Stop-Service" if "Stop-Service" in fix["stop_cmd"] else "Stop-Process", html_text)
                self.assertIn("Start-Service" if "Start-Service" in fix["restore_cmd"] else "Start-Process", html_text)

    def test_os_report_validation_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "out"
            out_dir.mkdir()
            base = make_valid_os_data()

            # Score mismatch vs sum of 5 layers
            bad_score = json.loads(json.dumps(base))
            bad_score["SCORE"] = 99
            p_score = out_dir / "bad_score.json"
            p_score.write_text(json.dumps(bad_score, ensure_ascii=False), encoding="utf-8")
            self.assertNotEqual(run_fill_os(p_score).returncode, 0)

            # Missing restore_cmd (not reversible)
            bad_fix = json.loads(json.dumps(base))
            bad_fix["fixes"][0]["restore_cmd"] = "   "
            p_fix = out_dir / "bad_fix.json"
            p_fix.write_text(json.dumps(bad_fix, ensure_ascii=False), encoding="utf-8")
            self.assertNotEqual(run_fill_os(p_fix).returncode, 0)

            # Less than 5 layers
            bad_layers = json.loads(json.dumps(base))
            bad_layers["layers"] = bad_layers["layers"][:4]
            p_layers = out_dir / "bad_layers.json"
            p_layers.write_text(json.dumps(bad_layers, ensure_ascii=False), encoding="utf-8")
            self.assertNotEqual(run_fill_os(p_layers).returncode, 0)

            # Less than 3 fixes
            bad_fixes = json.loads(json.dumps(base))
            bad_fixes["fixes"] = bad_fixes["fixes"][:2]
            p_fixes = out_dir / "bad_fixes.json"
            p_fixes.write_text(json.dumps(bad_fixes, ensure_ascii=False), encoding="utf-8")
            self.assertNotEqual(run_fill_os(p_fixes).returncode, 0)

    def _build_orphan_fixture(self, root: Path):
        agy_dir = root / "agy_orphans"
        for sub in ("conversations", "brain", "annotations", "chapter_titles", "crashes", "scratch"):
            (agy_dir / sub).mkdir(parents=True, exist_ok=True)

        cids = {
            "main": "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
            "active_sub": "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
            "deleted_parent": "dddddddd-dddd-dddd-dddd-dddddddddddd",
            "orphan_idle": "cccccccc-cccc-cccc-cccc-cccccccccccc",
            "orphan_grand": "eeeeeeee-eeee-eeee-eeee-eeeeeeeeeeee",
            "orphan_running": "ffffffff-ffff-ffff-ffff-ffffffffffff",
            "orphan_brain": "12121212-1212-1212-1212-121212121212",
            "orphan_ann": "34343434-3434-3434-3434-343434343434",
            "orphan_ch": "56565656-5656-5656-5656-565656565656",
            "orphan_crash": "78787878-7878-7878-7878-787878787878",
        }
        now_dt = datetime.now(timezone.utc)
        now_iso = now_dt.isoformat()
        old_iso = (now_dt - timedelta(days=20)).isoformat()

        for key in ("main", "active_sub", "orphan_idle", "orphan_grand", "orphan_running"):
            (agy_dir / "conversations" / f"{cids[key]}.db").write_bytes(b"db" * 100)

        (agy_dir / "conversations" / f"{cids['orphan_idle']}.db-wal").write_bytes(b"w" * 50)
        # Touch .db/.db-wal to now so tests prove age_days relies on API updateTime instead of file mtime.
        now_ts = time.time()
        os.utime(agy_dir / "conversations" / f"{cids['orphan_idle']}.db", (now_ts, now_ts))
        os.utime(agy_dir / "conversations" / f"{cids['orphan_idle']}.db-wal", (now_ts, now_ts))

        for key in ("main", "orphan_idle"):
            bdir = agy_dir / "brain" / cids[key]
            bdir.mkdir()
            (bdir / "note.txt").write_bytes(b"x" * 200)
            (agy_dir / "annotations" / f"{cids[key]}.pbtxt").write_bytes(b"a" * 30)

        (agy_dir / "chapter_titles" / f"{cids['orphan_idle']}.pb").write_bytes(b"c" * 40)
        (agy_dir / "crashes" / f"crash_1_{cids['main']}.log").write_bytes(b"l" * 25)

        (agy_dir / "brain" / "tempmediaStorage").mkdir()
        (agy_dir / "brain" / "tempmediaStorage" / "tmp.png").write_bytes(b"p" * 120)

        orphan_b = agy_dir / "brain" / cids["orphan_brain"]
        orphan_b.mkdir()
        (orphan_b / "artifact.md").write_bytes(b"b" * 300)
        (agy_dir / "annotations" / f"{cids['orphan_ann']}.pbtxt").write_bytes(b"a" * 60)
        (agy_dir / "chapter_titles" / f"{cids['orphan_ch']}.pb").write_bytes(b"c" * 70)
        (agy_dir / "crashes" / f"crash_99_{cids['orphan_crash']}.log").write_bytes(b"l" * 80)

        old_scratch = agy_dir / "scratch" / "old_item"
        old_scratch.write_bytes(b"s" * 500)
        old_ts = time.time() - 5 * 86400
        os.utime(old_scratch, (old_ts, old_ts))

        new_scratch = agy_dir / "scratch" / "new_item"
        new_scratch.write_bytes(b"n" * 400)
        new_ts = time.time() - 3600
        os.utime(new_scratch, (new_ts, new_ts))

        db_path = agy_dir / "conversation_summaries.db"
        con = sqlite3.connect(str(db_path))
        con.execute(
            """
            CREATE TABLE conversation_summaries (
                conversation_id TEXT PRIMARY KEY,
                parent_conversation_id TEXT NOT NULL DEFAULT '',
                nesting_depth INTEGER NOT NULL DEFAULT 0,
                agent_name TEXT NOT NULL DEFAULT '',
                title TEXT NOT NULL DEFAULT '',
                last_modified_time TEXT NOT NULL DEFAULT ''
            )
            """
        )
        con.executemany(
            "INSERT INTO conversation_summaries VALUES (?, ?, ?, ?, ?, ?)",
            [
                (cids["main"], "", 0, "", "Main", now_iso),
                (cids["active_sub"], cids["main"], 1, "research", "ActiveSub", now_iso),
                (cids["orphan_idle"], cids["deleted_parent"], 1, "research", "OrphanIdle", old_iso),
                (cids["orphan_grand"], cids["orphan_idle"], 2, "research", "OrphanGrand", now_iso),
                (cids["orphan_running"], cids["deleted_parent"], 1, "research", "OrphanRun", now_iso),
            ],
        )
        con.commit()
        con.close()

        api_convs = {
            cids["main"]: {
                "id": cids["main"],
                "metadata": {"parentConversationId": "", "rootConversationId": ""},
                "annotations": {"title": "Main"},
                "state": {"runState": "RUN_STATE_IDLE", "updateTime": now_iso, "summary": "Main"},
            },
            cids["active_sub"]: {
                "id": cids["active_sub"],
                "metadata": {"parentConversationId": cids["main"], "rootConversationId": cids["main"]},
                "annotations": {"title": "ActiveSub"},
                "state": {"runState": "RUN_STATE_IDLE", "updateTime": now_iso, "summary": "ActiveSub"},
            },
            cids["orphan_idle"]: {
                "id": cids["orphan_idle"],
                "metadata": {"parentConversationId": cids["deleted_parent"], "rootConversationId": cids["deleted_parent"]},
                "annotations": {"title": "OrphanIdle"},
                "state": {"runState": "RUN_STATE_IDLE", "updateTime": old_iso, "summary": "OrphanIdle"},
            },
            cids["orphan_grand"]: {
                "id": cids["orphan_grand"],
                "metadata": {"parentConversationId": cids["orphan_idle"], "rootConversationId": cids["deleted_parent"]},
                "annotations": {"title": "OrphanGrand"},
                "state": {"runState": "RUN_STATE_IDLE", "updateTime": now_iso, "summary": "OrphanGrand"},
            },
            cids["orphan_running"]: {
                "id": cids["orphan_running"],
                "metadata": {"parentConversationId": cids["deleted_parent"], "rootConversationId": cids["deleted_parent"]},
                "annotations": {"title": "OrphanRun"},
                "state": {"runState": "RUN_STATE_RUNNING", "updateTime": now_iso, "summary": "OrphanRun"},
            },
        }
        return agy_dir, cids, api_convs

    def test_scan_orphans_detection_and_readonly(self):
        with tempfile.TemporaryDirectory() as tmp:
            agy_dir, cids, api_convs = self._build_orphan_fixture(Path(tmp))
            before = sorted(p.relative_to(agy_dir).as_posix() for p in agy_dir.rglob("*"))
            server, addr, deleted_ids = start_mock_conv_server(api_convs)
            try:
                proc = run_scan_orphans(
                    agy_dir,
                    ["--current-id", cids["orphan_grand"]],
                    {"ANTIGRAVITY_LS_ADDRESS": addr, "ANTIGRAVITY_CSRF_TOKEN": "test-csrf"},
                )
            finally:
                server.shutdown()
                server.server_close()

            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            self.assertEqual(deleted_ids, [])
            after = sorted(p.relative_to(agy_dir).as_posix() for p in agy_dir.rglob("*"))
            self.assertEqual(before, after)

            data = json.loads(proc.stdout)
            self.assertTrue(data["api_used"])
            orphans = {item["id"]: item for item in data["orphan_subagents"]}
            self.assertEqual(
                set(orphans.keys()),
                {cids["orphan_idle"], cids["orphan_grand"], cids["orphan_running"]},
            )
            self.assertTrue(orphans[cids["orphan_idle"]]["can_safe_delete"])
            self.assertGreaterEqual(orphans[cids["orphan_idle"]]["age_days"], 19)
            self.assertFalse(orphans[cids["orphan_grand"]]["can_safe_delete"])
            self.assertFalse(orphans[cids["orphan_running"]]["can_safe_delete"])

            self.assertEqual([x["id"] for x in data["orphan_brain_dirs"]], [cids["orphan_brain"]])
            self.assertEqual([x["id"] for x in data["orphan_annotations"]], [cids["orphan_ann"]])
            self.assertEqual([x["id"] for x in data["orphan_chapter_titles"]], [cids["orphan_ch"]])
            self.assertEqual(len(data["orphan_crashes"]), 1)
            self.assertIn(cids["orphan_crash"], data["orphan_crashes"][0]["name"])
            self.assertEqual(data["stale_scratch"]["count"], 1)
            self.assertEqual(data["stale_scratch"]["bytes"], 500)

    def test_delete_orphan_subagents_and_safety_locks(self):
        with tempfile.TemporaryDirectory() as tmp:
            agy_dir, cids, api_convs = self._build_orphan_fixture(Path(tmp))
            server, addr, deleted_ids = start_mock_conv_server(api_convs)
            env = {"ANTIGRAVITY_LS_ADDRESS": addr, "ANTIGRAVITY_CSRF_TOKEN": "test-csrf"}
            try:
                proc_idle = run_scan_orphans(
                    agy_dir,
                    ["--delete-orphan-subagents", "--all-idle", "--current-id", cids["orphan_grand"]],
                    env,
                )
                self.assertEqual(proc_idle.returncode, 0, msg=proc_idle.stdout + proc_idle.stderr)
                res_idle = json.loads(proc_idle.stdout)
                self.assertEqual(res_idle["deleted"], [cids["orphan_idle"]])
                skipped_ids = {s["id"] for s in res_idle["skipped"]}
                self.assertEqual(skipped_ids, {cids["orphan_grand"], cids["orphan_running"]})
                self.assertEqual(deleted_ids, [cids["orphan_idle"]])

                deleted_ids.clear()
                proc_bad = run_scan_orphans(
                    agy_dir,
                    ["--delete-orphan-subagents", "--ids", f"{cids['main']},{cids['active_sub']}"],
                    env,
                )
                self.assertEqual(proc_bad.returncode, 0, msg=proc_bad.stdout + proc_bad.stderr)
                res_bad = json.loads(proc_bad.stdout)
                self.assertEqual(res_bad["deleted"], [])
                self.assertEqual({s["id"] for s in res_bad["skipped"]}, {cids["main"], cids["active_sub"]})
                self.assertEqual(deleted_ids, [])

                proc_no_api = run_scan_orphans(
                    agy_dir,
                    ["--delete-orphan-subagents", "--all-idle", "--no-api"],
                    env,
                )
                self.assertNotEqual(proc_no_api.returncode, 0)
            finally:
                server.shutdown()
                server.server_close()

    def test_delete_residuals_guards(self):
        with tempfile.TemporaryDirectory() as tmp:
            agy_dir, cids, _ = self._build_orphan_fixture(Path(tmp))
            proc = run_scan_orphans(
                agy_dir,
                ["--delete-residuals", "--categories", "brain,annotations,chapter_titles,crashes", "--no-api"],
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stdout + proc.stderr)
            res = json.loads(proc.stdout)
            self.assertEqual(len(res["deleted"]), 4)
            self.assertEqual(res["failed"], [])

            self.assertFalse((agy_dir / "brain" / cids["orphan_brain"]).exists())
            self.assertFalse((agy_dir / "annotations" / f"{cids['orphan_ann']}.pbtxt").exists())
            self.assertFalse((agy_dir / "chapter_titles" / f"{cids['orphan_ch']}.pb").exists())
            self.assertFalse((agy_dir / "crashes" / f"crash_99_{cids['orphan_crash']}.log").exists())

            self.assertTrue((agy_dir / "brain" / "tempmediaStorage" / "tmp.png").is_file())
            self.assertTrue((agy_dir / "brain" / cids["main"] / "note.txt").is_file())
            self.assertTrue((agy_dir / "annotations" / f"{cids['main']}.pbtxt").is_file())
            self.assertTrue((agy_dir / "crashes" / f"crash_1_{cids['main']}.log").is_file())
            self.assertTrue((agy_dir / "conversations" / f"{cids['main']}.db").is_file())
            self.assertTrue((agy_dir / "conversations" / f"{cids['orphan_idle']}.db").is_file())


if __name__ == "__main__":
    unittest.main()
