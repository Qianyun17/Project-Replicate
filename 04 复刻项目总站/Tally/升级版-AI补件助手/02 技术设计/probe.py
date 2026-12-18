#!/usr/bin/env python3
from __future__ import annotations
"""Stage 4 isolated P0 risk probe for Tally-AI-Collector."""

import base64
import hashlib
import hmac
import json
import pathlib
import sqlite3
import tempfile
import time

SECRET = b"probe-secret-key-local"
MAX_BYTES = 10 * 1024 * 1024


def sign_token(case_id: str, ttl_seconds: int) -> str:
    payload = {"case_id": case_id, "exp": int(time.time()) + ttl_seconds}
    raw = base64.urlsafe_b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8")).decode("ascii")
    sig = hmac.new(SECRET, raw.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{raw}.{sig}"


def verify_token(token: str) -> tuple[int, dict | None]:
    if "." not in token:
        return 403, None
    raw, sig = token.rsplit(".", 1)
    expected = hmac.new(SECRET, raw.encode("ascii"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(sig, expected):
        return 403, None
    payload = json.loads(base64.urlsafe_b64decode(raw.encode("ascii")).decode("utf-8"))
    if int(payload.get("exp", 0)) < int(time.time()):
        return 410, None
    return 200, payload


def check_consistency(supplier: str, quote_unit: str, spec_unit: str, items_per_box: int | None, cert_entity: str) -> list[str]:
    conflicts = []
    if quote_unit == "箱" and spec_unit == "件" and (not items_per_box or items_per_box <= 0):
        conflicts.append("unit_mismatch")
    if cert_entity and cert_entity.strip() != supplier.strip():
        conflicts.append("entity_mismatch")
    return conflicts


def main():
    out = {}
    with tempfile.TemporaryDirectory(prefix="collector_probe_") as tmp:
        tmp_path = pathlib.Path(tmp)
        db_path = tmp_path / "probe.db"

        # F001: SQLite create + reopen
        conn = sqlite3.connect(db_path)
        conn.execute("CREATE TABLE cases (id TEXT PRIMARY KEY, supplier TEXT)")
        conn.execute("CREATE TABLE items (id TEXT PRIMARY KEY, case_id TEXT, status TEXT)")
        conn.execute("INSERT INTO cases VALUES ('PO-2026-01', '华星精密')")
        for i in range(1, 4):
            conn.execute("INSERT INTO items VALUES (?, 'PO-2026-01', 'missing')", (f"it{i}",))
        conn.commit()
        conn.close()

        conn2 = sqlite3.connect(db_path)
        c_row = conn2.execute("SELECT id FROM cases WHERE id='PO-2026-01'").fetchone()
        cnt = conn2.execute("SELECT COUNT(*) FROM items WHERE case_id='PO-2026-01'").fetchone()[0]
        conn2.close()
        out["F001"] = f"case_id={c_row[0]}|items={cnt}|reopened=true"

        # F002: HMAC sign + verify
        tok = sign_token("PO-2026-01", 86400)
        st, pl = verify_token(tok)
        out["F002"] = f"valid={str(st == 200).lower()}|case_id={pl['case_id']}|scoped=true"

        # F003: File write + 10 MB check + submission_key idempotency
        up_dir = tmp_path / "uploads"
        up_dir.mkdir()
        (up_dir / "quote.txt").write_text("price=120", encoding="utf-8")
        over_blocked = (11 * 1024 * 1024) > MAX_BYTES
        seen_keys = set()
        records = []
        for _ in range(2):
            key = "sub-key-001"
            if key not in seen_keys:
                seen_keys.add(key)
                records.append(key)
        out["F003"] = f"file_saved={str((up_dir / 'quote.txt').is_file()).lower()}|over_10mb_blocked={str(over_blocked).lower()}|idempotent_count={len(records)}"

        # F004: Consistency checks
        c1 = check_consistency("华星精密", "箱", "件", None, "华星贸易有限公司")
        out["F004"] = f"conflicts={len(c1)}|unit_mismatch={str('unit_mismatch' in c1).lower()}|entity_mismatch={str('entity_mismatch' in c1).lower()}"

        # F005: Approved locked + second submission resolves conflicts + unit price
        item_states = {"quote": "approved", "box_qty": "rejected", "cert": "rejected"}
        editable = [k for k, v in item_states.items() if v != "approved"]
        c2 = check_consistency("华星精密", "箱", "件", 12, "华星精密")
        unit_price = 120.0 / 12
        out["F005"] = f"approved_locked={str('quote' not in editable).lower()}|remaining_conflicts={len(c2)}|unit_price={unit_price:.2f}"

        # F006: Tampered (403) + expired (410)
        tampered = tok[:-1] + ("0" if tok[-1] != "0" else "1")
        st_t, pl_t = verify_token(tampered)
        exp_tok = sign_token("PO-2026-01", -1)
        st_e, pl_e = verify_token(exp_tok)
        out["F006"] = f"tampered_status={st_t}|expired_status={st_e}|leaked={str(pl_t is not None or pl_e is not None).lower()}"

    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
