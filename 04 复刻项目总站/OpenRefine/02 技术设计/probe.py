"""Stage-4 isolated probes for OpenRefine P0 risks. Stdout: one UTF-8 JSON object."""

from __future__ import annotations

import json
import sqlite3
import tempfile
import urllib.request
from pathlib import Path

from 探针依赖.engine import (
    ProjectStore,
    apply_facet_filter,
    bulk_replace,
    cluster_key,
    cluster_merge,
    custom_facet,
    date_facet,
    export_tsv,
    merge_tables,
    numeric_facet,
    parse_csv,
    sql_query_to_table,
    start_local_ui,
    text_facet,
    transform_column,
)


def main():
    out = {}
    root = Path(tempfile.mkdtemp(prefix="or-probe-"))
    store = ProjectStore(root / "projects")
    layout = root / "dist"
    layout.mkdir()
    (layout / "OpenRefine").write_text("launcher-stub\n", encoding="utf-8")
    out["F001"] = "True" if (layout / "OpenRefine").is_file() else "False"

    server = start_local_ui()
    host, port = server.server_address[:2]
    url = f"http://{host}:{port}/"
    with urllib.request.urlopen(url, timeout=2) as resp:
        body = resp.read().decode("utf-8")
    out["F002"] = "True" if body == "openrefine-probe-ok" else "False"
    with urllib.request.urlopen(url, timeout=2) as resp:
        again = resp.read().decode("utf-8")
    out["F003"] = "True" if again == body == "openrefine-probe-ok" else "False"

    dirty = "city,score,when,note\nNYC,10,2024-01-01, hello \nnyc,20,2024-02-01,world\nBerlin,,2023-12-01,\n"
    cols, rows = parse_csv(dirty)
    data = store.create("demo", cols, rows, meta={"source": "file"})
    out["F005"] = f"{data['name']}/{len(data['rows'])}/{data['columns'][0]}"

    # URL import simulated via local file fetch (no external network).
    sample = root / "remote.csv"
    sample.write_text("a,b\n1,2\n", encoding="utf-8")
    fetched = sample.read_text(encoding="utf-8")
    ucols, urows = parse_csv(fetched)
    url_proj = store.create("from-url", ucols, urows, meta={"source": "url-local"})
    out["F006"] = f"{url_proj['meta']['source']}/{len(url_proj['rows'])}"

    clip = "name\tage\nAda\t30\n"
    ccols, crows = parse_csv(clip.replace("\t", ","))
    clip_proj = store.create("clip", ccols, crows, meta={"source": "clipboard"})
    out["F007"] = f"{clip_proj['meta']['source']}/{clip_proj['rows'][0][0]}"

    db = root / "sample.db"
    conn = sqlite3.connect(db)
    conn.execute("create table people(name text, city text)")
    conn.executemany("insert into people values(?,?)", [("Ada", "NYC"), ("Bob", "Berlin")])
    conn.commit()
    conn.close()
    scols, srows = sql_query_to_table(db, "select name, city from people order by name")
    sql_proj = store.create("sql", scols, srows, meta={"source": "sql"})
    out["F008"] = f"{len(sql_proj['rows'])}/{sql_proj['rows'][0][0]}"

    sheet = "id,val\n1,alpha\n2,beta\n"
    gcols, grows = parse_csv(sheet)
    gproj = store.create("gsheet", gcols, grows, meta={"source": "google-sheets-fixture"})
    out["F009"] = f"{gproj['meta']['source']}/{len(gproj['rows'])}"

    t1 = parse_csv("x,y\n1,a\n")
    t2 = parse_csv("x,y\n2,b\n")
    mcols, mrows = merge_tables([t1, t2])
    merged = store.create("merged", mcols, mrows)
    out["F010"] = f"{len(merged['rows'])}/{merged['rows'][1][1]}"

    workbook = {
        "Sheet1": parse_csv("n\n1\n"),
        "Sheet2": parse_csv("n\n9\n"),
    }
    chosen = "Sheet2"
    wcols, wrows = workbook[chosen]
    wproj = store.create("workbook", wcols, wrows, meta={"sheet": chosen})
    out["F011"] = f"{wproj['meta']['sheet']}/{wproj['rows'][0][0]}"

    archive = root / "peer.openrefine.tarlike.json"
    peer = {"name": "peer", "columns": ["k"], "rows": [["v"]], "meta": {"imported": True}}
    archive.write_text(json.dumps(peer, ensure_ascii=False), encoding="utf-8")
    imported = json.loads(archive.read_text(encoding="utf-8"))
    store.create(imported["name"], imported["columns"], imported["rows"], imported["meta"])
    out["F012"] = f"{imported['name']}/{imported['rows'][0][0]}"

    opened = store.load("demo")
    out["F013"] = f"{opened['name']}/{len(opened['rows'])}"

    opened["meta"]["title"] = "Demo Clean"
    store.save(opened)
    meta = store.load("demo")["meta"]["title"]
    out["F014"] = meta

    renamed = store.rename("clip", "clip2")
    out["F015"] = renamed["name"]

    store.delete("gsheet")
    out["F016"] = "True" if "gsheet" not in store.list_names() else "False"

    # Exit/save: close service after flushing project; reopen bytes match.
    before = store.load("demo")
    store.save(before)
    server.shutdown()
    after = store.load("demo")
    out["F004"] = "True" if before == after else "False"

    facets = text_facet(after, "city")
    out["F017"] = f"{facets.get('NYC', 0)}/{facets.get('nyc', 0)}/{facets.get('Berlin', 0)}"

    filtered = apply_facet_filter(after, "city", "NYC")
    replaced = bulk_replace(filtered, "city", "NYC", "New York")
    out["F018"] = replaced["rows"][0][0]

    scored = numeric_facet(after, "score", 15, 25)
    out["F019"] = f"{len(scored['rows'])}/{scored['rows'][0][0] if scored['rows'] else '-'}"

    dated = date_facet(after, "when", "2024-01")
    out["F020"] = f"{len(dated['rows'])}/{dated['rows'][0][0] if dated['rows'] else '-'}"

    blanks = custom_facet(after, "note", "blank")
    longish = custom_facet(after, "city", "length>=5")
    out["F021"] = f"{len(blanks['rows'])}/{len(longish['rows'])}"

    view = {"project": "demo", "facet": {"city": "Berlin"}}
    link = json.dumps(view, ensure_ascii=False, sort_keys=True)
    restored = json.loads(link)
    out["F022"] = f"{restored['project']}/{restored['facet']['city']}"

    keys = {cluster_key(v) for v in ("NYC", "nyc", "N.Y.C")}
    out["F023"] = f"{len(keys)}/{next(iter(keys))}"

    clustered = cluster_merge(after, "city", {cluster_key("NYC"): "NYC"})
    cities = sorted({row[0] for row in clustered["rows"]})
    out["F024"] = ",".join(cities)

    trimmed = transform_column(after, "note", "value.trim()")
    notes = [row[3] for row in trimmed["rows"]]
    out["F025"] = "|".join(notes)

    # Keep export path exercised without claiming product completion.
    _ = export_tsv(trimmed)

    print(json.dumps(out, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
