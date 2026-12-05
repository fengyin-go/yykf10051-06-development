"""测试隔离：在 app.store 单例创建前把数据库指到临时文件。"""
from __future__ import annotations

import os
import tempfile
from pathlib import Path

_TMP_DIR = Path(tempfile.mkdtemp(prefix="wb-flatness-tests-"))
os.environ.setdefault("WORKBENCH_DB", str(_TMP_DIR / "test-workbench.sqlite3"))
