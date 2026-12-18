"""Isolated risk engine for OpenRefine stage-4 probes. Not product source."""

from __future__ import annotations

import csv
import io
import json
import re
import sqlite3
import threading
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class ProjectStore:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self.history: list[tuple[str, object]] = []

    def _path(self, name: str) -> Path:
        safe = re.sub(r"[^\w.\-]+", "_", name.strip()) or "project"
        return self.root / f"{safe}.json"

    def create(self, name: str, columns: list[str], rows: list[list[str]], meta=None):
        data = {
            "name": name,
            "columns": list(columns),
            "rows": [list(map(str, r)) for r in rows],
            "meta": dict(meta or {}),
        }
        self._path(name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        self.history.append(("create", name))
        return data

    def load(self, name: str):
        return json.loads(self._path(name).read_text(encoding="utf-8"))

    def save(self, data: dict):
        name = data["name"]
        self._path(name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        self.history.append(("save", name))

    def rename(self, old: str, new: str):
        data = self.load(old)
        self._path(old).unlink()
        data["name"] = new
        self.save(data)
        self.history.append(("rename", (old, new)))
        return data

    def delete(self, name: str):
        self._path(name).unlink(missing_ok=True)
        self.history.append(("delete", name))

    def list_names(self):
        return sorted(p.stem for p in self.root.glob("*.json"))


def parse_csv(text: str, header=True):
    reader = csv.reader(io.StringIO(text))
    rows = [list(r) for r in reader]
    if not rows:
        return [], []
    if header:
        return rows[0], rows[1:]
    width = max(len(r) for r in rows)
    cols = [f"Column {i+1}" for i in range(width)]
    return cols, [r + [""] * (width - len(r)) for r in rows]


def merge_tables(tables: list[tuple[list[str], list[list[str]]]]):
    cols = list(tables[0][0])
    rows = []
    for c, r in tables:
        if c != cols:
            raise ValueError("schema mismatch")
        rows.extend(r)
    return cols, rows


def text_facet(data: dict, col: str):
    idx = data["columns"].index(col)
    return dict(Counter(row[idx] for row in data["rows"]))


def apply_facet_filter(data: dict, col: str, value: str):
    idx = data["columns"].index(col)
    kept = [row for row in data["rows"] if row[idx] == value]
    return {**data, "rows": kept}


def bulk_replace(data: dict, col: str, old: str, new: str):
    idx = data["columns"].index(col)
    rows = [list(r) for r in data["rows"]]
    for row in rows:
        if row[idx] == old:
            row[idx] = new
    out = {**data, "rows": rows}
    return out


def numeric_facet(data: dict, col: str, low: float, high: float):
    idx = data["columns"].index(col)
    kept = []
    for row in data["rows"]:
        try:
            val = float(row[idx])
        except ValueError:
            continue
        if low <= val <= high:
            kept.append(row)
    return {**data, "rows": kept}


def date_facet(data: dict, col: str, prefix: str):
    idx = data["columns"].index(col)
    kept = [row for row in data["rows"] if str(row[idx]).startswith(prefix)]
    return {**data, "rows": kept}


def custom_facet(data: dict, col: str, mode: str):
    idx = data["columns"].index(col)
    if mode == "blank":
        kept = [row for row in data["rows"] if not str(row[idx]).strip()]
    elif mode == "length>=5":
        kept = [row for row in data["rows"] if len(str(row[idx])) >= 5]
    else:
        raise ValueError(mode)
    return {**data, "rows": kept}


def cluster_key(value: str):
    return re.sub(r"[^a-z0-9]+", "", value.lower())


def cluster_merge(data: dict, col: str, canonical: dict[str, str]):
    idx = data["columns"].index(col)
    rows = [list(r) for r in data["rows"]]
    for row in rows:
        key = cluster_key(row[idx])
        if key in canonical:
            row[idx] = canonical[key]
    return {**data, "rows": rows}


def transform_column(data: dict, col: str, expr: str):
    idx = data["columns"].index(col)
    rows = [list(r) for r in data["rows"]]
    for row in rows:
        value = row[idx]
        if expr == "value.trim()":
            row[idx] = value.strip()
        elif expr == "value.toUppercase()":
            row[idx] = value.upper()
        elif expr.startswith("value + "):
            row[idx] = value + expr.split("value + ", 1)[1].strip().strip("'\"")
        else:
            raise ValueError(expr)
    return {**data, "rows": rows}


def export_tsv(data: dict):
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter="\t")
    writer.writerow(data["columns"])
    writer.writerows(data["rows"])
    return buf.getvalue()


def sql_query_to_table(db_path: Path, query: str):
    conn = sqlite3.connect(db_path)
    try:
        cur = conn.execute(query)
        cols = [d[0] for d in cur.description]
        rows = [list(map(str, r)) for r in cur.fetchall()]
    finally:
        conn.close()
    return cols, rows


class _Handler(BaseHTTPRequestHandler):
    payload = b"openrefine-probe-ok"

    def do_GET(self):
        body = self.payload
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format, *args):
        return


def start_local_ui(host="127.0.0.1", port=0):
    server = ThreadingHTTPServer((host, port), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server
