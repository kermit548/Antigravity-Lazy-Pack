# -*- coding: utf-8 -*-
import argparse
import json
import os
import re
import shutil
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

UUID_FULL_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
UUID_SEARCH_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", re.I)
RESIDUAL_CATEGORIES = ("brain", "annotations", "chapter_titles", "crashes")
STALE_SCRATCH_SECONDS = 3 * 86400


def default_agy_dir() -> str:
    return os.environ.get("AGY_DATA_DIR") or os.path.join(os.path.expanduser("~"), ".gemini", "antigravity")


def is_link_or_junction(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
        if hasattr(path, "is_junction") and path.is_junction():
            return True
    except OSError:
        return True
    return False


def path_size_and_mtime(path: Path) -> tuple[int, float | None]:
    if not path.exists() or is_link_or_junction(path):
        return 0, None
    try:
        if path.is_file():
            st = path.stat()
            return st.st_size, st.st_mtime
    except OSError:
        return 0, None
    total = 0
    latest: float | None = None
    stack = [path]
    while stack:
        cur = stack.pop()
        try:
            with os.scandir(cur) as it:
                for entry in it:
                    ep = Path(entry.path)
                    if is_link_or_junction(ep):
                        continue
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(ep)
                        elif entry.is_file(follow_symlinks=False):
                            st = entry.stat(follow_symlinks=False)
                            total += st.st_size
                            if latest is None or st.st_mtime > latest:
                                latest = st.st_mtime
                    except OSError:
                        continue
        except OSError:
            continue
    return total, latest


def parse_iso_utc(value: str | None) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(raw)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def call_conv_api(addr: str, csrf: str, method: str, payload: dict, timeout: float = 3.0) -> dict:
    url = f"http://{addr.strip()}/product.v1.ConversationService/{method}"
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Connect-Protocol-Version": "1",
            "x-antigravity-csrf-token": csrf,
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        return json.loads(raw) if raw.strip() else {}


def scan_disk_conversations(agy_dir: Path) -> tuple[set[str], dict[str, int]]:
    conv_dir = agy_dir / "conversations"
    disk_cids: set[str] = set()
    conv_bytes: dict[str, int] = {}
    if not conv_dir.is_dir():
        return disk_cids, conv_bytes
    try:
        with os.scandir(conv_dir) as it:
            for entry in it:
                name = entry.name
                if not name.endswith(".db"):
                    continue
                stem = name[:-3]
                if not UUID_FULL_RE.match(stem):
                    continue
                ep = Path(entry.path)
                if is_link_or_junction(ep):
                    continue
                cid = stem.lower()
                disk_cids.add(cid)
                size = 0
                for suffix in ("", "-shm", "-wal"):
                    fp = conv_dir / f"{stem}.db{suffix}"
                    try:
                        if fp.is_file() and not is_link_or_junction(fp):
                            size += fp.stat().st_size
                    except OSError:
                        continue
                conv_bytes[cid] = size
    except OSError:
        return disk_cids, conv_bytes
    return disk_cids, conv_bytes


def load_db_meta(agy_dir: Path) -> dict[str, dict]:
    db_path = agy_dir / "conversation_summaries.db"
    rows: dict[str, dict] = {}
    if not db_path.is_file():
        return rows
    try:
        uri = db_path.resolve().as_uri() + "?mode=ro"
        con = sqlite3.connect(uri, uri=True, timeout=3.0)
        try:
            cur = con.execute(
                "SELECT conversation_id, parent_conversation_id, nesting_depth, agent_name, title, last_modified_time "
                "FROM conversation_summaries"
            )
            for cid, parent_id, depth, agent_name, title, last_mod in cur.fetchall():
                cid_norm = str(cid or "").strip().lower()
                if not cid_norm:
                    continue
                rows[cid_norm] = {
                    "parent_id": str(parent_id or "").strip().lower(),
                    "root_id": "",
                    "nesting_depth": int(depth or 0),
                    "agent_name": str(agent_name or "").strip(),
                    "title": str(title or "").strip(),
                    "run_state": "UNKNOWN",
                    "update_time": str(last_mod or "").strip(),
                    "api_ok": False,
                }
        finally:
            con.close()
    except sqlite3.Error:
        return rows
    return rows


def merge_api_meta(cid: str, base: dict | None, addr: str, csrf: str) -> tuple[dict, str | None]:
    meta = dict(base) if base else {
        "parent_id": "",
        "root_id": "",
        "nesting_depth": 0,
        "agent_name": "",
        "title": "",
        "run_state": "UNKNOWN",
        "update_time": "",
        "api_ok": False,
    }
    try:
        data = call_conv_api(addr, csrf, "GetConversation", {"conversationId": cid})
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        return meta, str(exc)
    md = data.get("metadata") or {}
    ann = data.get("annotations") or {}
    st = data.get("state") or {}
    meta["parent_id"] = str(md.get("parentConversationId") or meta["parent_id"]).strip().lower()
    meta["root_id"] = str(md.get("rootConversationId") or "").strip().lower()
    meta["title"] = str(ann.get("title") or st.get("summary") or meta["title"]).strip()
    meta["run_state"] = str(st.get("runState") or "UNKNOWN").strip()
    if st.get("updateTime"):
        meta["update_time"] = str(st["updateTime"]).strip()
    meta["api_ok"] = True
    return meta, None


def resolve_orphan_reason(cid: str, meta_map: dict[str, dict], disk_cids: set[str]) -> str:
    meta = meta_map.get(cid)
    if not meta:
        return ""
    root_id = meta.get("root_id", "")
    if root_id and root_id != cid and root_id not in disk_cids:
        return f"root_missing:{root_id}"
    visited = {cid}
    cur = meta.get("parent_id", "")
    while cur:
        if cur not in disk_cids:
            return f"parent_missing:{cur}"
        if cur in visited:
            break
        visited.add(cur)
        parent_meta = meta_map.get(cur)
        cur = parent_meta.get("parent_id", "") if parent_meta else ""
    return ""


def conversation_asset_bytes(agy_dir: Path, cid: str, conv_bytes: dict[str, int]) -> tuple[int, float | None]:
    total = conv_bytes.get(cid, 0)
    b_size, b_mtime = path_size_and_mtime(agy_dir / "brain" / cid)
    a_size, _ = path_size_and_mtime(agy_dir / "annotations" / f"{cid}.pbtxt")
    c_size, _ = path_size_and_mtime(agy_dir / "chapter_titles" / f"{cid}.pb")
    return total + b_size + a_size + c_size, b_mtime


def scan_residual_items(agy_dir: Path, disk_cids: set[str]) -> dict[str, list[dict]]:
    residuals: dict[str, list[dict]] = {cat: [] for cat in RESIDUAL_CATEGORIES}

    brain_dir = agy_dir / "brain"
    if brain_dir.is_dir():
        try:
            with os.scandir(brain_dir) as it:
                for entry in it:
                    name = entry.name
                    if not UUID_FULL_RE.match(name):
                        continue
                    ep = Path(entry.path)
                    if is_link_or_junction(ep) or not entry.is_dir(follow_symlinks=False):
                        continue
                    cid = name.lower()
                    if cid not in disk_cids:
                        size, _ = path_size_and_mtime(ep)
                        residuals["brain"].append({"id": cid, "name": name, "path": str(ep), "bytes": size})
        except OSError:
            pass

    for cat, dirname, ext in (
        ("annotations", "annotations", ".pbtxt"),
        ("chapter_titles", "chapter_titles", ".pb"),
    ):
        target_dir = agy_dir / dirname
        if not target_dir.is_dir():
            continue
        try:
            with os.scandir(target_dir) as it:
                for entry in it:
                    name = entry.name
                    if not name.endswith(ext):
                        continue
                    stem = name[: -len(ext)]
                    if not UUID_FULL_RE.match(stem):
                        continue
                    ep = Path(entry.path)
                    if is_link_or_junction(ep) or not entry.is_file(follow_symlinks=False):
                        continue
                    cid = stem.lower()
                    if cid not in disk_cids:
                        size, _ = path_size_and_mtime(ep)
                        residuals[cat].append({"id": cid, "name": name, "path": str(ep), "bytes": size})
        except OSError:
            pass

    crash_dir = agy_dir / "crashes"
    if crash_dir.is_dir():
        try:
            with os.scandir(crash_dir) as it:
                for entry in it:
                    name = entry.name
                    if not name.endswith(".log"):
                        continue
                    uuids = [u.lower() for u in UUID_SEARCH_RE.findall(name)]
                    if not uuids or any(u in disk_cids for u in uuids):
                        continue
                    ep = Path(entry.path)
                    if is_link_or_junction(ep) or not entry.is_file(follow_symlinks=False):
                        continue
                    size, _ = path_size_and_mtime(ep)
                    residuals["crashes"].append({"id": uuids[0], "name": name, "path": str(ep), "bytes": size})
        except OSError:
            pass

    for cat in RESIDUAL_CATEGORIES:
        residuals[cat].sort(key=lambda x: (-x["bytes"], x["name"]))
    return residuals


def scan_stale_scratch(agy_dir: Path, now_ts: float) -> dict:
    scratch_dir = agy_dir / "scratch"
    items = []
    total_bytes = 0
    if scratch_dir.is_dir():
        try:
            with os.scandir(scratch_dir) as it:
                for entry in it:
                    ep = Path(entry.path)
                    if is_link_or_junction(ep):
                        continue
                    size, latest = path_size_and_mtime(ep)
                    if latest is None:
                        continue
                    if (now_ts - latest) > STALE_SCRATCH_SECONDS:
                        items.append({"name": entry.name, "path": str(ep), "bytes": size})
                        total_bytes += size
        except OSError:
            pass
    items.sort(key=lambda x: (-x["bytes"], x["name"]))
    return {"count": len(items), "bytes": total_bytes, "items": items}


def scan_all(agy_dir: Path, current_cid: str, use_api: bool) -> dict:
    addr = os.environ.get("ANTIGRAVITY_LS_ADDRESS", "").strip()
    csrf = os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "").strip()
    disk_cids, conv_bytes = scan_disk_conversations(agy_dir)
    meta_map = load_db_meta(agy_dir)

    api_used = False
    api_error = None
    if use_api and addr and csrf:
        for cid in sorted(disk_cids):
            meta, err = merge_api_meta(cid, meta_map.get(cid), addr, csrf)
            meta_map[cid] = meta
            if err is None:
                api_used = True
            elif api_error is None:
                api_error = err

    now_dt = datetime.now(timezone.utc)
    now_ts = time.time()
    orphan_subagents = []
    for cid in sorted(disk_cids):
        reason = resolve_orphan_reason(cid, meta_map, disk_cids)
        if not reason:
            continue
        meta = meta_map.get(cid, {})
        total_bytes, brain_mtime = conversation_asset_bytes(agy_dir, cid, conv_bytes)
        # Use API updateTime or brain file mtime instead of .db mtime, which GetConversation can touch.
        dt = parse_iso_utc(meta.get("update_time")) if meta.get("api_ok") else None
        if dt is None and brain_mtime is not None:
            dt = datetime.fromtimestamp(brain_mtime, tz=timezone.utc)
        if dt is None:
            dt = parse_iso_utc(meta.get("update_time"))
        age_days = max(0, int((now_dt - dt).total_seconds() // 86400)) if dt else None
        run_state = meta.get("run_state", "UNKNOWN")
        can_safe_delete = bool(api_used and meta.get("api_ok") and run_state == "RUN_STATE_IDLE" and cid != current_cid)
        orphan_subagents.append({
            "id": cid,
            "title": meta.get("title", ""),
            "agent_name": meta.get("agent_name", ""),
            "parent_id": meta.get("parent_id", ""),
            "root_id": meta.get("root_id", ""),
            "run_state": run_state,
            "orphan_reason": reason,
            "update_time": dt.isoformat() if dt else "",
            "age_days": age_days,
            "bytes": total_bytes,
            "is_current": cid == current_cid,
            "can_safe_delete": can_safe_delete,
        })
    orphan_subagents.sort(key=lambda x: (-x["bytes"], x["id"]))

    residuals = scan_residual_items(agy_dir, disk_cids)
    stale_scratch = scan_stale_scratch(agy_dir, now_ts)

    sub_bytes = sum(x["bytes"] for x in orphan_subagents)
    cat_bytes = {cat: sum(x["bytes"] for x in residuals[cat]) for cat in RESIDUAL_CATEGORIES}
    return {
        "agy_dir": str(agy_dir),
        "api_used": api_used,
        "api_error": api_error,
        "disk_conversation_count": len(disk_cids),
        "current_id": current_cid,
        "orphan_subagents": orphan_subagents,
        "orphan_brain_dirs": residuals["brain"],
        "orphan_annotations": residuals["annotations"],
        "orphan_chapter_titles": residuals["chapter_titles"],
        "orphan_crashes": residuals["crashes"],
        "stale_scratch": stale_scratch,
        "summary": {
            "orphan_subagent_count": len(orphan_subagents),
            "idle_safe_delete_count": sum(1 for x in orphan_subagents if x["can_safe_delete"]),
            "orphan_subagent_bytes": sub_bytes,
            "orphan_brain_count": len(residuals["brain"]),
            "orphan_brain_bytes": cat_bytes["brain"],
            "orphan_annotation_count": len(residuals["annotations"]),
            "orphan_annotation_bytes": cat_bytes["annotations"],
            "orphan_chapter_title_count": len(residuals["chapter_titles"]),
            "orphan_chapter_title_bytes": cat_bytes["chapter_titles"],
            "orphan_crash_count": len(residuals["crashes"]),
            "orphan_crash_bytes": cat_bytes["crashes"],
            "total_reclaimable_bytes": sub_bytes + sum(cat_bytes.values()),
        },
    }


def delete_orphan_subagents(agy_dir: Path, current_cid: str, ids_csv: str, all_idle: bool, use_api: bool) -> int:
    addr = os.environ.get("ANTIGRAVITY_LS_ADDRESS", "").strip()
    csrf = os.environ.get("ANTIGRAVITY_CSRF_TOKEN", "").strip()
    if not use_api or not addr or not csrf:
        print(
            json.dumps({"error": "需要即時 ConversationService 連線覆核才能安全刪除孤兒 Subagent（請勿加 --no-api）。"}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 2

    disk_cids, conv_bytes = scan_disk_conversations(agy_dir)
    meta_map = load_db_meta(agy_dir)
    if all_idle:
        targets = sorted(disk_cids)
        for cid in targets:
            meta, _ = merge_api_meta(cid, meta_map.get(cid), addr, csrf)
            meta_map[cid] = meta
        targets = [cid for cid in targets if resolve_orphan_reason(cid, meta_map, disk_cids)]
    else:
        targets = [x.strip().lower() for x in ids_csv.split(",") if x.strip()]
        if not targets:
            print(json.dumps({"error": "請提供 --ids 或 --all-idle。"}, ensure_ascii=False), file=sys.stderr)
            return 2

    deleted = []
    skipped = []
    failed = []
    freed_bytes = 0
    for cid in targets:
        if cid == current_cid:
            skipped.append({"id": cid, "reason": "current_conversation"})
            continue
        if cid not in disk_cids:
            skipped.append({"id": cid, "reason": "not_found_on_disk"})
            continue
        live_meta, err = merge_api_meta(cid, meta_map.get(cid), addr, csrf)
        if err is not None:
            failed.append({"id": cid, "reason": f"api_error:{err}"})
            continue
        meta_map[cid] = live_meta
        cur_parent = live_meta.get("parent_id", "")
        seen = {cid}
        while cur_parent and cur_parent in disk_cids and cur_parent not in seen:
            seen.add(cur_parent)
            p_meta, p_err = merge_api_meta(cur_parent, meta_map.get(cur_parent), addr, csrf)
            if p_err is None:
                meta_map[cur_parent] = p_meta
            cur_parent = meta_map.get(cur_parent, {}).get("parent_id", "")
        if not resolve_orphan_reason(cid, meta_map, disk_cids):
            skipped.append({"id": cid, "reason": "not_orphan"})
            continue
        run_state = live_meta.get("run_state", "UNKNOWN")
        if run_state != "RUN_STATE_IDLE":
            skipped.append({"id": cid, "reason": f"not_idle:{run_state}"})
            continue
        est_bytes, _ = conversation_asset_bytes(agy_dir, cid, conv_bytes)
        try:
            call_conv_api(addr, csrf, "DeleteConversation", {"conversationId": cid})
            deleted.append(cid)
            freed_bytes += est_bytes
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            failed.append({"id": cid, "reason": f"delete_error:{exc}"})

    print(json.dumps({"deleted": deleted, "skipped": skipped, "failed": failed, "freed_bytes": freed_bytes}, ensure_ascii=False, indent=2))
    return 0


def delete_residuals(agy_dir: Path, categories_csv: str) -> int:
    cats = [c.strip() for c in categories_csv.split(",") if c.strip()]
    if not cats or any(c not in RESIDUAL_CATEGORIES for c in cats):
        print(
            json.dumps({"error": f"--categories 僅允許：{','.join(RESIDUAL_CATEGORIES)}"}, ensure_ascii=False),
            file=sys.stderr,
        )
        return 2

    disk_cids, _ = scan_disk_conversations(agy_dir)
    residuals = scan_residual_items(agy_dir, disk_cids)
    expected_dirs = {
        "brain": (agy_dir / "brain").resolve(),
        "annotations": (agy_dir / "annotations").resolve(),
        "chapter_titles": (agy_dir / "chapter_titles").resolve(),
        "crashes": (agy_dir / "crashes").resolve(),
    }

    deleted = []
    skipped = []
    failed = []
    freed_bytes = 0
    for cat in cats:
        base_dir = expected_dirs[cat]
        for item in residuals[cat]:
            target = Path(item["path"])
            if item["id"] in disk_cids or is_link_or_junction(target):
                skipped.append({"category": cat, "path": item["path"], "reason": "guard_blocked"})
                continue
            try:
                if target.resolve().parent != base_dir:
                    skipped.append({"category": cat, "path": item["path"], "reason": "parent_mismatch"})
                    continue
                if cat == "brain":
                    shutil.rmtree(target)
                else:
                    target.unlink()
                deleted.append({"category": cat, "name": item["name"], "bytes": item["bytes"]})
                freed_bytes += item["bytes"]
            except OSError as exc:
                failed.append({"category": cat, "path": item["path"], "reason": str(exc)})

    print(json.dumps({"deleted": deleted, "skipped": skipped, "failed": failed, "freed_bytes": freed_bytes}, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="唯讀掃描與安全清理 Antigravity 孤兒檔案")
    parser.add_argument("--agy-dir", default=default_agy_dir(), help="Antigravity 資料目錄")
    parser.add_argument("--current-id", default=os.environ.get("ANTIGRAVITY_CONVERSATION_ID", ""), help="目前對話 ID（排除刪除）")
    parser.add_argument("--no-api", action="store_true", help="停用本機 ConversationService 查詢（僅供唯讀檢視）")
    parser.add_argument("--delete-orphan-subagents", action="store_true", help="經三重覆核後透過 DeleteConversation 刪除孤兒 Subagent")
    parser.add_argument("--all-idle", action="store_true", help="搭配 --delete-orphan-subagents 刪除所有 RUN_STATE_IDLE 孤兒")
    parser.add_argument("--ids", default="", help="搭配 --delete-orphan-subagents 指定逗號分隔之對話 ID")
    parser.add_argument("--delete-residuals", action="store_true", help="刪除純磁碟孤兒殘留（無對應 .db）")
    parser.add_argument("--categories", default="", help="搭配 --delete-residuals 指定 brain,annotations,chapter_titles,crashes")
    args = parser.parse_args()

    agy_dir = Path(args.agy_dir)
    current_cid = args.current_id.strip().lower()
    if args.delete_orphan_subagents:
        return delete_orphan_subagents(agy_dir, current_cid, args.ids, args.all_idle, not args.no_api)
    if args.delete_residuals:
        return delete_residuals(agy_dir, args.categories)

    result = scan_all(agy_dir, current_cid, not args.no_api)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
