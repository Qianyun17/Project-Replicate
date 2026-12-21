"""Content-only receipt validators. No tool launch or origin attestation."""
import base64
import hashlib
import io
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

def require(ok, reason="产物与输入不符"):
    if not ok:
        raise ValueError(reason)

def number(d):
    n = d["value"]
    require(type(n) is int and 2 <= n <= 99999)
    return n

def xml(text):
    require("<!" not in text)
    return ET.fromstring(text)

def screen(d, key):
    root = xml(d[key])
    require(root.tag == "hierarchy")
    (node,) = [
        x
        for x in root.iter("node")
        if x.get("resource-id") == d["package"] + ":id/" + d["field"]
    ]
    require(node.get("package") == d["package"] and node.get("text"))
    return node.get("text"), node.attrib["bounds"]

def classname(name):
    require(re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+", name))
    return name.rsplit(".", 1)

def native(i, d):
    if i == 3:
        info = d["program"]
        require(
            info["name"] == d["name"]
            and Path(info["executable_path"]).name == d["name"]
            and d["name"]
        )
        seen = {}
        for j, p in enumerate(d["pages"]):
            require(
                p["offset"] == len(seen)
                and 0 < len(p["items"]) <= p["limit"]
                and p["total"] == d["pages"][0]["total"]
            )
            for item in p["items"]:
                addr = int(item["address"], 16)
                require(
                    int(info["min_address"], 16) <= addr <= int(info["max_address"], 16)
                    and addr not in seen
                )
                seen[addr] = item["name"]
            require(p["has_more"] is (j < len(d["pages"]) - 1))
        require(
            len(seen) == p["total"] and d["symbol"] and d["symbol"] in seen.values()
        )
        return dict(symbol=d["symbol"], count=len(seen), program=d["name"])
    if i == 6:
        ns, cls = classname(d["type"])
        n = number(d)
        for text in (d["original"], d["rebuilt"]):
            require("Class " + d["type"] in text.splitlines())
        require(re.search(r"namespace\s+" + re.escape(ns) + r"\b", d["source"]))
        require(re.search(r"public (?:static )?class " + cls + r"\b", d["source"]))
        require(
            re.search(
                r"public static int Cost\(\)\s*\{\s*return " + str(n) + r";\s*\}",
                d["source"],
            )
        )
        return dict(public_type=d["type"], cost=n)
    if i == 11:
        pkg, cls = classname(d["class"])
        body = d["source"]
        require(
            re.search(r"package\s+" + re.escape(pkg) + ";", body)
            and re.search(r"class " + cls + r"\b", body)
        )
        require(
            re.search(
                r"public static int cost\(\)\s*\{\s*return "
                + str(number(d))
                + r";\s*\}",
                body,
            )
        )
        return dict(class_name=d["class"], cost=d["value"])
    if i == 12:
        first, second = d["samples"]
        for sample in (first, second):
            native(11, sample)
            require(
                sample["selected"] == f"return {sample['value']};"
                and sample["selected"] in sample["source"]
            )
        require(first["value"] != second["value"] and first["class"] != second["class"])
        return dict(
            classes=[first["class"], second["class"]],
            selections=[first["selected"], second["selected"]],
        )
    if i == 13:
        import base64

        classname(d["package"])
        before, after = d["decodes"]
        for record in (before, after):
            manifest = xml(record["manifest"])
            require(
                manifest.tag == "manifest"
                and manifest.attrib["package"] == d["package"]
            )
            (resource,) = xml(record["strings"]).findall("./string[@name='app_name']")
            require(resource.text == d["title"] and d["title"])
        asset = base64.b64decode(before["asset"], validate=True)
        require(asset and asset == base64.b64decode(after["asset"], validate=True))
        require(xml(before["manifest"]).attrib == xml(after["manifest"]).attrib)
        return dict(package=d["package"], title=d["title"], bytes=len(asset))
    if i in (14, 15):
        classname(d["package"])
        old, pos = screen(d, "before")
        new, pos2 = screen(d, "after")
        require(
            new == d["expected"]
            and pos == pos2
            and re.fullmatch(r"\[\d+,\d+\]\[\d+,\d+\]", pos)
        )
        if i == 14:
            require(old != new and d["install"].strip().splitlines()[-1] == "Success")
            require(
                re.fullmatch("emulator-[0-9]+", d["serial"])
                and re.search("^" + d["serial"] + r"\s+device\b", d["devices"], re.M)
            )
        else:
            require(
                old == new
                and screen(d, "clean")[0] != new
                and d["avd_before"] == d["avd_after"] != d["avd_clean"]
            )
            require(
                d["boot_before"] != d["boot_after"]
                and all(
                    re.fullmatch("[a-f0-9-]{36}", d[k])
                    for k in ("boot_before", "boot_after")
                )
            )
        return dict(field=d["field"], old=old, new=new)
    if i == 16:
        import base64
        import zipfile

        classname(d["package"])
        apk = base64.b64decode(d["apk"], validate=True)
        with zipfile.ZipFile(io.BytesIO(apk)) as z:
            require(z.getinfo("AndroidManifest.xml").file_size > 0)
        digest = hashlib.sha256(apk).hexdigest()
        require(d["rows"] == [[digest, d["package"]]])
        return dict(package=d["package"], sha256=digest)
    if i == 20:
        lines = d["stdout"].strip().splitlines()
        require(2 <= len(d["expected"]) <= 128 and len(lines) == 2 * len(d["expected"]))
        for j, (method, path, status) in enumerate(d["expected"]):
            require(
                method in ("GET", "POST")
                and re.fullmatch("/[a-z0-9/]+", path)
                and 100 <= status <= 599
            )
            require(
                re.fullmatch(
                    r"(?:\S+: )?"
                    + method
                    + r" https?://(?:localhost|example\.invalid)"
                    + path,
                    lines[j * 2],
                )
            )
            require(re.fullmatch(r"\s*<< " + str(status) + r"\b.*", lines[j * 2 + 1]))
        return dict(records=len(d["expected"]), statuses=[v[2] for v in d["expected"]])
    raise ValueError("unknown tool")

def build_receipt(i, data):
    if i == 39:
        save, end, opened = data
        require([r['event'] for r in data] == ['save','exit','reopen'])
        require(all(type(r['pid']) is int and r['pid'] > 0 for r in data))
        require(save['pid'] == end['pid'] != opened['pid'] and end['code'] == 0)
        require(isinstance(save['value'],str) and 0 < len(save['value']) <= 256)
        require(save['value'] == opened['disk'] == opened['value'])
        return dict(value=save['value'], pid=opened['pid'])
    if i == 40:
        require(data[-1]['reason'] == 'build-finished' and data[-1]['success'] is True)
        bins = []
        tauri = False
        for r in data[:-1]:
            require(r['reason'] in ('compiler-artifact','build-script-executed','compiler-message'))
            if r['reason'] == 'compiler-message':
                require(r['message']['level'] not in ('error','failure-note'))
            if r['reason'] != 'compiler-artifact':
                continue
            t = r['target']
            if 'lib' in t['kind'] and t['name'] == 'tauri':
                tauri = True
            if 'bin' in t['kind']:
                path = r['executable']
                require(isinstance(path,str) and path in r['filenames'] and isinstance(r['filenames'],list))
                require(Path(path).name in (t['name'],t['name']+'.exe') and t['name'])
                bins.append(t['name'])
        require(tauri and bins)
        return dict(binaries=bins)
    require(data[-1]['type']=='done' and data[-1]['success'] is True)
    tests, finished, names = {}, set(), []
    for r in data[:-1]:
        require(r['type'] not in ('error','done','fatalError'))
        if r['type']=='testStart':
            t = r['test']
            require(type(t['id']) is int and t['id'] not in tests and t['name'].strip())
            tests[t['id']] = t['name']
        if r['type']=='testDone':
            k = r['testID']
            require(k in tests and k not in finished and r['result']=='success' and r['skipped'] is False)
            finished.add(k)
            if r['hidden'] is False:
                names.append(tests[k])
    require(names and finished==set(tests))
    return dict(tests=names)

def check(condition):
    if not condition:
        raise ValueError("desktop evidence mismatch")

def digest(data):
    return hashlib.sha256(data).hexdigest()

def encode(data):
    return base64.b64encode(data).decode()

def decode(data):
    return base64.b64decode(data, validate=True)

def pixels(data, fmt="PNG"):
    from PIL import Image
    with Image.open(io.BytesIO(data), formats=[fmt]) as im:
        check(im.mode == 'RGB' and max(im.size) <= 256 and im.n_frames == 1
              and 'transparency' not in im.info and 'icc_profile' not in im.info)
        if fmt == "PNG":
            check(data[24] == 8)
        return im.size, im.tobytes()

def package(value):
    import zipfile
    blob = decode(value)
    with zipfile.ZipFile(io.BytesIO(blob)) as archive:
        names = archive.namelist()
        check(0 < len(names) <= 300 and len(set(names)) == len(names))
        check(sum(f.file_size for f in archive.infolist()) <= 8_000_000)
        for name in names:
            check(not name.startswith("/") and ".." not in name and "\\" not in name)
            if name.endswith((".xml", ".rels")):
                xml = archive.read(name)
                check(b"<!" not in xml and b"\x00" not in xml)
    return io.BytesIO(blob)

def title_pair(d):
    old, new = d["old"], d["new"]
    check(all(isinstance(s, str) and s.strip() and s.isprintable() for s in (old, new)) and old != new)
    return old, new

def value_text(s):
    check(isinstance(s, str) and s.strip())
    return s

def parse_receipt(i, d):
    a, b = d["before"], d["after"]
    if i == 2:
        size, x = pixels(decode(a))
        other, y = pixels(decode(b))
        check(size == other)
        changed = sum(x[j:j+3] != y[j:j+3] for j in range(0, len(x), 3))
        r = d["compare"]["result"]
        check(r["comparable"] is True and type(r["differing_pixels"]) is int and r["differing_pixels"] == changed)
        return {"size": list(size), "differing_pixels": changed}
    if i in (27, 29):
        old, new = title_pair(d)
        if i == 27:
            check(a["model"] == b["model"] and value_text(a["model"]))
            for r in (a, b):
                check(r["done"] is True and r["message"]["role"] == "assistant" and "error" not in r)
            a, b = [r["message"]["content"] for r in (a, b)]
        else:
            check(value_text(d["model"]) in [r["name"] for r in d["tags"]["models"]])
        check(json.loads(a) == {"title": old} and json.loads(b) == {"title": new})
        return {"titleChanged": True}
    if i == 28:
        import zipfile
        old, new = title_pair(d)
        check(a.count("<h1>" + old + "</h1>") == 1)
        check(a.replace("<h1>" + old + "</h1>", "<h1>" + new + "</h1>") == b)
        with zipfile.ZipFile(package(d["archive"])) as archive:
            check(archive.read("App.tsx") == b.encode())
        return {"component": digest(b.encode())}
    if i in (30, 32):
        from html import escape
        old, new = map(escape, title_pair(d))
        if i == 30:
            size, _ = pixels(decode(d["png"]))
            check(d["viewport"] == list(size))
            check(a == f"<main><h1>{old}</h1></main>" and b == f"<main><h1>{new}</h1></main>")
            return {"viewport": list(size), "titleChanged": True}
        check(a == f"<div><button>{old}</button><button>{old}</button></div>")
        check(b == d["reopened"] == f"<div><button>{old}</button><button>{new}</button></div>")
        return {"buttonChanged": 2}
    if i == 51:
        check(value_text(d["source_db"]) != value_text(d["target_db"]) and d["initialRows"] == 0)
        check(all(type(v) is int and v == 0 for v in (d["dumpExit"], d["restoreExit"])))
        check(a == b and a["columns"] == [{"column_name":"id","data_type":"integer"},
                                         {"column_name":"title","data_type":"text"}])
        rows = a["rows"]
        ids = [row["id"] for row in rows]
        check(ids and ids == sorted(set(ids)) and all(type(n) is int for n in ids))
        check(all(value_text(row["title"]) for row in rows) and type(a["last_value"]) is int and a["last_value"] >= ids[-1])
        return {"rows": len(ids), "sequence": a["last_value"]}
    if i == 52:
        total = a["totalItems"]
        rows = a["items"]
        check(type(total) is int and total > 0 and a["page"] == 1 and a["perPage"] == 10)
        check(a["totalPages"] == (total + 9)//10 and len(rows) == min(total, 10))
        check(len({value_text(r["id"]) for r in rows}) == len(rows))
        check(all(r["collectionName"] == value_text(d["collection"]) for r in rows))
        check(b in rows and b["id"] == d["id"] and value_text(b["title"]))
        return {"total": total, "pageSize": len(rows)}
    if i == 53:
        check(isinstance(a, str) and a != b and b == value_text(d["input"]) == d["reloaded"])
        check(d["download"].removesuffix("\n") == b and d["matches"] == 1)
        return {"download": digest(b.encode())}
    if i == 54:
        import re
        old, new = title_pair(d)
        check(d["pageBefore"] == d["pageAfter"] and type(d["pageBefore"]) is int)
        check(f'StaticText "{old}"' in a and f'StaticText "{new}"' in b and f'StaticText "{new}"' not in a)
        check(f'StaticText "{old}"' not in b and type(d["reqid"]) is int and d["reqid"] > 0)
        check(re.search(rf"\breqid[=: ]+{d['reqid']}\b", d["request"]))
        check(re.search(r"(?im)^status:\s*(?:completed\s*-\s*)?200\b", d["request"]))
        return {"reqid": d["reqid"], "status": 200}
    if i == 55:
        for key in ("pid", "window_id"):
            check(type(a[key]) is int and a[key] == b[key] and a[key] > 0)
        values = []
        for state in (a,b):
            check(state["elements_complete"] is True)
            controls = [e for e in state["elements"] if e["role"] == "AXCheckBox" and e["title"] == value_text(d["title"])]
            check(len(controls) == 1 and type(controls[0]["value"]) is bool)
            values.append(controls[0]["value"])
        check(values[0] != values[1])
        return {"checked": values[1]}
    if i == 60:
        streams = []
        for probe in (a,b):
            stream, = probe["streams"]
            check(stream["codec_type"] == "video")
            streams.append((int(stream["nb_read_frames"]), float(stream["duration"]), stream["width"], stream["height"]))
        frames, duration, w, h = streams[0]
        check(streams[0] == streams[1] and frames >= 2 and 0 < duration <= 3600)
        x, y = [[pixels(decode(v)) for v in d[k]] for k in ("originalFrames", "exportFrames")]
        check(x == y and len(x) == 2 and x[0] != x[1] and all(size == (w, h) for size, _ in x))
        return {"frames": frames, "seconds": duration}
    if i == 68:
        from openpyxl import load_workbook
        values = []
        for blob in (a, b):
            wb = load_workbook(package(blob), read_only=True, keep_links=False)
            try:
                check(wb.sheetnames == [d["sheet"]])
                cell = wb.active[d["cell"]]
                check(cell.coordinate == d["cell"] and type(cell.value) in (float, int))
                values.append((cell.value, bool(cell.font.bold)))
            finally:
                wb.close()
        check(values[0][0] == values[1][0] and values[0][1] != values[1][1])
        return {"cell": d["cell"], "bold": values[1][1]}
    if i == 69:
        from pptx import Presentation
        x, y = [Presentation(package(blob)) for blob in (a, b)]
        def texts(pres):
            return [[s.text for s in slide.shapes if s.has_text_frame] for slide in pres.slides]
        check(len(x.slides) > 0 and texts(x) == texts(y)[:-1])
        last = y.slides[-1]
        check(last.shapes.title.text == value_text(d["title"]) and last.slide_layout.name == value_text(d["layout"]))
        return {"slides": len(y.slides)}
    raise ValueError("unsupported desktop tool")
