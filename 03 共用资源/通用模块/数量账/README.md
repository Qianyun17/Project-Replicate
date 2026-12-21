# M002 数量账 1.0.2

供命令行库存和订单练习复用。仅用于可信的本地合成数据和独立新库。需要 Python 3.11 以上及标准库 sqlite3。仅支持以下约定的 SQL 子集，不能直接替换 SQLite 命令行，也不能充当不可信输入沙箱。

先在本目录执行 `python3 -IB selfcheck.py`，核对程序和两份配置，自动在临时目录试运行。资产查询本身只核程序与自检脚本的摘要。

在空白应用目录放入一份 ledger.py，按用途选一份配置，原样复制为同目录的 profile.json。每个应用使用独立目录和库文件。无需修改程序。运行 `python3 -IB ledger.py demo.db`，从标准输入逐行送入下列对应示例，结束输入后退出。请只在新库执行一次建表和录入。

## 库存用 stock.json

```sql
CREATE TABLE stock(sku TEXT PRIMARY KEY,qty INTEGER NOT NULL);
INSERT INTO stock VALUES('B',1),('A',1);
BEGIN;
UPDATE stock SET qty=qty+3 WHERE sku='B';
COMMIT;
```

首次静默。另起进程打开同一库，输入 `SELECT sku,qty FROM stock ORDER BY sku;`，两行依次为 A|1 和 B|4。批次未提交时用 ROLLBACK 撤销。

## 订单用 orders.json

```sql
CREATE TABLE orders(id TEXT PRIMARY KEY,qty INTEGER);
INSERT INTO orders VALUES('B',1),('A',1);
SAVEPOINT lot;
UPDATE orders SET qty=3 WHERE id='B';
SAVEPOINT sub;
UPDATE orders SET qty=7 WHERE id='A';
ROLLBACK TO sub;
RELEASE lot;
```

首次静默。重开输入 `SELECT id,qty FROM orders ORDER BY id;`，两行依次为 A|1 和 B|3。未释放最外层就退出，未提交的修改随之撤销。

只按键调整数量，不支持全表改量、修改主键、任意语法、任意列序或扩展。报错时保留双流和退出码，重开确认已提交的行再纠正，勿整批盲重放。应用采用前按实际需求核对字段、错误处理和重开。使用时记录模块号、版本、实际采用项和例外，未验证项目不能自动标记通过。
