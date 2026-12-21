"""Exercise both profiles in private temporary folders without touching user databases."""
import hashlib
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
FILES = {
    "ledger.py": "700e5528ea9fd4ff25f75898d1153bd196e4f6ca499efac2f76adf05d20b08e9",
    "orders.json": "b5586972e4de527e955d22a694a24b1eda204b4c77d48df401e13c285d537768",
    "stock.json": "f0623915771ce2c27cba5b78932ef07d0f3af14f4b65e8fad317692da51dda2e",
}


def run(folder, sql, expected=b"", *, reject=False):
    result = subprocess.run(
        [sys.executable, "-IB", "ledger.py", "session.db"], cwd=folder,
        input=(sql + "\n").encode(), capture_output=True, timeout=5,
    )
    if (result.returncode != int(reject) or result.stdout != expected
            or (not reject and result.stderr)
            or (reject and not result.stderr.startswith(b"Ledger error"))):
        raise RuntimeError((folder.name, sql, result.returncode, result.stdout, result.stderr))


def check(folder, table, key, required, expression, transaction, value):
    folder.mkdir()
    shutil.copyfile(ROOT / "ledger.py", folder / "ledger.py")
    shutil.copyfile(ROOT / (table + ".json"), folder / "profile.json")
    query = f"SELECT {key},qty FROM {table} ORDER BY {key};"
    change = f"UPDATE {table} SET qty={expression} WHERE {key}='B';"
    run(folder, f"CREATE TABLE {table}({key} TEXT PRIMARY KEY,qty INTEGER{required});"
                f"INSERT INTO {table} VALUES('B',1),('A',1);")
    run(folder, f"UPDATE {table} SET qty={expression} WHERE qty=1;", reject=True)
    run(folder, query, b"A|1\nB|1\n")
    run(folder, transaction.format(change=change))
    expected = f"A|1\nB|{value}\n".encode()
    run(folder, query, expected)
    run(folder, "BEGIN;" + change.replace("'B'", "'A'"))
    run(folder, query, expected)


if __name__ == "__main__":
    for name, expected_hash in FILES.items():
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != expected_hash:
            sys.exit("Review changed asset: " + name)
    with tempfile.TemporaryDirectory() as temp:
        base = Path(temp)
        check(base / "stock", "stock", "sku", " NOT NULL", "qty+3",
              "BEGIN;{change}COMMIT;BEGIN;{change}ROLLBACK;", 4)
        check(base / "orders", "orders", "id", "", "3",
              "SAVEPOINT lot;{change}SAVEPOINT sub;UPDATE orders SET qty=7 WHERE id='A';"
              "ROLLBACK TO sub;RELEASE lot;", 3)
    print("M002 1.0.2 stock and orders OK")
