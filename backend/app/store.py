"""Durable module records; a write transaction holds its snapshot through validation."""

from contextlib import closing, contextmanager
from contextvars import ContextVar
import json
import os
from pathlib import Path
import sqlite3

from app.seed import SEED_ROWS


class Store:
    def __init__(self):
        self.path = Path(os.environ.get("WORKBENCH_DB", "runtime/workbench.sqlite3"))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.active = ContextVar("workbench_transaction", default=None)
        with closing(self.connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS modules (name TEXT PRIMARY KEY, records TEXT NOT NULL)"
            )
            db.executemany(
                "INSERT OR IGNORE INTO modules VALUES (?,?)",
                [
                    (name, json.dumps(rows, ensure_ascii=False))
                    for name, rows in SEED_ROWS.items()
                ],
            )

    def connect(self):
        return sqlite3.connect(self.path, timeout=10)

    @contextmanager
    def write_txn(self):
        """跨模块写入事务：同一连接内可整体写回多个模块的 JSON 记录。

        活动事务期间 ``rows()`` 始终从该连接读取，``put_records()``
        的 UPSERT 对同事务后续读取可见，提交时一次性落盘。
        """
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            token = self.active.set((db, None, None))
            try:
                yield db
            finally:
                self.active.reset(token)

    def put_records(self, module: str, records: list[dict]) -> None:
        """整体写回某个模块的记录；在活动事务内复用同一连接。"""
        payload = json.dumps(records, ensure_ascii=False)
        active = self.active.get()
        if active is not None:
            db, _current, _records = active
            db.execute(
                "INSERT INTO modules(name, records) VALUES (?, ?) "
                "ON CONFLICT(name) DO UPDATE SET records = excluded.records",
                (module, payload),
            )
            return
        with closing(self.connect()) as db, db:
            db.execute(
                "INSERT INTO modules(name, records) VALUES (?, ?) "
                "ON CONFLICT(name) DO UPDATE SET records = excluded.records",
                (module, payload),
            )

    def next_id(self, module: str) -> int:
        return max((int(row.get("id", 0) or 0) for row in self.rows(module)), default=0) + 1

    @contextmanager
    def edit(self, module):
        with closing(self.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            records = self.read(db, module)
            token = self.active.set((db, module, records))
            try:
                yield
                db.execute(
                    "UPDATE modules SET records=? WHERE name=?",
                    (json.dumps(records, ensure_ascii=False), module),
                )
            finally:
                self.active.reset(token)

    @staticmethod
    def read(db, module):
        row = db.execute(
            "SELECT records FROM modules WHERE name=?", (module,)
        ).fetchone()
        return json.loads(row[0]) if row else []

    def module_names(self):
        return sorted(SEED_ROWS)

    def rows(self, module):
        active = self.active.get()
        if active:
            db, current, records = active
            return records if module == current else self.read(db, module)
        with closing(self.connect()) as db:
            return self.read(db, module)

    def find(self, module, entry_id):
        return next((row for row in self.rows(module) if row["id"] == entry_id), None)

    def overview(self):
        with closing(self.connect()) as db:
            modules = []
            for key, encoded in db.execute(
                "SELECT name, records FROM modules ORDER BY name"
            ):
                rows = json.loads(encoded)
                modules.append(
                    dict(
                        name=key,
                        created=len(rows),
                        pending=sum(bool(r.get("pending")) for r in rows),
                        abnormal=sum(bool(r.get("abnormal")) for r in rows),
                    )
                )
        cards = [{"label": "业务模块", "value": len(modules)}]
        for field, label in [
            ("created", "记录总数"),
            ("pending", "待处理"),
            ("abnormal", "异常量"),
        ]:
            cards.append({"label": label, "value": sum(row[field] for row in modules)})
        return {"cards": cards, "modules": modules}


store = Store()
