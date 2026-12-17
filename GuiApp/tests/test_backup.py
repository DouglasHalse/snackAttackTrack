"""Tests for store data backup creation, validation and restore."""

# pylint: disable=redefined-outer-name

import json
import os
import sqlite3
import zipfile
from datetime import datetime
from pathlib import Path

import pytest

import backup
from backup import (
    BACKUP_DIR_NAME,
    BackupError,
    BackupInfo,
    apply_restore,
    archive_filename,
    create_backup,
    list_backups,
    restore_backup,
    stage_restore,
    validate_backup,
)
from DatabaseMigrator import DatabaseMigrator
from database import DatabaseConnector


def make_database(path, patrons=("Ada",)):
    connection = DatabaseConnector(str(path))
    connection.close()
    raw = sqlite3.connect(str(path))
    for index, name in enumerate(patrons):
        raw.execute(
            "INSERT INTO Patrons (FirstName, LastName, EmployeeID, TotalCredits) "
            "VALUES (?, ?, ?, ?)",
            (name, "Lovelace", f"10000000{index}", 500),
        )
    raw.execute(
        "INSERT INTO Snacks (ItemName, Quantity, ImageID, PricePerItem) "
        "VALUES ('Chips', 5, 'None', 100)"
    )
    raw.commit()
    raw.close()


@pytest.fixture
def store(tmp_path):
    """Create a small app data directory with a real schema-v3 database."""
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    database_path = data_dir / "database.db"
    make_database(database_path)
    settings_path = data_dir / "settings.json"
    settings_path.write_text(
        json.dumps({"payment_swish_number": {"value": "123", "default_value": ""}}),
        encoding="utf-8",
    )
    log_dir = data_dir / "logs"
    log_dir.mkdir()
    (log_dir / "snackattack.log").write_text("log line\n", encoding="utf-8")
    (log_dir / "unrelated.txt").write_text("skip me\n", encoding="utf-8")
    drive = tmp_path / "usb"
    drive.mkdir()
    return {
        "drive": str(drive),
        "database": str(database_path),
        "settings": str(settings_path),
        "log_dir": str(log_dir),
    }


def test_archive_filename_uses_local_timestamp():
    now = datetime(2026, 12, 17, 11, 30, 5)
    assert archive_filename(now) == "snackattack-backup-20261217-113005.zip"


def test_backup_info_display_time_handles_valid_and_invalid_values():
    valid = BackupInfo(
        archive_path="a",
        created_at="2026-12-17T10:30:05+00:00",
        app_version="1.0.0",
        schema_version=3,
        counts={},
    )
    assert valid.display_time
    invalid = BackupInfo(
        archive_path="a",
        created_at="garbage",
        app_version="1.0.0",
        schema_version=3,
        counts={},
    )
    assert invalid.display_time == "garbage"


def test_create_backup_writes_archive_with_manifest_and_data(store, tmp_path):
    now = datetime(2026, 12, 17, 11, 30, 5)

    info = create_backup(
        destination_drive=store["drive"],
        database_path=store["database"],
        settings_path=store["settings"],
        log_dir=store["log_dir"],
        app_version="1.2.3",
        now=now,
    )

    expected_path = os.path.join(
        store["drive"], BACKUP_DIR_NAME, "snackattack-backup-20261217-113005.zip"
    )
    assert info.archive_path == expected_path
    assert os.path.isfile(expected_path)
    assert info.app_version == "1.2.3"
    assert info.schema_version == DatabaseMigrator.CURRENT_SCHEMA_VERSION
    assert info.created_at.endswith("+00:00")
    assert info.counts["Patrons"] == 1
    assert info.counts["Snacks"] == 1
    with zipfile.ZipFile(expected_path) as archive:
        names = set(archive.namelist())
        assert {
            "manifest.json",
            "database.db",
            "settings.json",
            "logs/snackattack.log",
        } <= names
        assert "logs/unrelated.txt" not in names
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["format"] == 1
        assert manifest["app_version"] == "1.2.3"
        assert manifest["schema_version"] == DatabaseMigrator.CURRENT_SCHEMA_VERSION
        assert manifest["counts"]["Patrons"] == 1
        assert "database.db" in manifest["files"]
        database_bytes = archive.read("database.db")
    snapshot_path = tmp_path / "snapshot.db"
    snapshot_path.write_bytes(database_bytes)
    connection = sqlite3.connect(str(snapshot_path))
    assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert connection.execute("SELECT FirstName FROM Patrons").fetchall() == [("Ada",)]
    connection.close()


def test_create_backup_skips_missing_settings_and_logs(store, tmp_path):
    info = create_backup(
        destination_drive=store["drive"],
        database_path=store["database"],
        settings_path=str(tmp_path / "missing-settings.json"),
        log_dir=str(tmp_path / "missing-logs"),
        now=datetime(2026, 1, 1, 0, 0, 0),
    )

    with zipfile.ZipFile(info.archive_path) as archive:
        assert "settings.json" not in archive.namelist()
        assert not any(name.startswith("logs/") for name in archive.namelist())
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["files"] == ["database.db"]


def test_create_backup_reports_unwritable_drive(store, monkeypatch):
    def failing_makedirs(*_args, **_kwargs):
        raise PermissionError("denied")

    monkeypatch.setattr(backup.os, "makedirs", failing_makedirs)

    with pytest.raises(BackupError, match="not writable"):
        create_backup(
            store["drive"],
            store["database"],
            store["settings"],
            store["log_dir"],
        )


def test_create_backup_reports_disk_full(store, monkeypatch):
    def failing_zipfile(*_args, **_kwargs):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(backup.zipfile, "ZipFile", failing_zipfile)

    with pytest.raises(BackupError, match="not have enough space"):
        create_backup(
            store["drive"],
            store["database"],
            store["settings"],
            store["log_dir"],
        )


def test_create_backup_reports_io_error(store, monkeypatch):
    def failing_zipfile(*_args, **_kwargs):
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(backup.zipfile, "ZipFile", failing_zipfile)

    with pytest.raises(BackupError, match="I/O error"):
        create_backup(
            store["drive"],
            store["database"],
            store["settings"],
            store["log_dir"],
        )


def test_create_backup_flushes_archive_before_returning(store, monkeypatch):
    synced = []
    real_fsync = backup.os.fsync

    def recording_fsync(fd):
        synced.append(fd)
        return real_fsync(fd)

    monkeypatch.setattr(backup.os, "fsync", recording_fsync)

    info = create_backup(
        store["drive"], store["database"], store["settings"], store["log_dir"]
    )

    assert os.path.isfile(info.archive_path)
    assert synced


def test_list_backups_sorts_newest_first_and_ignores_invalid_files(store):
    first = create_backup(
        store["drive"],
        store["database"],
        store["settings"],
        store["log_dir"],
        now=datetime(2026, 1, 1, 8, 0, 0),
    )
    second = create_backup(
        store["drive"],
        store["database"],
        store["settings"],
        store["log_dir"],
        now=datetime(2026, 1, 2, 8, 0, 0),
    )
    backup_dir = os.path.join(store["drive"], BACKUP_DIR_NAME)
    with open(os.path.join(backup_dir, "broken.zip"), "wb") as handle:
        handle.write(b"not a zip")
    with open(os.path.join(backup_dir, "notes.txt"), "w", encoding="utf-8") as handle:
        handle.write("ignored")

    backups = list_backups(store["drive"])

    assert [item.archive_path for item in backups] == [
        second.archive_path,
        first.archive_path,
    ]


def test_list_backups_returns_empty_without_backup_folder(store):
    assert list_backups(os.path.join(store["drive"], "nowhere")) == []


def test_validate_backup_accepts_valid_archive(store):
    info = create_backup(
        store["drive"],
        store["database"],
        store["settings"],
        store["log_dir"],
    )

    validated = validate_backup(info.archive_path, current_schema_version=3)

    assert validated == info


def test_validate_backup_rejects_newer_schema(store):
    info = create_backup(
        store["drive"],
        store["database"],
        store["settings"],
        store["log_dir"],
    )

    with pytest.raises(BackupError, match="supports up to 2"):
        validate_backup(info.archive_path, current_schema_version=2)


def test_validate_backup_rejects_corrupt_archive(tmp_path):
    bad_archive = tmp_path / "bad.zip"
    bad_archive.write_bytes(b"not a zip")

    with pytest.raises(BackupError, match="Not a valid Snack Attack backup"):
        validate_backup(str(bad_archive))


def test_validate_backup_rejects_manifest_schema_mismatch(store, tmp_path):
    info = create_backup(
        store["drive"],
        store["database"],
        store["settings"],
        store["log_dir"],
    )
    tampered = tmp_path / "tampered.zip"
    with zipfile.ZipFile(info.archive_path) as source, zipfile.ZipFile(
        tampered, "w"
    ) as target:
        for name in source.namelist():
            data = source.read(name)
            if name == "manifest.json":
                manifest = json.loads(data)
                manifest["schema_version"] = 2
                data = json.dumps(manifest).encode("utf-8")
            target.writestr(name, data)

    with pytest.raises(BackupError, match="does not match the database schema"):
        validate_backup(str(tampered), current_schema_version=3)


def test_validate_backup_rejects_database_missing_tables(store, tmp_path):
    info = create_backup(
        store["drive"],
        store["database"],
        store["settings"],
        store["log_dir"],
    )
    empty_database = tmp_path / "empty.db"
    sqlite3.connect(str(empty_database)).close()
    tampered = tmp_path / "missing-tables.zip"
    with zipfile.ZipFile(info.archive_path) as source, zipfile.ZipFile(
        tampered, "w"
    ) as target:
        for name in source.namelist():
            if name == "database.db":
                target.write(str(empty_database), name)
            else:
                target.writestr(name, source.read(name))

    with pytest.raises(BackupError, match="missing tables"):
        validate_backup(str(tampered), current_schema_version=3)


def test_validate_backup_rejects_archive_without_database(store, tmp_path):
    info = create_backup(
        store["drive"],
        store["database"],
        store["settings"],
        store["log_dir"],
    )
    tampered = tmp_path / "no-database.zip"
    with zipfile.ZipFile(info.archive_path) as source, zipfile.ZipFile(
        tampered, "w"
    ) as target:
        for name in source.namelist():
            if name != "database.db":
                target.writestr(name, source.read(name))

    with pytest.raises(BackupError, match="does not contain a database"):
        validate_backup(str(tampered), current_schema_version=3)


def test_restore_backup_replaces_database_and_settings(store):
    info = create_backup(
        store["drive"],
        store["database"],
        store["settings"],
        store["log_dir"],
    )
    raw = sqlite3.connect(store["database"])
    raw.execute(
        "INSERT INTO Patrons (FirstName, LastName, EmployeeID, TotalCredits) "
        "VALUES ('Grace', 'Hopper', '999', 0)"
    )
    raw.commit()
    raw.close()
    with open(store["settings"], "w", encoding="utf-8") as handle:
        json.dump({"changed": True}, handle)
    events = []

    restored = restore_backup(
        info.archive_path,
        store["database"],
        store["settings"],
        close_database=lambda: events.append("close"),
    )

    assert restored == info
    assert events == ["close"]
    raw = sqlite3.connect(store["database"])
    names = [
        row[0] for row in raw.execute("SELECT FirstName FROM Patrons ORDER BY PatronID")
    ]
    raw.close()
    assert names == ["Ada"]
    with open(store["settings"], encoding="utf-8") as handle:
        assert "payment_swish_number" in json.load(handle)


def test_restore_backup_validates_before_touching_files(store, tmp_path):
    original_database = Path(store["database"]).read_bytes()
    original_settings = Path(store["settings"]).read_bytes()
    bad_archive = tmp_path / "bad.zip"
    bad_archive.write_bytes(b"nope")
    events = []

    with pytest.raises(BackupError):
        restore_backup(
            str(bad_archive),
            store["database"],
            store["settings"],
            close_database=lambda: events.append("close"),
        )

    assert not events
    assert Path(store["database"]).read_bytes() == original_database
    assert Path(store["settings"]).read_bytes() == original_settings
    assert not os.path.exists(store["database"] + ".restore_tmp")
    assert not os.path.exists(store["settings"] + ".restore_tmp")


def test_stage_restore_then_apply_restore(store):
    info = create_backup(
        store["drive"],
        store["database"],
        store["settings"],
        store["log_dir"],
    )

    staged = stage_restore(info.archive_path, store["database"], store["settings"])

    assert staged.info == info
    assert os.path.isfile(staged.database_tmp)
    assert staged.settings_tmp is not None
    applied = apply_restore(
        staged,
        store["database"],
        store["settings"],
        close_database=lambda: None,
    )
    assert applied == info
    assert not os.path.exists(staged.database_tmp)


def test_restore_leaves_settings_when_backup_has_none(store, tmp_path):
    info = create_backup(
        store["drive"],
        store["database"],
        str(tmp_path / "missing-settings.json"),
        store["log_dir"],
    )
    with open(store["settings"], "w", encoding="utf-8") as handle:
        json.dump({"keep": True}, handle)

    restore_backup(
        info.archive_path,
        store["database"],
        store["settings"],
        close_database=lambda: None,
    )

    with open(store["settings"], encoding="utf-8") as handle:
        assert json.load(handle) == {"keep": True}
