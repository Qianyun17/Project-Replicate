#!/usr/bin/env python3
from __future__ import annotations
"""Local full-stack HTTP + SQLite + file-storage server for Tally-AI-Collector.

Zero external dependencies (Python 3 standard library only).
Run: python3 -B server.py --port 8766 --data-dir ./data
"""

import argparse
import base64
import csv
import hashlib
import hmac
import http.server
import io
import json
import mimetypes
import os
import pathlib
import shutil
import socketserver
import sqlite3
import subprocess
import tempfile
import time
import urllib.parse
import uuid

MAX_FILE_BYTES = 10 * 1024 * 1024
GROK_BIN = os.environ.get("GROK_BIN") or shutil.which("grok") or str(pathlib.Path.home() / ".grok/bin/grok")
APP_DIR = pathlib.Path(__file__).resolve().parent

DEFAULT_TEMPLATES = [
    {
        "id": "tpl_procurement",
        "name": "采购供应商资料收集",
        "scenario": "procurement",
        "description": "收齐供应商报价、包装规格和质检证书，自动检出箱/件单位矛盾与证书主体名称不一致。",
        "items": [
            {"key": "quote", "label": "报价单（含报价与报价单位）", "required": True, "kind": "quote"},
            {"key": "spec", "label": "包装规格（含规格单位与每箱数量）", "required": True, "kind": "spec"},
            {"key": "cert", "label": "质检证书（含证书主体与附件）", "required": True, "kind": "cert"},
        ],
    },
    {
        "id": "tpl_aftersales",
        "name": "配件售后按商品行补图",
        "scenario": "aftersales",
        "description": "客服按工单与商品行生成受限补件入口，多次补图自动归回同一商品行，已通过照片免重交。",
        "items": [
            {"key": "model_info", "label": "车型与年份说明", "required": True, "kind": "text"},
            {"key": "port_photo", "label": "接口近照附件", "required": True, "kind": "file"},
            {"key": "label_photo", "label": "包装条码/铭牌照片", "required": True, "kind": "file"},
        ],
    },
]


class CollectorStore:
    def __init__(self, data_dir: pathlib.Path):
        self.data_dir = data_dir
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.uploads_dir = self.data_dir / "uploads"
        self.uploads_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.data_dir / "collector.db"
        self.secret_path = self.data_dir / ".hmac_secret"
        if self.secret_path.is_file():
            self.secret = self.secret_path.read_bytes()
        else:
            self.secret = os.urandom(32)
            self.secret_path.write_bytes(self.secret)
        self._init_db()

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self):
        with self._conn() as conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS templates (
                    id TEXT PRIMARY KEY,
                    name TEXT UNIQUE NOT NULL,
                    scenario TEXT NOT NULL,
                    description TEXT NOT NULL,
                    items_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS cases (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    counterpart TEXT NOT NULL,
                    scenario TEXT NOT NULL,
                    template_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    fields_json TEXT NOT NULL,
                    conflicts_json TEXT NOT NULL,
                    latest_token TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS case_items (
                    id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL,
                    item_key TEXT NOT NULL,
                    label TEXT NOT NULL,
                    required INTEGER NOT NULL,
                    kind TEXT NOT NULL,
                    status TEXT NOT NULL,
                    value_text TEXT NOT NULL DEFAULT '',
                    note TEXT NOT NULL DEFAULT '',
                    file_id TEXT NOT NULL DEFAULT '',
                    file_name TEXT NOT NULL DEFAULT '',
                    file_size INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS submissions (
                    id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL,
                    submission_key TEXT UNIQUE NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS files (
                    id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL,
                    item_key TEXT NOT NULL,
                    file_name TEXT NOT NULL,
                    file_size INTEGER NOT NULL,
                    mime_type TEXT NOT NULL,
                    rel_path TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS ai_analyses (
                    id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL,
                    model TEXT NOT NULL,
                    request_id TEXT NOT NULL,
                    input_sha256 TEXT NOT NULL,
                    output_sha256 TEXT NOT NULL,
                    result_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
            """)
            now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            for tpl in DEFAULT_TEMPLATES:
                conn.execute(
                    "INSERT OR IGNORE INTO templates (id, name, scenario, description, items_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (tpl["id"], tpl["name"], tpl["scenario"], tpl["description"], json.dumps(tpl["items"], ensure_ascii=False), now),
                )

    def sign_token(self, case_id: str, ttl_seconds: int) -> str:
        payload = {"case_id": case_id, "exp": int(time.time()) + int(ttl_seconds), "nonce": uuid.uuid4().hex[:8]}
        raw = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8")).decode("ascii")
        sig = hmac.new(self.secret, raw.encode("ascii"), hashlib.sha256).hexdigest()
        return f"{raw}.{sig}"

    def verify_token(self, token: str) -> tuple[int, dict | None, str]:
        if not token or "." not in token:
            return 403, None, "无效的访问令牌（签名缺失）"
        raw, sig = token.rsplit(".", 1)
        expected = hmac.new(self.secret, raw.encode("ascii"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return 403, None, "访问令牌签名无效或已被篡改，已拒绝访问"
        try:
            payload = json.loads(base64.urlsafe_b64decode(raw.encode("ascii")).decode("utf-8"))
        except Exception:
            return 403, None, "访问令牌载荷损坏"
        if int(payload.get("exp", 0)) < int(time.time()):
            return 410, None, "此补件链接已过期，请联系发起人重新签发"
        return 200, payload, ""

    def list_templates(self) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute("SELECT * FROM templates ORDER BY created_at ASC").fetchall()
            return [
                {
                    "id": r["id"],
                    "name": r["name"],
                    "scenario": r["scenario"],
                    "description": r["description"],
                    "items": json.loads(r["items_json"]),
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

    def save_template_from_case(self, case_id: str, name: str) -> tuple[int, dict]:
        name = name.strip()
        if not name:
            return 400, {"error": "模板名称不能为空"}
        c = self.get_case(case_id)
        if not c:
            return 404, {"error": "案件不存在"}
        items = [
            {"key": it["item_key"], "label": it["label"], "required": bool(it["required"]), "kind": it["kind"]}
            for it in c["items"]
        ]
        tid = f"tpl_{uuid.uuid4().hex[:8]}"
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        try:
            with self._conn() as conn:
                conn.execute(
                    "INSERT INTO templates (id, name, scenario, description, items_json, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                    (tid, name, c["scenario"], f"由案件 {case_id} 保存的复用审核标准", json.dumps(items, ensure_ascii=False), now),
                )
        except sqlite3.IntegrityError:
            return 409, {"error": f"模板「{name}」已存在"}
        return 201, {"id": tid, "name": name, "scenario": c["scenario"], "items": items}

    def create_case(self, body: dict) -> tuple[int, dict]:
        case_id = str(body.get("id") or "").strip()
        counterpart = str(body.get("counterpart") or "").strip()
        title = str(body.get("title") or "").strip() or f"{case_id} 资料收集"
        template_id = str(body.get("template_id") or "tpl_procurement").strip()
        if not case_id or not counterpart:
            return 400, {"error": "案件号与对象名称不能为空"}

        with self._conn() as conn:
            tpl_row = conn.execute("SELECT * FROM templates WHERE id = ?", (template_id,)).fetchone()
            if not tpl_row:
                return 404, {"error": "所选模板不存在"}
            scenario = tpl_row["scenario"]
            items = json.loads(tpl_row["items_json"])
            now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            try:
                conn.execute(
                    "INSERT INTO cases (id, title, counterpart, scenario, template_id, status, fields_json, conflicts_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (case_id, title, counterpart, scenario, template_id, "待收集", "{}", "[]", now, now),
                )
            except sqlite3.IntegrityError:
                return 409, {"error": f"案件号 {case_id} 已存在"}
            for it in items:
                conn.execute(
                    "INSERT INTO case_items (id, case_id, item_key, label, required, kind, status) VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (f"{case_id}_{it['key']}", case_id, it["key"], it["label"], 1 if it.get("required", True) else 0, it.get("kind", "text"), "missing"),
                )
        return 201, self.get_case(case_id)

    def list_cases(self) -> list[dict]:
        with self._conn() as conn:
            rows = conn.execute("SELECT id FROM cases ORDER BY created_at DESC").fetchall()
            return [self.get_case(r["id"]) for r in rows]

    def get_case(self, case_id: str) -> dict | None:
        with self._conn() as conn:
            r = conn.execute("SELECT * FROM cases WHERE id = ?", (case_id,)).fetchone()
            if not r:
                return None
            items = [
                dict(ir)
                for ir in conn.execute("SELECT * FROM case_items WHERE case_id = ? ORDER BY rowid ASC", (case_id,)).fetchall()
            ]
            subs = [
                {"id": sr["id"], "submission_key": sr["submission_key"], "created_at": sr["created_at"]}
                for sr in conn.execute("SELECT id, submission_key, created_at FROM submissions WHERE case_id = ? ORDER BY created_at ASC", (case_id,)).fetchall()
            ]
            fields = json.loads(r["fields_json"])
            conflicts = json.loads(r["conflicts_json"])
            ai_row = conn.execute(
                "SELECT * FROM ai_analyses WHERE case_id = ? ORDER BY created_at DESC LIMIT 1",
                (case_id,),
            ).fetchone()
            latest_ai = None
            if ai_row:
                latest_ai = {
                    "id": ai_row["id"],
                    "model": ai_row["model"],
                    "request_id": ai_row["request_id"],
                    "input_sha256": ai_row["input_sha256"],
                    "output_sha256": ai_row["output_sha256"],
                    "result": json.loads(ai_row["result_json"]),
                    "created_at": ai_row["created_at"],
                }
            return {
                "id": r["id"],
                "title": r["title"],
                "counterpart": r["counterpart"],
                "scenario": r["scenario"],
                "template_id": r["template_id"],
                "status": r["status"],
                "fields": fields,
                "conflicts": conflicts,
                "latest_token": r["latest_token"],
                "latest_ai": latest_ai,
                "items": items,
                "submissions": subs,
                "created_at": r["created_at"],
                "updated_at": r["updated_at"],
            }

    def issue_token(self, case_id: str, ttl_seconds: int = 86400) -> tuple[int, dict]:
        c = self.get_case(case_id)
        if not c:
            return 404, {"error": "案件不存在"}
        tok = self.sign_token(case_id, ttl_seconds)
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        with self._conn() as conn:
            conn.execute("UPDATE cases SET latest_token = ?, updated_at = ? WHERE id = ?", (tok, now, case_id))
        return 200, {"case_id": case_id, "token": tok, "ttl_seconds": ttl_seconds}

    def run_consistency_checks(self, case_obj: dict) -> list[dict]:
        conflicts = []
        fields = case_obj["fields"]
        items_by_key = {it["item_key"]: it for it in case_obj["items"]}

        # Check missing required items (ignoring approved or exception items)
        for it in case_obj["items"]:
            if it["required"] and it["status"] in ("missing", "rejected"):
                conflicts.append({
                    "code": f"missing_{it['item_key']}",
                    "item_key": it["item_key"],
                    "message": f"缺少或待补交：{it['label']}" + (f"（退回原因：{it['note']}）" if it["note"] else ""),
                })

        if case_obj["scenario"] == "procurement":
            quote_unit = str(fields.get("quote_unit") or "").strip()
            spec_unit = str(fields.get("spec_unit") or "").strip()
            per_box = fields.get("items_per_box")
            try:
                per_box_num = float(per_box) if per_box not in (None, "") else 0.0
            except ValueError:
                per_box_num = 0.0

            spec_item = items_by_key.get("spec", {})
            if quote_unit == "箱" and spec_unit == "件" and per_box_num <= 0 and spec_item.get("status") != "exception":
                conflicts.append({
                    "code": "unit_mismatch",
                    "item_key": "spec",
                    "message": "单位矛盾：报价按箱、规格按件，需追问每箱数量",
                })

            cert_entity = str(fields.get("cert_entity") or "").strip()
            cert_item = items_by_key.get("cert", {})
            if cert_entity and cert_entity != case_obj["counterpart"].strip() and cert_item.get("status") != "exception":
                conflicts.append({
                    "code": "entity_mismatch",
                    "item_key": "cert",
                    "message": f"主体不一致：证书主体{cert_entity}与供应商{case_obj['counterpart']}不符",
                })

        return conflicts

    def get_portal_view(self, token: str) -> tuple[int, dict]:
        code, payload, err = self.verify_token(token)
        if code != 200 or not payload:
            return code, {"error": err}
        c = self.get_case(payload["case_id"])
        if not c:
            return 404, {"error": "对应案件不存在"}
        return 200, {
            "case_id": c["id"],
            "title": c["title"],
            "counterpart": c["counterpart"],
            "scenario": c["scenario"],
            "status": c["status"],
            "fields": c["fields"],
            "conflicts": c["conflicts"],
            "items": [
                {
                    "item_key": it["item_key"],
                    "label": it["label"],
                    "required": bool(it["required"]),
                    "kind": it["kind"],
                    "status": it["status"],
                    "locked": it["status"] in ("approved", "exception"),
                    "note": it["note"],
                    "value_text": it["value_text"],
                    "file_name": it["file_name"],
                }
                for it in c["items"]
            ],
        }

    def submit_portal(self, body: dict) -> tuple[int, dict]:
        token = str(body.get("token") or "")
        code, payload, err = self.verify_token(token)
        if code != 200 or not payload:
            return code, {"error": err}
        case_id = payload["case_id"]
        c = self.get_case(case_id)
        if not c:
            return 404, {"error": "案件不存在"}

        sub_key = str(body.get("submission_key") or uuid.uuid4().hex).strip()
        with self._conn() as conn:
            existing = conn.execute("SELECT id FROM submissions WHERE submission_key = ?", (sub_key,)).fetchone()
            if existing:
                return 200, {"idempotent": True, "case": self.get_case(case_id)}

        # Validate uploaded files size <= 10 MB
        files_in = body.get("files") or {}
        saved_files = {}
        for item_key, fmeta in files_in.items():
            if not fmeta or not fmeta.get("name"):
                continue
            b64 = fmeta.get("content_base64") or ""
            raw_bytes = base64.b64decode(b64) if b64 else b""
            declared_size = int(fmeta.get("size") or len(raw_bytes))
            if max(declared_size, len(raw_bytes)) > MAX_FILE_BYTES:
                return 413, {"error": f"文件 {fmeta['name']} 超过 10 MB 限制"}
            saved_files[item_key] = (fmeta["name"], raw_bytes, fmeta.get("mime_type") or "application/octet-stream")

        # Merge fields without overwriting locked/approved items
        items_by_key = {it["item_key"]: it for it in c["items"]}
        new_fields = dict(c["fields"])
        incoming_fields = body.get("fields") or {}
        for fk, fv in incoming_fields.items():
            if fk in ("quote_price", "quote_unit") and items_by_key.get("quote", {}).get("status") == "approved":
                continue
            if fv is not None and str(fv).strip() != "":
                new_fields[fk] = fv

        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        case_upload_dir = self.uploads_dir / case_id
        case_upload_dir.mkdir(parents=True, exist_ok=True)

        with self._conn() as conn:
            # Save files and update non-locked items
            for item_key, (fname, raw_bytes, mime) in saved_files.items():
                it = items_by_key.get(item_key)
                if not it or it["status"] in ("approved", "exception"):
                    continue
                fid = f"f_{uuid.uuid4().hex[:10]}"
                safe_name = pathlib.Path(fname).name
                disk_path = case_upload_dir / f"{fid}_{safe_name}"
                disk_path.write_bytes(raw_bytes)
                rel_path = str(disk_path.relative_to(self.data_dir))
                conn.execute(
                    "INSERT INTO files (id, case_id, item_key, file_name, file_size, mime_type, rel_path, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (fid, case_id, item_key, safe_name, len(raw_bytes), mime, rel_path, now),
                )
                conn.execute(
                    "UPDATE case_items SET status = 'submitted', file_id = ?, file_name = ?, file_size = ?, note = '' WHERE case_id = ? AND item_key = ?",
                    (fid, safe_name, len(raw_bytes), case_id, item_key),
                )

            # Update text/field-driven items if provided and not locked
            item_values = body.get("item_values") or {}
            for item_key, val_text in item_values.items():
                it = items_by_key.get(item_key)
                if not it or it["status"] in ("approved", "exception"):
                    continue
                if str(val_text).strip():
                    conn.execute(
                        "UPDATE case_items SET status = 'submitted', value_text = ?, note = '' WHERE case_id = ? AND item_key = ?",
                        (str(val_text).strip(), case_id, item_key),
                    )

            # For procurement fields, mark quote/spec/cert submitted when corresponding fields arrive
            if c["scenario"] == "procurement":
                if new_fields.get("quote_price") and items_by_key.get("quote", {}).get("status") not in ("approved", "exception"):
                    conn.execute(
                        "UPDATE case_items SET status = 'submitted', value_text = ?, note = '' WHERE case_id = ? AND item_key = 'quote'",
                        (f"{new_fields.get('quote_price')} 元/{new_fields.get('quote_unit', '件')}", case_id),
                    )
                if (new_fields.get("spec_unit") or new_fields.get("items_per_box")) and items_by_key.get("spec", {}).get("status") not in ("approved", "exception"):
                    pb = new_fields.get("items_per_box")
                    txt = f"规格单位:{new_fields.get('spec_unit', '')}" + (f" | 每箱:{pb}件" if pb else "")
                    conn.execute(
                        "UPDATE case_items SET status = 'submitted', value_text = ?, note = '' WHERE case_id = ? AND item_key = 'spec'",
                        (txt, case_id),
                    )
                if new_fields.get("cert_entity") and items_by_key.get("cert", {}).get("status") not in ("approved", "exception"):
                    conn.execute(
                        "UPDATE case_items SET status = 'submitted', value_text = ?, note = '' WHERE case_id = ? AND item_key = 'cert'",
                        (f"证书主体:{new_fields.get('cert_entity')}", case_id),
                    )

            conn.execute(
                "INSERT INTO submissions (id, case_id, submission_key, payload_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (f"sub_{uuid.uuid4().hex[:8]}", case_id, sub_key, json.dumps({"fields": incoming_fields}, ensure_ascii=False), now),
            )
            conn.execute(
                "UPDATE cases SET fields_json = ?, updated_at = ? WHERE id = ?",
                (json.dumps(new_fields, ensure_ascii=False), now, case_id),
            )

        updated = self.get_case(case_id)
        conflicts = self.run_consistency_checks(updated)
        new_status = "待复核/存在疑点" if conflicts else "待复核"
        with self._conn() as conn:
            conn.execute(
                "UPDATE cases SET conflicts_json = ?, status = ?, updated_at = ? WHERE id = ?",
                (json.dumps(conflicts, ensure_ascii=False), new_status, now, case_id),
            )
        return 200, {"idempotent": False, "case": self.get_case(case_id)}

    def review_case(self, case_id: str, body: dict) -> tuple[int, dict]:
        c = self.get_case(case_id)
        if not c:
            return 404, {"error": "案件不存在"}
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        action = str(body.get("action") or "")

        with self._conn() as conn:
            if action == "item":
                item_key = str(body.get("item_key") or "")
                decision = str(body.get("decision") or "")  # approved | rejected | exception
                note = str(body.get("note") or "").strip()
                if decision not in ("approved", "rejected", "exception"):
                    return 400, {"error": "无效裁决状态"}
                conn.execute(
                    "UPDATE case_items SET status = ?, note = ? WHERE case_id = ? AND item_key = ?",
                    (decision, note, case_id, item_key),
                )
            elif action == "archive":
                # Re-run checks first
                conflicts = self.run_consistency_checks(self.get_case(case_id))
                if conflicts:
                    return 400, {"error": "存在未解决冲突或缺失项，请先补件或标记特批例外", "conflicts": conflicts}
                conn.execute(
                    "UPDATE case_items SET status = 'approved' WHERE case_id = ? AND status = 'submitted'",
                    (case_id,),
                )
                conn.execute("UPDATE cases SET status = '已归档', conflicts_json = '[]', updated_at = ? WHERE id = ?", (now, case_id))
                return 200, self.get_case(case_id)
            else:
                return 400, {"error": "未知审核动作"}

        updated = self.get_case(case_id)
        conflicts = self.run_consistency_checks(updated)
        st = "待补件" if any(it["status"] == "rejected" for it in updated["items"]) else ("待复核/存在疑点" if conflicts else "待复核")
        with self._conn() as conn:
            conn.execute(
                "UPDATE cases SET conflicts_json = ?, status = ?, updated_at = ? WHERE id = ?",
                (json.dumps(conflicts, ensure_ascii=False), st, now, case_id),
            )
        return 200, self.get_case(case_id)

    def get_compare_rows(self) -> list[dict]:
        rows = []
        for c in self.list_cases():
            if c["scenario"] != "procurement":
                continue
            f = c["fields"]
            q_price = f.get("quote_price")
            q_unit = f.get("quote_unit") or ""
            per_box = f.get("items_per_box")
            unit_price_str = "待补每箱数量"
            try:
                p_num = float(q_price)
                if q_unit == "件":
                    unit_price_str = f"{p_num:.2f}"
                elif q_unit == "箱" and per_box not in (None, "") and float(per_box) > 0:
                    unit_price_str = f"{p_num / float(per_box):.2f}"
            except (TypeError, ValueError):
                unit_price_str = "待报价"
            rows.append({
                "case_id": c["id"],
                "counterpart": c["counterpart"],
                "status": c["status"],
                "quote_price": "" if q_price is None else str(q_price),
                "quote_unit": q_unit,
                "items_per_box": "" if per_box is None else str(per_box),
                "unit_price_per_piece": unit_price_str,
                "cert_entity": str(f.get("cert_entity") or ""),
                "conflicts_count": len(c["conflicts"]),
            })
        return rows

    def serialize_compare_csv(self) -> str:
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\r\n")
        writer.writerow(["case_id", "supplier", "status", "quote_price", "quote_unit", "items_per_box", "unit_price_per_piece", "cert_entity", "conflicts_count"])
        for r in self.get_compare_rows():
            writer.writerow([
                r["case_id"], r["counterpart"], r["status"], r["quote_price"],
                r["quote_unit"], r["items_per_box"], r["unit_price_per_piece"],
                r["cert_entity"], r["conflicts_count"],
            ])
        return buf.getvalue()

    def get_file(self, file_id: str) -> tuple[pathlib.Path, str, str] | None:
        with self._conn() as conn:
            r = conn.execute("SELECT * FROM files WHERE id = ?", (file_id,)).fetchone()
            if not r:
                return None
            p = self.data_dir / r["rel_path"]
            if not p.is_file():
                return None
            return p, r["file_name"], r["mime_type"]

    def run_ai_analysis(self, case_id: str) -> tuple[int, dict]:
        c = self.get_case(case_id)
        if not c:
            return 404, {"error": "案件不存在"}
        if not pathlib.Path(GROK_BIN).exists():
            return 503, {"error": f"未找到本机 Grok CLI：{GROK_BIN}"}

        # Collect uploaded text excerpts (up to 8 KB per file)
        file_snippets = []
        for it in c["items"]:
            if it["file_id"]:
                found = self.get_file(it["file_id"])
                if found:
                    fpath, fname, _ = found
                    try:
                        txt = fpath.read_bytes()[:8192].decode("utf-8", errors="replace")
                    except Exception:
                        txt = "<binary file>"
                    file_snippets.append({"item": it["label"], "file_name": fname, "content": txt})

        prompt_payload = {
            "case_id": c["id"],
            "counterpart": c["counterpart"],
            "scenario": c["scenario"],
            "structured_fields": c["fields"],
            "items": [{"key": it["item_key"], "label": it["label"], "status": it["status"], "value": it["value_text"]} for it in c["items"]],
            "uploaded_files": file_snippets,
        }
        prompt_text = (
            "你是采购与售后资料核验助手。请仔细阅读下面案件数据与上传文件原文，提取关键事实并指出所有缺失、矛盾、主体不一致或过期风险（仅提疑点和建议追问，不自动判责）。\n"
            "请严格只输出一个合法 JSON 对象，字段如下：\n"
            '{"extracted": {"quote_price": "", "quote_unit": "", "spec_unit": "", "items_per_box": "", "cert_entity": "", "cert_expiry": ""}, '
            '"issues": ["逐条列出具体矛盾、缺失或过期风险"], '
            '"followup_message": "给供应商或客户的简短精准追问话术", '
            '"human_review_required": true}\n\n'
            f"案件与上传材料：\n{json.dumps(prompt_payload, ensure_ascii=False, indent=2)}"
        )
        sys_prompt = "You are a strict document verification assistant. Reply ONLY with a single valid UTF-8 JSON object without markdown code fences."

        with tempfile.TemporaryDirectory(prefix="grok_ai_cwd_") as empty_cwd:
            proc = subprocess.run(
                [
                    GROK_BIN,
                    "-p", prompt_text,
                    "--cwd", empty_cwd,
                    "--system-prompt-override", sys_prompt,
                    "--output-format", "json",
                    "--no-memory",
                    "--no-plan",
                    "--no-subagents",
                    "--disable-web-search",
                    "--tools", "",
                ],
                capture_output=True,
                text=True,
                timeout=90,
            )
        if proc.returncode != 0:
            return 502, {"error": f"Grok 调用失败（退出码 {proc.returncode}）: {(proc.stderr or proc.stdout).strip()[:300]}"}

        raw_out = proc.stdout.strip()
        # Strip trailing status line like 'Finishing session…' if present
        last_brace = raw_out.rfind("}")
        if last_brace < 0:
            return 502, {"error": "Grok 返回非 JSON 输出"}
        envelope = json.loads(raw_out[: last_brace + 1])
        model_text = str(envelope.get("result") or envelope.get("text") or "").strip()
        # Strip optional markdown json fences
        if model_text.startswith("```"):
            lines = model_text.splitlines()
            if lines and lines[0].startswith("```"):
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            model_text = "\n".join(lines).strip()
        try:
            parsed_result = json.loads(model_text)
        except Exception:
            parsed_result = {"raw_text": model_text, "issues": [], "followup_message": model_text, "human_review_required": True}

        models_used = list((envelope.get("modelUsage") or {}).keys())
        model_name = models_used[0] if models_used else "grok-build"
        req_id = str(envelope.get("request_id") or envelope.get("requestId") or envelope.get("session_id") or uuid.uuid4().hex)
        in_sha = hashlib.sha256(prompt_text.encode("utf-8")).hexdigest()
        out_sha = hashlib.sha256(model_text.encode("utf-8")).hexdigest()
        aid = f"ai_{uuid.uuid4().hex[:8]}"
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

        with self._conn() as conn:
            conn.execute(
                "INSERT INTO ai_analyses (id, case_id, model, request_id, input_sha256, output_sha256, result_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (aid, case_id, model_name, req_id, in_sha, out_sha, json.dumps(parsed_result, ensure_ascii=False), now),
            )
        return 200, {
            "id": aid,
            "case_id": case_id,
            "model": model_name,
            "request_id": req_id,
            "input_sha256": in_sha,
            "output_sha256": out_sha,
            "result": parsed_result,
            "created_at": now,
        }


def make_handler(store: CollectorStore):
    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _send_json(self, status: int, data):
            raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0:
                return {}
            raw = self.rfile.read(length)
            return json.loads(raw.decode("utf-8"))

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            qs = urllib.parse.parse_qs(parsed.query)

            if path == "/api/health":
                return self._send_json(200, {"ok": True})
            if path == "/api/templates":
                return self._send_json(200, {"templates": store.list_templates()})
            if path == "/api/cases":
                return self._send_json(200, {"cases": store.list_cases()})
            if path.startswith("/api/cases/") and path.endswith("/archive.json"):
                cid = urllib.parse.unquote(path[len("/api/cases/"):-len("/archive.json")])
                c = store.get_case(cid)
                if not c:
                    return self._send_json(404, {"error": "案件不存在"})
                return self._send_json(200, {"archive": c, "compare": [r for r in store.get_compare_rows() if r["case_id"] == cid]})
            if path.startswith("/api/cases/"):
                cid = urllib.parse.unquote(path[len("/api/cases/"):])
                c = store.get_case(cid)
                return self._send_json(200 if c else 404, c or {"error": "案件不存在"})
            if path == "/api/portal":
                tok = (qs.get("token") or [""])[0]
                st, data = store.get_portal_view(tok)
                return self._send_json(st, data)
            if path == "/api/compare":
                return self._send_json(200, {"rows": store.get_compare_rows()})
            if path == "/api/compare.csv":
                csv_bytes = store.serialize_compare_csv().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", 'attachment; filename="comparison.csv"')
                self.send_header("Content-Length", str(len(csv_bytes)))
                self.end_headers()
                self.wfile.write(csv_bytes)
                return
            if path.startswith("/api/files/"):
                fid = urllib.parse.unquote(path[len("/api/files/"):])
                found = store.get_file(fid)
                if not found:
                    return self._send_json(404, {"error": "文件不存在"})
                fpath, fname, mime = found
                raw = fpath.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Disposition", f'attachment; filename="{fname}"')
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)
                return

            # Static frontend files
            rel = "index.html" if path in ("/", "") else path.lstrip("/")
            target = (APP_DIR / rel).resolve()
            if not str(target).startswith(str(APP_DIR)) or not target.is_file():
                self.send_error(404, "Not Found")
                return
            raw = target.read_bytes()
            ctype, _ = mimetypes.guess_type(str(target))
            self.send_response(200)
            self.send_header("Content-Type", f"{ctype or 'application/octet-stream'}; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def do_POST(self):
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            try:
                body = self._read_json()
            except Exception:
                return self._send_json(400, {"error": "非法 JSON 请求体"})

            if path == "/api/cases":
                st, data = store.create_case(body)
                return self._send_json(st, data)
            if path == "/api/templates":
                st, data = store.save_template_from_case(str(body.get("case_id") or ""), str(body.get("name") or ""))
                return self._send_json(st, data)
            if path.startswith("/api/cases/") and path.endswith("/token"):
                cid = urllib.parse.unquote(path[len("/api/cases/"):-len("/token")])
                ttl = int(body.get("ttl_seconds") if body.get("ttl_seconds") is not None else 86400)
                st, data = store.issue_token(cid, ttl)
                return self._send_json(st, data)
            if path.startswith("/api/cases/") and path.endswith("/review"):
                cid = urllib.parse.unquote(path[len("/api/cases/"):-len("/review")])
                st, data = store.review_case(cid, body)
                return self._send_json(st, data)
            if path.startswith("/api/cases/") and path.endswith("/ai-analyze"):
                cid = urllib.parse.unquote(path[len("/api/cases/"):-len("/ai-analyze")])
                st, data = store.run_ai_analysis(cid)
                return self._send_json(st, data)
            if path == "/api/portal/submit":
                st, data = store.submit_portal(body)
                return self._send_json(st, data)

            self._send_json(404, {"error": "未知接口"})

    return Handler


def main():
    parser = argparse.ArgumentParser(description="Tally-AI-Collector local server")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8766)
    parser.add_argument("--data-dir", default=str(APP_DIR / "data"))
    args = parser.parse_args()

    store = CollectorStore(pathlib.Path(args.data_dir))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer((args.host, args.port), make_handler(store))
    print(f"Tally-AI-Collector listening on http://{args.host}:{args.port}/", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
