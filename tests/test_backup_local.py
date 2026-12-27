# -*- coding: utf-8 -*-
"""백업 생성 스냅샷 및 실행 중 서버 경고 테스트."""

from __future__ import annotations

import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def _load_backup_module():
    path = REPO_ROOT / "scripts" / "backup_local.py"
    spec = importlib.util.spec_from_file_location("backup_local_under_test", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _make_source(tmp_path: Path):
    db_path = tmp_path / "src" / "messenger.db"
    uploads_dir = tmp_path / "src" / "uploads"
    db_path.parent.mkdir(parents=True)
    uploads_dir.mkdir(parents=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
    conn.commit()
    conn.close()
    (uploads_dir / "a.txt").write_text("data", encoding="utf-8")
    return db_path, uploads_dir


def test_backup_warns_but_continues_when_server_running(tmp_path, monkeypatch, capsys):
    backup = _load_backup_module()
    db_path, uploads_dir = _make_source(tmp_path)
    output_root = tmp_path / "backup"

    monkeypatch.setattr(backup, "_is_server_running", lambda port: True)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "backup_local.py",
            "--db-path",
            str(db_path),
            "--uploads-dir",
            str(uploads_dir),
            "--output-root",
            str(output_root),
            "--label",
            "live",
        ],
    )
    assert backup.main() == 0
    out = capsys.readouterr().out
    assert "WARN" in out and "running" in out
    manifests = list(output_root.glob("backup_*_live/manifest.json"))
    assert len(manifests) == 1
    manifest = json.loads(manifests[0].read_text(encoding="utf-8"))
    assert manifest["backup"]["directory"].endswith("_live")


def test_backup_completes_when_server_stopped(tmp_path, monkeypatch, capsys):
    backup = _load_backup_module()
    db_path, uploads_dir = _make_source(tmp_path)
    output_root = tmp_path / "backup"

    monkeypatch.setattr(backup, "_is_server_running", lambda port: False)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "backup_local.py",
            "--db-path",
            str(db_path),
            "--uploads-dir",
            str(uploads_dir),
            "--output-root",
            str(output_root),
        ],
    )
    assert backup.main() == 0
    assert "WARN" not in capsys.readouterr().out
    backups = [p for p in output_root.iterdir() if p.name.startswith("backup_")]
    assert len(backups) == 1
    assert (backups[0] / "db" / "messenger.db").exists()
