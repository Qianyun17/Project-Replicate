"""Quantity ledger. Only for dedicated, trusted, local fixture databases."""
import json
import re
import sqlite3
import sys
from pathlib import Path

VERSION = "1.0.2"
NAME = r"[a-zA-Z_][a-zA-Z_0-9]*"
VALUE = r"(?:'(?:''|[^'])*'|[+-]?\d+|null)"
FLAGS = re.I | re.ASCII


def match(pattern, text):
    return re.fullmatch(pattern, text, FLAGS)


def literal(s):
    if s.startswith("'"):
        return s[1:-1].replace("''", "'")
    return None if s.lower() == "null" else int(s)


class Ledger:
    def __init__(self, db, config):
        self.db = db
        self.table, self.key = config["table"], config["key"]
        if not all(match(NAME, x) for x in (self.table, self.key)):
            raise ValueError("invalid ledger identifier")
        self.adjust, self.batch = config["adjust"], config["batch"]
        if self.adjust not in ("delta", "set") or self.batch not in ("transaction", "savepoint"):
            raise ValueError("unknown profile")
        self.required = config["required"]

    def table_name(self, name):
        if name.lower() != self.table.lower():
            raise sqlite3.OperationalError(f"no such table: {name}")
        return self.table

    def execute(self, sql):
        key = self.key
        m = match(rf"create\s+table\s+({NAME})\s*\(\s*{key}\s+text\s+primary\s+key\s*,\s*qty\s+integer(\s+not\s+null)?\s*\)", sql)
        if m and bool(m[2]) == self.required:
            table = self.table_name(m[1])
            constraint = " NOT NULL" if self.required else ""
            return self.db.execute(f"CREATE TABLE {table}({key} TEXT PRIMARY KEY,qty INTEGER{constraint})")

        m = match(rf"insert\s+into\s+({NAME})\s*(?:\(\s*{key}\s*,\s*qty\s*\)\s*)?values\s*([\s\S]+)", sql)
        if m:
            table = self.table_name(m[1])
            pair = rf"\(\s*({VALUE})\s*,\s*({VALUE})\s*\)"
            if not match(rf"{pair}(?:\s*,\s*{pair})*", m[2]):
                raise ValueError("expected key and quantity pairs")
            rows = re.findall(pair, m[2], FLAGS)
            marks = ",".join(["(?,?)"] * len(rows))
            values = [literal(x) for row in rows for x in row]
            return self.db.execute(f"INSERT INTO {table}({key},qty) VALUES {marks}", values)

        # Report a missing ledger before rejecting an unkeyed bulk update.
        target = match(rf"update\s+({NAME})\s+set\s+{NAME}\s*=\s*{VALUE}", sql)
        if target:
            table = self.table_name(target[1])
            self.db.execute(f"SELECT 1 FROM {table} LIMIT 0")
            raise ValueError("a key is required for adjustments")

        m = match(rf"update\s+({NAME})\s+set\s+({NAME})\s*=\s*(?:({NAME})\s*([+-])\s*)?([+-]?\d+|null)\s+where\s+({NAME})\s*=\s*({VALUE})", sql)
        if m:
            table = self.table_name(m[1])
            rhs = m[3] + m[4] + "?" if m[3] else "?"
            query = f"UPDATE {table} SET {m[2]}={rhs} WHERE {m[6]}=?"
            params = (literal(m[5]), literal(m[7]))
            if (m[2].lower() != "qty" or m[6].lower() != key.lower()
                    or (m[3] or "qty").lower() != "qty"
                    or bool(m[3]) != (self.adjust == "delta")):
                # Preserve SQLite's missing-table/column error without writing a row.
                self.db.execute("EXPLAIN " + query, params).close()
                raise ValueError("only a keyed quantity adjustment is allowed")
            return self.db.execute(query, params)

        m = match(rf"select\s+(\*|{NAME}(?:\s*,\s*{NAME})*)\s+from\s+({NAME})(?:\s+where\s+({NAME})\s*=\s*({VALUE}))?(?:\s+order\s+by\s+({NAME})(\s+asc)?)?", sql)
        if m:
            query = f"SELECT {m[1]} FROM {self.table_name(m[2])}"
            if m[3]:
                query += f" WHERE {m[3]}=?"
            if m[5]:
                query += f" ORDER BY {m[5]}"
            return self.db.execute(query, (literal(m[4]),) if m[3] else ())

        if match(r"(?:begin(?:\s+(?:immediate|deferred|exclusive))?|commit|end|rollback)(?:\s+transaction)?", sql):
            return self.db.execute(sql)
        if self.batch == "savepoint" and match(rf"(?:savepoint|(?:release|rollback\s+to)(?:\s+savepoint)?)\s+{NAME}", sql):
            return self.db.execute(sql)
        raise ValueError("unsupported ledger statement")


def diagnostic(message, fragment):
    if message.startswith("no such column: "):
        name = message.split(": ", 1)[1]
        if re.match(rf"update\s+{NAME}\s+set\s+{re.escape(name)}\s*=", fragment, FLAGS):
            return ""
    elif message.startswith("table ") and message.endswith(" already exists"):
        name = message.split()[1]
    else:
        return ""
    token = re.search(rf"\b{re.escape(name)}\b", fragment, FLAGS)
    if not token:
        return ""
    data = fragment.encode()
    pos = len(fragment[:token.start()].encode())
    start = max(0, pos - 50)
    while data[start] & 192 == 128:
        start += 1
    line = data[start:start+78].decode("utf8", "ignore").replace("\n", " ").replace("\t", " ")
    offset = pos - start
    marker = " " * offset + "^--- error here" if offset < 25 else " " * (offset - 14) + "error here ---^"
    return f"\n  {line}\n  {marker}"


def execute_batch(book, text, line):
    start, error = 0, None
    for i, ch in enumerate(text):
        if ch != ";" or not sqlite3.complete_statement(text[start:i+1]):
            continue
        fragment = text[start:].lstrip()
        sql, start = text[start:i].strip(), i + 1
        if not sql:
            continue
        try:
            for row in book.execute(sql):
                print("|".join("" if x is None else str(x) for x in row), flush=True)
        except sqlite3.Error as exc:
            cause = str(exc)
            runtime = isinstance(exc, sqlite3.IntegrityError) or cause.startswith(("cannot ", "no such savepoint:"))
            if runtime:
                error = f"Error near line {line}: {cause}"
            else:
                error = f"Parse error near line {line}: {cause}" + diagnostic(cause, fragment)
                break
        except (ValueError, OverflowError) as exc:
            error = f"Ledger error near line {line}: {exc}"
            break
    if error:
        print(error, file=sys.stderr, flush=True)
    return bool(error)


def main(path):
    config = json.loads(Path(__file__).with_name("profile.json").read_text(encoding="utf8"))
    db = sqlite3.connect(path, isolation_level=None)
    failed, text = False, ""
    try:
        book = Ledger(db, config)
        for n, raw in enumerate(sys.stdin, 1):
            if not text:
                if not raw.strip():
                    continue
                first = n
            text += raw
            if sqlite3.complete_statement(text):
                failed |= execute_batch(book, text.rstrip("\n"), first)
                text = ""
        if text.strip():
            if not sqlite3.complete_statement(text + ";"):
                print("incomplete ledger input", file=sys.stderr)
                return 1
            failed |= execute_batch(book, text.rstrip("\n") + ";", first)
    finally:
        db.close()
    return int(failed)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python3 ledger.py DATABASE")
    sys.exit(main(sys.argv[1]))
