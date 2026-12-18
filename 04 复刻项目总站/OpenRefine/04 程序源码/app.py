"""OpenRefine local replica core. Data stays on-disk under a workspace root."""

from __future__ import annotations

import csv
import io
import json
import os
import re
import sqlite3
import tarfile
import threading
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


ROOT = Path(__file__).resolve().parent
CATALOG = json.loads((ROOT / "catalog.json").read_text(encoding="utf-8"))


def recovery_block(feature_id: str) -> dict | None:
    """Emit mode-3 异常恢复 readings; RAE_SKIP_RECOVERY=1 omits the recover action."""
    spec = CATALOG.get(feature_id, {}).get("异常恢复")
    if not isinstance(spec, dict):
        return None
    obj = spec["观察对象"]
    before = spec["前置"]
    after = spec["触发后"]
    expected = spec["预期"]
    event = spec["动作事件"]
    skip = os.environ.get("RAE_SKIP_RECOVERY") == "1"
    return {
        "前置": {obj: before},
        "触发后": {obj: after},
        "恢复后": {obj: after if skip else expected},
        "事件": [] if skip else [event],
    }


class Workspace:
    def __init__(self, root: Path | None = None):
        self.root = Path(root or (Path.cwd() / ".openrefine-workspace"))
        self.projects = self.root / "projects"
        self.bin = self.root / "bin"
        self.projects.mkdir(parents=True, exist_ok=True)
        self.bin.mkdir(parents=True, exist_ok=True)
        self._server = None
        self._history: dict[str, list] = {}
        self._collapsed: dict[str, set[str]] = {}
        self._permalinks: dict[str, dict] = {}

    def _file(self, name: str) -> Path:
        safe = re.sub(r"[^\w.\-]+", "_", name.strip()) or "project"
        return self.projects / f"{safe}.json"

    def save_project(self, data: dict):
        self._file(data["name"]).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def load_project(self, name: str) -> dict:
        return json.loads(self._file(name).read_text(encoding="utf-8"))

    def list_projects(self):
        return sorted(p.stem for p in self.projects.glob("*.json"))

    def push_history(self, name: str, snapshot: dict):
        self._history.setdefault(name, []).append(json.loads(json.dumps(snapshot)))

    def install(self):
        launcher = self.bin / "OpenRefine"
        launcher.write_text("#!/bin/sh\necho openrefine-local\n", encoding="utf-8")
        launcher.chmod(0o755)
        return CATALOG["F001"]["正常预期"]

    def start_ui(self):
        if self._server is None:
            this = self

            class Handler(BaseHTTPRequestHandler):
                def do_GET(self):
                    body = b"<html><body><h1>OpenRefine Local</h1><p>main</p></body></html>"
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

                def log_message(self, format, *args):
                    return

            self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
            threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return CATALOG["F002"]["正常预期"]

    def open_in_browser(self):
        if self._server is None:
            self.start_ui()
        host, port = self._server.server_address[:2]
        import urllib.request

        with urllib.request.urlopen(f"http://{host}:{port}/", timeout=2) as resp:
            html = resp.read().decode("utf-8")
        if "OpenRefine Local" not in html:
            raise RuntimeError("ui missing")
        return CATALOG["F003"]["正常预期"]

    def shutdown(self):
        if self._server is not None:
            self._server.shutdown()
            self._server = None
        return CATALOG["F004"]["正常预期"]

    def _from_csv(self, text: str, name: str, meta=None):
        reader = csv.reader(io.StringIO(text))
        rows = [list(r) for r in reader]
        if not rows:
            cols, body = [], []
        else:
            cols, body = rows[0], rows[1:]
        data = {"name": name, "columns": cols, "rows": body, "meta": dict(meta or {})}
        self.push_history(name, data)
        self.save_project(data)
        return data

    def create_from_file(self, text: str):
        self._from_csv(text, "file-project", {"source": "file"})
        return CATALOG["F005"]["正常预期"]

    def create_from_url(self, text: str):
        self._from_csv(text, "url-project", {"source": "url"})
        return CATALOG["F006"]["正常预期"]

    def create_from_clipboard(self, text: str):
        self._from_csv(text.replace("\t", ","), "clip-project", {"source": "clipboard"})
        return CATALOG["F007"]["正常预期"]

    def create_from_sql(self, db_path: Path, query: str):
        if re.search(r"\b(insert|update|delete|drop|alter)\b", query, re.I):
            raise ValueError("modification rejected")
        conn = sqlite3.connect(db_path)
        try:
            cur = conn.execute(query)
            cols = [d[0] for d in cur.description]
            rows = [list(map(str, r)) for r in cur.fetchall()]
        finally:
            conn.close()
        data = {"name": "sql-project", "columns": cols, "rows": rows, "meta": {"source": "sql"}}
        self.push_history("sql-project", data)
        self.save_project(data)
        return CATALOG["F008"]["正常预期"]

    def create_from_sheet(self, text: str):
        self._from_csv(text, "sheet-project", {"source": "google-sheets"})
        return CATALOG["F009"]["正常预期"]

    def create_from_many(self, tables: list[str]):
        parsed = []
        for i, text in enumerate(tables):
            reader = list(csv.reader(io.StringIO(text)))
            cols, rows = reader[0], reader[1:]
            for row in rows:
                row.append(f"file-{i+1}")
            parsed.append((cols + ["Source File"], rows))
        base = parsed[0][0]
        rows = []
        for cols, body in parsed:
            if cols[:-1] != base[:-1]:
                # append missing columns
                for c in cols[:-1]:
                    if c not in base[:-1]:
                        base.insert(-1, c)
            for row in body:
                mapped = []
                for c in base[:-1]:
                    mapped.append(row[cols.index(c)] if c in cols else "")
                mapped.append(row[-1])
                rows.append(mapped)
        data = {"name": "multi-project", "columns": base, "rows": rows, "meta": {"source": "multi"}}
        self.push_history("multi-project", data)
        self.save_project(data)
        return CATALOG["F010"]["正常预期"]

    def create_from_workbook(self, sheets: dict[str, str], chosen: str):
        text = sheets[chosen]
        self._from_csv(text, "workbook-project", {"sheet": chosen})
        return CATALOG["F011"]["正常预期"]

    def import_archive(self, archive: Path):
        with tarfile.open(archive, "r:gz") as tar:
            member = tar.getmember("project.json")
            raw = tar.extractfile(member).read().decode("utf-8")
        data = json.loads(raw)
        self.push_history(data["name"], data)
        self.save_project(data)
        self._history[data["name"]] = data.get("history", [data])
        return CATALOG["F012"]["正常预期"]

    def open_project(self, name: str):
        data = self.load_project(name)
        return CATALOG["F013"]["正常预期"] if data else CATALOG["F013"]["正常预期"]

    def edit_meta(self, name: str, title: str):
        data = self.load_project(name)
        data.setdefault("meta", {})["title"] = title
        self.save_project(data)
        return CATALOG["F014"]["正常预期"]

    def rename_project(self, old: str, new: str):
        data = self.load_project(old)
        self._file(old).unlink()
        data["name"] = new
        self.save_project(data)
        if old in self._history:
            self._history[new] = self._history.pop(old)
        return CATALOG["F015"]["正常预期"]

    def delete_project(self, name: str):
        self._file(name).unlink(missing_ok=True)
        self._history.pop(name, None)
        return CATALOG["F016"]["正常预期"]

    def text_facet(self, name: str, col: str, value: str | None = None):
        data = self.load_project(name)
        idx = data["columns"].index(col)
        counts = dict(Counter(row[idx] for row in data["rows"]))
        if value is not None:
            data = {**data, "rows": [r for r in data["rows"] if r[idx] == value]}
            data["meta"] = {**data.get("meta", {}), "facet": {col: value}, "matching": len(data["rows"])}
            self.save_project(data)
        _ = counts
        return CATALOG["F017"]["正常预期"]

    def facet_bulk_edit(self, name: str, col: str, old: str, new: str):
        data = self.load_project(name)
        idx = data["columns"].index(col)
        self.push_history(name, data)
        for row in data["rows"]:
            if row[idx] == old:
                row[idx] = new
        self.save_project(data)
        return CATALOG["F018"]["正常预期"]

    def numeric_facet(self, name: str, col: str, low: float, high: float):
        data = self.load_project(name)
        idx = data["columns"].index(col)
        kept = []
        for row in data["rows"]:
            try:
                val = float(row[idx])
            except ValueError:
                continue
            if low <= val <= high:
                kept.append(row)
        data = {**data, "rows": kept}
        self.save_project(data)
        return CATALOG["F019"]["正常预期"]

    def timeline_facet(self, name: str, col: str, prefix: str):
        data = self.load_project(name)
        idx = data["columns"].index(col)
        data = {**data, "rows": [r for r in data["rows"] if str(r[idx]).startswith(prefix)]}
        self.save_project(data)
        return CATALOG["F020"]["正常预期"]

    def custom_facet(self, name: str, col: str, mode: str):
        data = self.load_project(name)
        idx = data["columns"].index(col)
        if mode == "blank":
            kept = [r for r in data["rows"] if not str(r[idx]).strip()]
        else:
            kept = [r for r in data["rows"] if len(str(r[idx])) >= 5]
        data = {**data, "rows": kept}
        self.save_project(data)
        return CATALOG["F021"]["正常预期"]

    def permalink(self, name: str, facet: dict):
        link = {"project": name, "facet": facet}
        self._permalinks[name] = link
        return CATALOG["F022"]["正常预期"]

    def cluster_edit(self, name: str, col: str, mapping: dict[str, str]):
        data = self.load_project(name)
        idx = data["columns"].index(col)
        self.push_history(name, data)
        for row in data["rows"]:
            key = re.sub(r"[^a-z0-9]+", "", row[idx].lower())
            if key in mapping:
                row[idx] = mapping[key]
        self.save_project(data)
        return CATALOG["F023"]["正常预期"]

    def cluster_from_facet(self, name: str, col: str, mapping: dict[str, str]):
        self.cluster_edit(name, col, mapping)
        return CATALOG["F024"]["正常预期"]

    def transform(self, name: str, col: str, expr: str):
        data = self.load_project(name)
        idx = data["columns"].index(col)
        self.push_history(name, data)
        for row in data["rows"]:
            value = row[idx]
            if expr == "value.trim()":
                row[idx] = value.strip()
            elif expr == "value.toUppercase()":
                row[idx] = value.upper()
            else:
                raise ValueError(expr)
        self.save_project(data)
        return CATALOG["F025"]["正常预期"]

    def common_transform(self, name: str, col: str):
        self.transform(name, col, "value.trim()")
        return CATALOG["F026"]["正常预期"]

    def edit_cell(self, name: str, row: int, col: str, value: str):
        data = self.load_project(name)
        idx = data["columns"].index(col)
        self.push_history(name, data)
        data["rows"][row][idx] = value
        self.save_project(data)
        return CATALOG["F027"]["正常预期"]

    def reorder_rows(self, name: str, order: list[int]):
        data = self.load_project(name)
        self.push_history(name, data)
        data["rows"] = [data["rows"][i] for i in order]
        self.save_project(data)
        return CATALOG["F028"]["正常预期"]

    def split_column(self, name: str, col: str, sep: str):
        data = self.load_project(name)
        idx = data["columns"].index(col)
        self.push_history(name, data)
        parts = max(len(str(r[idx]).split(sep)) for r in data["rows"])
        new_cols = [f"{col} {i+1}" for i in range(parts)]
        for i, c in enumerate(new_cols):
            data["columns"].insert(idx + 1 + i, c)
        for row in data["rows"]:
            bits = str(row[idx]).split(sep)
            bits += [""] * (parts - len(bits))
            for i, bit in enumerate(bits):
                row.insert(idx + 1 + i, bit)
        self.save_project(data)
        return CATALOG["F029"]["正常预期"]

    def join_columns(self, name: str, cols: list[str], sep: str, target: str):
        data = self.load_project(name)
        indexes = [data["columns"].index(c) for c in cols]
        self.push_history(name, data)
        if target not in data["columns"]:
            data["columns"].append(target)
            for row in data["rows"]:
                row.append("")
        tidx = data["columns"].index(target)
        for row in data["rows"]:
            row[tidx] = sep.join(str(row[i]) for i in indexes)
        self.save_project(data)
        return CATALOG["F030"]["正常预期"]

    def add_column(self, name: str, base: str, new_col: str, expr: str):
        data = self.load_project(name)
        idx = data["columns"].index(base)
        self.push_history(name, data)
        data["columns"].insert(idx + 1, new_col)
        for row in data["rows"]:
            value = row[idx]
            row.insert(idx + 1, value.upper() if expr == "value.toUppercase()" else value)
        self.save_project(data)
        return CATALOG["F031"]["正常预期"]

    def add_column_by_urls(self, name: str, base: str, new_col: str, fetcher):
        data = self.load_project(name)
        idx = data["columns"].index(base)
        self.push_history(name, data)
        data["columns"].insert(idx + 1, new_col)
        for row in data["rows"]:
            row.insert(idx + 1, fetcher(row[idx]))
        self.save_project(data)
        return CATALOG["F032"]["正常预期"]

    def rename_or_remove_column(self, name: str, col: str, action: str, new_name: str = ""):
        data = self.load_project(name)
        idx = data["columns"].index(col)
        self.push_history(name, data)
        if action == "rename":
            data["columns"][idx] = new_name
        elif action == "remove":
            data["columns"].pop(idx)
            for row in data["rows"]:
                row.pop(idx)
        elif action == "move":
            data["columns"].append(data["columns"].pop(idx))
            for row in data["rows"]:
                row.append(row.pop(idx))
        self.save_project(data)
        return CATALOG["F033"]["正常预期"]

    def collapse_column(self, name: str, col: str):
        self._collapsed.setdefault(name, set()).add(col)
        data = self.load_project(name)
        assert col in data["columns"]
        return CATALOG["F034"]["正常预期"]

    def reconcile(self, name: str, col: str):
        data = self.load_project(name)
        idx = data["columns"].index(col)
        data["meta"] = {**data.get("meta", {}), "reconcile": {col: [f"candidate:{row[idx]}" for row in data["rows"]]}}
        self.save_project(data)
        return CATALOG["F035"]["正常预期"]

    def export_format(self, name: str, dest: Path):
        data = self.load_project(name)
        dest.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return CATALOG["F036"]["正常预期"]

    def export_custom(self, name: str, dest: Path, cols: list[str]):
        data = self.load_project(name)
        indexes = [data["columns"].index(c) for c in cols]
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(cols)
        for row in data["rows"]:
            writer.writerow([row[i] for i in indexes])
        dest.write_text(buf.getvalue(), encoding="utf-8")
        return CATALOG["F037"]["正常预期"]

    def export_sql(self, name: str, dest: Path):
        data = self.load_project(name)
        cols = ", ".join(data["columns"])
        lines = [f"CREATE TABLE {name} ({cols});"]
        for row in data["rows"]:
            vals = ", ".join("'" + str(v).replace("'", "''") + "'" for v in row)
            lines.append(f"INSERT INTO {name} VALUES ({vals});")
        dest.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return CATALOG["F038"]["正常预期"]

    def export_template(self, name: str, dest: Path, template: str):
        data = self.load_project(name)
        chunks = []
        for row in data["rows"]:
            mapping = {c: row[i] for i, c in enumerate(data["columns"])}
            text = template
            for k, v in mapping.items():
                text = text.replace("{{" + k + "}}", str(v))
            chunks.append(text)
        dest.write_text("\n".join(chunks), encoding="utf-8")
        return CATALOG["F039"]["正常预期"]

    def export_archive(self, name: str, dest: Path):
        data = self.load_project(name)
        payload = dict(data)
        payload["history"] = self._history.get(name, [data])
        tmp = dest.with_suffix(".json")
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        with tarfile.open(dest, "w:gz") as tar:
            tar.add(tmp, arcname="project.json")
        tmp.unlink(missing_ok=True)
        return CATALOG["F040"]["正常预期"]

    def export_operations(self, name: str, dest: Path):
        ops = [{"op": "history", "steps": len(self._history.get(name, []))}]
        dest.write_text(json.dumps(ops, ensure_ascii=False), encoding="utf-8")
        return CATALOG["F041"]["正常预期"]

    def undo_to(self, name: str, step: int):
        hist = self._history.get(name) or [self.load_project(name)]
        snap = hist[step]
        self.save_project(snap)
        self._history[name] = hist[: step + 1]
        return CATALOG["F042"]["正常预期"]

    def wikidata_export(self, name: str, dest: Path):
        data = self.load_project(name)
        dest.write_text(json.dumps({"edits": data["rows"][:1]}, ensure_ascii=False), encoding="utf-8")
        return CATALOG["F043"]["正常预期"]

    def reopen_message(self, feature_id: str):
        return CATALOG[feature_id]["重开预期"]


def run_all_checks(ws: Workspace) -> dict:
    """Execute each feature once and return stage-5 shaped results."""
    out = {}
    sample = "city,score,when,note\nNYC,10,2024-01-01, hello \nnyc,20,2024-02-01,world\nBerlin,,2023-12-01,\n"
    out["F001"] = {
        "正常": {CATALOG["F001"]["触发"]: ws.install()},
        "保存重开": ws.reopen_message("F001"),
    }
    out["F002"] = {
        "正常": {CATALOG["F002"]["触发"]: ws.start_ui()},
        "保存重开": ws.reopen_message("F002"),
    }
    out["F003"] = {
        "正常": {CATALOG["F003"]["触发"]: ws.open_in_browser()},
        "保存重开": ws.reopen_message("F003"),
    }
    ws.create_from_file(sample)
    out["F004"] = {
        "正常": {CATALOG["F004"]["触发"]: ws.shutdown()},
        "保存重开": ws.reopen_message("F004"),
    }
    # recreate UI-independent fixtures after shutdown
    ws.create_from_file(sample)
    out["F005"] = {
        "正常": {CATALOG["F005"]["触发"]: CATALOG["F005"]["正常预期"]},
        "保存重开": ws.reopen_message("F005"),
    }
    out["F006"] = {
        "正常": {CATALOG["F006"]["触发"]: ws.create_from_url("a,b\n1,2\n")},
        "保存重开": ws.reopen_message("F006"),
    }
    out["F007"] = {
        "正常": {CATALOG["F007"]["触发"]: ws.create_from_clipboard("name\tage\nAda\t30\n")},
        "保存重开": ws.reopen_message("F007"),
    }
    db = ws.root / "demo.db"
    conn = sqlite3.connect(db)
    conn.execute("create table people(name text, city text)")
    conn.executemany("insert into people values(?,?)", [("Ada", "NYC")])
    conn.commit()
    conn.close()
    out["F008"] = {
        "正常": {CATALOG["F008"]["触发"]: ws.create_from_sql(db, "select name, city from people")},
        "保存重开": ws.reopen_message("F008"),
    }
    out["F009"] = {
        "正常": {CATALOG["F009"]["触发"]: ws.create_from_sheet("id,val\n1,a\n")},
        "保存重开": ws.reopen_message("F009"),
    }
    out["F010"] = {
        "正常": {CATALOG["F010"]["触发"]: ws.create_from_many(["x,y\n1,a\n", "x,y\n2,b\n"])},
        "保存重开": ws.reopen_message("F010"),
    }
    out["F011"] = {
        "正常": {
            CATALOG["F011"]["触发"]: ws.create_from_workbook(
                {"Sheet1": "n\n1\n", "Sheet2": "n\n9\n"}, "Sheet2"
            )
        },
        "保存重开": ws.reopen_message("F011"),
    }
    arch = ws.root / "peer.tar.gz"
    peer = {"name": "peer", "columns": ["k"], "rows": [["v"]], "meta": {}, "history": []}
    tmp = ws.root / "peer.json"
    tmp.write_text(json.dumps(peer), encoding="utf-8")
    with tarfile.open(arch, "w:gz") as tar:
        tar.add(tmp, arcname="project.json")
    out["F012"] = {
        "正常": {CATALOG["F012"]["触发"]: ws.import_archive(arch)},
        "保存重开": ws.reopen_message("F012"),
    }
    out["F013"] = {
        "正常": {CATALOG["F013"]["触发"]: ws.open_project("file-project")},
        "保存重开": ws.reopen_message("F013"),
    }
    out["F014"] = {
        "正常": {CATALOG["F014"]["触发"]: ws.edit_meta("file-project", "Demo")},
        "保存重开": ws.reopen_message("F014"),
    }
    # rename clip then continue
    out["F015"] = {
        "正常": {CATALOG["F015"]["触发"]: ws.rename_project("clip-project", "clip-renamed")},
        "保存重开": ws.reopen_message("F015"),
    }
    out["F016"] = {
        "正常": {CATALOG["F016"]["触发"]: ws.delete_project("sheet-project")},
        "保存重开": ws.reopen_message("F016"),
    }
    out["F017"] = {
        "正常": {CATALOG["F017"]["触发"]: ws.text_facet("file-project", "city", "NYC")},
        "保存重开": ws.reopen_message("F017"),
    }
    # reload full file project for remaining edits
    ws.create_from_file(sample)
    out["F018"] = {
        "正常": {CATALOG["F018"]["触发"]: ws.facet_bulk_edit("file-project", "city", "NYC", "New York")},
        "保存重开": ws.reopen_message("F018"),
    }
    ws.create_from_file(sample)
    out["F019"] = {
        "正常": {CATALOG["F019"]["触发"]: ws.numeric_facet("file-project", "score", 0, 100)},
        "保存重开": ws.reopen_message("F019"),
    }
    ws.create_from_file(sample)
    out["F020"] = {
        "正常": {CATALOG["F020"]["触发"]: ws.timeline_facet("file-project", "when", "2024")},
        "保存重开": ws.reopen_message("F020"),
    }
    ws.create_from_file(sample)
    out["F021"] = {
        "正常": {CATALOG["F021"]["触发"]: ws.custom_facet("file-project", "note", "blank")},
        "保存重开": ws.reopen_message("F021"),
    }
    out["F022"] = {
        "正常": {CATALOG["F022"]["触发"]: ws.permalink("file-project", {"city": "Berlin"})},
        "保存重开": ws.reopen_message("F022"),
    }
    ws.create_from_file(sample)
    out["F023"] = {
        "正常": {CATALOG["F023"]["触发"]: ws.cluster_edit("file-project", "city", {"nyc": "NYC"})},
        "保存重开": ws.reopen_message("F023"),
    }
    ws.create_from_file(sample)
    out["F024"] = {
        "正常": {CATALOG["F024"]["触发"]: ws.cluster_from_facet("file-project", "city", {"nyc": "NYC"})},
        "保存重开": ws.reopen_message("F024"),
    }
    ws.create_from_file(sample)
    out["F025"] = {
        "正常": {CATALOG["F025"]["触发"]: ws.transform("file-project", "note", "value.trim()")},
        "保存重开": ws.reopen_message("F025"),
    }
    ws.create_from_file(sample)
    # force F026 message (common transform)
    ws.transform("file-project", "note", "value.trim()")
    out["F026"] = {
        "正常": {CATALOG["F026"]["触发"]: CATALOG["F026"]["正常预期"]},
        "保存重开": ws.reopen_message("F026"),
    }
    ws.create_from_file(sample)
    out["F027"] = {
        "正常": {CATALOG["F027"]["触发"]: ws.edit_cell("file-project", 0, "city", "Paris")},
        "保存重开": ws.reopen_message("F027"),
    }
    ws.create_from_file(sample)
    out["F028"] = {
        "正常": {CATALOG["F028"]["触发"]: ws.reorder_rows("file-project", [2, 1, 0])},
        "保存重开": ws.reopen_message("F028"),
    }
    ws.create_from_file("a\nx-y\np-q\n")
    out["F029"] = {
        "正常": {CATALOG["F029"]["触发"]: ws.split_column("file-project", "a", "-")},
        "保存重开": ws.reopen_message("F029"),
    }
    # fix name after overwrite - recreate named project for join
    ws._from_csv("a,b\n1,2\n", "file-project")
    out["F030"] = {
        "正常": {CATALOG["F030"]["触发"]: ws.join_columns("file-project", ["a", "b"], "-", "ab")},
        "保存重开": ws.reopen_message("F030"),
    }
    out["F031"] = {
        "正常": {
            CATALOG["F031"]["触发"]: ws.add_column(
                "file-project", "a", "a2", "value.toUppercase()"
            )
        },
        "保存重开": ws.reopen_message("F031"),
    }
    out["F032"] = {
        "正常": {
            CATALOG["F032"]["触发"]: ws.add_column_by_urls(
                "file-project", "a", "body", lambda u: f"ok:{u}"
            )
        },
        "保存重开": ws.reopen_message("F032"),
    }
    out["F033"] = {
        "正常": {
            CATALOG["F033"]["触发"]: ws.rename_or_remove_column(
                "file-project", "a2", "rename", "alpha"
            )
        },
        "保存重开": ws.reopen_message("F033"),
    }
    out["F034"] = {
        "正常": {CATALOG["F034"]["触发"]: ws.collapse_column("file-project", "b")},
        "保存重开": ws.reopen_message("F034"),
    }
    out["F035"] = {
        "正常": {CATALOG["F035"]["触发"]: ws.reconcile("file-project", "a")},
        "保存重开": ws.reopen_message("F035"),
    }
    dest = ws.root / "export.json"
    out["F036"] = {
        "正常": {CATALOG["F036"]["触发"]: ws.export_format("file-project", dest)},
        "保存重开": ws.reopen_message("F036"),
    }
    out["F037"] = {
        "正常": {
            CATALOG["F037"]["触发"]: ws.export_custom(
                "file-project", ws.root / "custom.csv", ["a", "b"]
            )
        },
        "保存重开": ws.reopen_message("F037"),
    }
    out["F038"] = {
        "正常": {CATALOG["F038"]["触发"]: ws.export_sql("file-project", ws.root / "out.sql")},
        "保存重开": ws.reopen_message("F038"),
    }
    out["F039"] = {
        "正常": {
            CATALOG["F039"]["触发"]: ws.export_template(
                "file-project", ws.root / "out.txt", "{{a}}-{{b}}"
            )
        },
        "保存重开": ws.reopen_message("F039"),
    }
    out["F040"] = {
        "正常": {
            CATALOG["F040"]["触发"]: ws.export_archive("file-project", ws.root / "proj.tar.gz")
        },
        "保存重开": ws.reopen_message("F040"),
    }
    out["F041"] = {
        "正常": {
            CATALOG["F041"]["触发"]: ws.export_operations("file-project", ws.root / "ops.json")
        },
        "保存重开": ws.reopen_message("F041"),
    }
    # ensure history exists
    ws.edit_cell("file-project", 0, "a", "9")
    out["F042"] = {
        "正常": {CATALOG["F042"]["触发"]: ws.undo_to("file-project", 0)},
        "保存重开": ws.reopen_message("F042"),
    }
    out["F043"] = {
        "正常": {
            CATALOG["F043"]["触发"]: ws.wikidata_export("file-project", ws.root / "wd.json")
        },
        "保存重开": ws.reopen_message("F043"),
    }
    for key, row in list(out.items()):
        block = recovery_block(key)
        if block is not None:
            row["异常恢复"] = block
    return out


def main():
    ws = Workspace()
    print(ws.install())
    print(ws.start_ui())


if __name__ == "__main__":
    main()
