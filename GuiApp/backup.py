"""Store data backup and restore using zip archives on a USB drive."""

import json
import os
import shutil
import sqlite3
import tempfile
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Callable, Dict, List, Optional

from DatabaseMigrator import DatabaseMigrator
from logger import get_logger
from version import APP_VERSION

logger = get_logger(__name__)

BACKUP_DIR_NAME = "snackattack_backups"
ARCHIVE_PREFIX = "snackattack-backup-"
MANIFEST_NAME = "manifest.json"
MANIFEST_FORMAT = 1
DATABASE_NAME = "database.db"
SETTINGS_NAME = "settings.json"
REQUIRED_TABLES = (
    "Patrons",
    "Snacks",
    "Transactions",
    "TransactionItems",
    "AddedSnacks",
    "LostSnacks",
    "settings",
)


class BackupError(Exception):
    """Raised when creating, reading, validating or restoring a backup fails."""


@dataclass(frozen=True)
class BackupInfo:
    archive_path: str
    created_at: str
    app_version: str
    schema_version: int
    counts: Dict[str, int]

    @property
    def display_time(self) -> str:
        try:
            created = datetime.fromisoformat(self.created_at)
        except ValueError:
            return self.created_at
        if created.tzinfo is not None:
            created = created.astimezone()
        return created.strftime("%Y-%m-%d %H:%M")


@dataclass(frozen=True)
class StagedRestore:
    info: BackupInfo
    database_tmp: str
    settings_tmp: Optional[str]


def archive_filename(now: Optional[datetime] = None) -> str:
    moment = now or datetime.now()
    return f"{ARCHIVE_PREFIX}{moment.strftime('%Y%m%d-%H%M%S')}.zip"


def _wrap_os_error(error: OSError, action: str) -> BackupError:
    if isinstance(error, PermissionError):
        return BackupError("The USB drive is not writable")
    if getattr(error, "errno", None) == 28 or getattr(error, "winerror", None) == 112:
        return BackupError("The USB drive does not have enough space")
    if getattr(error, "errno", None) == 5:
        return BackupError("Could not write to the USB drive (I/O error)")
    return BackupError(f"{action}: {error}")


def _sync_file(path: str) -> None:
    fd = os.open(path, os.O_RDWR)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _remove_quietly(path: Optional[str]) -> None:
    if not path:
        return
    try:
        os.remove(path)
    except OSError:
        pass


def _snapshot_database(database_path: str, snapshot_path: str) -> None:
    try:
        source = sqlite3.connect(database_path)
        destination = sqlite3.connect(snapshot_path)
        try:
            source.backup(destination)
        finally:
            destination.close()
            source.close()
    except sqlite3.Error as error:
        raise BackupError(f"Could not snapshot the database: {error}") from error


def _table_counts(cursor) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for table in REQUIRED_TABLES:
        try:
            row = cursor.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
        except sqlite3.Error:
            continue
        counts[table] = row[0] if row else 0
    return counts


def _read_database_metadata(database_path: str):
    try:
        connection = sqlite3.connect(database_path)
        try:
            cursor = connection.cursor()
            schema_version = DatabaseMigrator.get_stored_database_version(cursor)
            counts = _table_counts(cursor)
        finally:
            connection.close()
    except sqlite3.Error as error:
        raise BackupError(f"Could not read the database: {error}") from error
    return schema_version, counts


def _copy_logs(log_dir: str, target_log_dir: str) -> List[str]:
    copied: List[str] = []
    if not log_dir or not os.path.isdir(log_dir):
        return copied
    os.makedirs(target_log_dir, exist_ok=True)
    for name in sorted(os.listdir(log_dir)):
        if not name.startswith("snackattack.log"):
            continue
        source = os.path.join(log_dir, name)
        if not os.path.isfile(source):
            continue
        try:
            shutil.copy2(source, os.path.join(target_log_dir, name))
        except OSError:
            logger.warning("Skipping unreadable log file %s", source)
            continue
        copied.append(f"logs/{name}")
    return copied


def _write_archive(archive_path: str, payload_dir: str) -> None:
    with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as archive:
        for root, _dirs, files in os.walk(payload_dir):
            for name in sorted(files):
                full_path = os.path.join(root, name)
                archive.write(full_path, os.path.relpath(full_path, payload_dir))


def _collect_payload_files(payload_dir: str, settings_path: str, log_dir: str):
    files = [DATABASE_NAME]
    if settings_path and os.path.isfile(settings_path):
        shutil.copy2(settings_path, os.path.join(payload_dir, SETTINGS_NAME))
        files.append(SETTINGS_NAME)
    files.extend(_copy_logs(log_dir, os.path.join(payload_dir, "logs")))
    return files


def _write_manifest(
    payload_dir: str,
    app_version: str,
    schema_version: int,
    created_at: str,
    counts: Dict[str, int],
    files: List[str],
) -> None:
    manifest = {
        "format": MANIFEST_FORMAT,
        "app_version": app_version,
        "schema_version": schema_version,
        "created_at": created_at,
        "counts": counts,
        "files": files,
    }
    with open(
        os.path.join(payload_dir, MANIFEST_NAME), "w", encoding="utf-8"
    ) as handle:
        json.dump(manifest, handle, indent=2)


def _build_payload(
    payload_dir: str,
    database_path: str,
    settings_path: str,
    log_dir: str,
    app_version: str,
    created_at: str,
):
    os.makedirs(payload_dir)
    database_snapshot = os.path.join(payload_dir, DATABASE_NAME)
    _snapshot_database(database_path, database_snapshot)
    schema_version, counts = _read_database_metadata(database_snapshot)
    files = _collect_payload_files(payload_dir, settings_path, log_dir)
    _write_manifest(payload_dir, app_version, schema_version, created_at, counts, files)
    return schema_version, counts


def _archive_details(destination_drive: str, now: Optional[datetime]):
    local_now = now or datetime.now()
    created_at = local_now.astimezone(timezone.utc).isoformat(timespec="seconds")
    archive_path = os.path.join(
        destination_drive, BACKUP_DIR_NAME, archive_filename(local_now)
    )
    return archive_path, created_at


def create_backup(
    destination_drive: str,
    database_path: str,
    settings_path: str,
    log_dir: str,
    app_version: str = APP_VERSION,
    now: Optional[datetime] = None,
) -> BackupInfo:
    """Write a backup archive of the store data to destination_drive."""
    archive_path, created_at = _archive_details(destination_drive, now)
    try:
        os.makedirs(os.path.dirname(archive_path), exist_ok=True)
    except OSError as error:
        raise _wrap_os_error(
            error, "Could not create backup folder on USB drive"
        ) from error

    temp_dir = tempfile.mkdtemp(prefix="snackattack-backup-")
    try:
        payload_dir = os.path.join(temp_dir, "payload")
        schema_version, counts = _build_payload(
            payload_dir, database_path, settings_path, log_dir, app_version, created_at
        )
        _write_archive(archive_path, payload_dir)
        _sync_file(archive_path)
    except BackupError:
        _remove_quietly(archive_path)
        raise
    except OSError as error:
        _remove_quietly(archive_path)
        raise _wrap_os_error(error, "Could not create backup") from error
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)

    logger.info("Created backup %s with %s", archive_path, counts)
    return BackupInfo(
        archive_path=archive_path,
        created_at=created_at,
        app_version=app_version,
        schema_version=schema_version,
        counts=counts,
    )


def _read_manifest(archive_path: str) -> dict:
    try:
        with zipfile.ZipFile(archive_path, "r") as archive:
            manifest_data = archive.read(MANIFEST_NAME)
    except (zipfile.BadZipFile, KeyError, OSError) as error:
        raise BackupError(
            f"Not a valid Snack Attack backup: {os.path.basename(archive_path)}"
        ) from error
    try:
        manifest = json.loads(manifest_data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as error:
        raise BackupError(
            f"Backup manifest is unreadable: {os.path.basename(archive_path)}"
        ) from error
    if not isinstance(manifest, dict):
        raise BackupError("Backup manifest is invalid")
    for key in ("app_version", "schema_version", "created_at"):
        if key not in manifest:
            raise BackupError(f"Backup manifest is missing '{key}'")
    schema_version = manifest["schema_version"]
    if isinstance(schema_version, bool) or not isinstance(schema_version, int):
        raise BackupError("Backup manifest has an invalid schema version")
    return manifest


def _info_from_manifest(archive_path: str, manifest: dict) -> BackupInfo:
    counts = manifest.get("counts")
    return BackupInfo(
        archive_path=archive_path,
        created_at=str(manifest.get("created_at", "")),
        app_version=str(manifest.get("app_version", "")),
        schema_version=manifest["schema_version"],
        counts=counts if isinstance(counts, dict) else {},
    )


def list_backups(destination_drive: str) -> List[BackupInfo]:
    """Return valid backup archives on destination_drive, newest first."""
    backup_dir = os.path.join(destination_drive, BACKUP_DIR_NAME)
    if not os.path.isdir(backup_dir):
        return []
    try:
        names = sorted(os.listdir(backup_dir))
    except OSError as error:
        raise _wrap_os_error(error, "Could not read backup folder") from error
    backups: List[BackupInfo] = []
    for name in names:
        if not name.lower().endswith(".zip"):
            continue
        archive_path = os.path.join(backup_dir, name)
        try:
            manifest = _read_manifest(archive_path)
        except BackupError:
            logger.debug("Ignoring invalid backup file %s", archive_path)
            continue
        backups.append(_info_from_manifest(archive_path, manifest))
    backups.sort(key=lambda info: (info.created_at, info.archive_path), reverse=True)
    return backups


def _verify_database(database_path: str, expected_schema_version: int) -> None:
    try:
        connection = sqlite3.connect(database_path)
        try:
            cursor = connection.cursor()
            row = cursor.execute("PRAGMA integrity_check").fetchone()
            integrity = row[0] if row else ""
            if integrity != "ok":
                raise BackupError("Backup database failed the integrity check")
            tables = {
                result[0]
                for result in cursor.execute(
                    "SELECT name FROM sqlite_master WHERE type='table'"
                )
            }
            missing = [table for table in REQUIRED_TABLES if table not in tables]
            if missing:
                raise BackupError(
                    "Backup database is missing tables: " + ", ".join(missing)
                )
            stored_version = DatabaseMigrator.get_stored_database_version(cursor)
            if stored_version != expected_schema_version:
                raise BackupError(
                    "Backup manifest does not match the database schema version"
                )
        finally:
            connection.close()
    except sqlite3.Error as error:
        raise BackupError(f"Backup database is unreadable: {error}") from error


def validate_backup(
    archive_path: str, current_schema_version: Optional[int] = None
) -> BackupInfo:
    """Check a backup archive can be restored by this app version."""
    manifest = _read_manifest(archive_path)
    info = _info_from_manifest(archive_path, manifest)
    if current_schema_version is None:
        current_schema_version = DatabaseMigrator.CURRENT_SCHEMA_VERSION
    if info.schema_version < 1 or info.schema_version > current_schema_version:
        raise BackupError(
            f"Backup uses database schema {info.schema_version}, "
            f"but this app supports up to {current_schema_version}"
        )
    temp_dir = tempfile.mkdtemp(prefix="snackattack-validate-")
    try:
        try:
            with zipfile.ZipFile(archive_path, "r") as archive:
                if DATABASE_NAME not in archive.namelist():
                    raise BackupError("Backup does not contain a database")
                archive.extract(DATABASE_NAME, temp_dir)
        except (zipfile.BadZipFile, OSError) as error:
            raise BackupError(f"Could not read backup archive: {error}") from error
        _verify_database(os.path.join(temp_dir, DATABASE_NAME), info.schema_version)
    finally:
        shutil.rmtree(temp_dir, ignore_errors=True)
    return info


def stage_restore(
    archive_path: str,
    database_path: str,
    settings_path: str,
    current_schema_version: Optional[int] = None,
) -> StagedRestore:
    """Validate a backup and copy its files next to their live targets."""
    info = validate_backup(archive_path, current_schema_version)
    database_tmp = f"{database_path}.restore_tmp"
    settings_tmp = f"{settings_path}.restore_tmp"
    has_settings = False
    try:
        with zipfile.ZipFile(archive_path, "r") as archive:
            with archive.open(DATABASE_NAME) as source, open(
                database_tmp, "wb"
            ) as target:
                shutil.copyfileobj(source, target)
            has_settings = SETTINGS_NAME in archive.namelist()
            if has_settings:
                with archive.open(SETTINGS_NAME) as source, open(
                    settings_tmp, "wb"
                ) as target:
                    shutil.copyfileobj(source, target)
    except (OSError, KeyError, zipfile.BadZipFile) as error:
        _remove_quietly(database_tmp)
        _remove_quietly(settings_tmp)
        raise BackupError(f"Could not prepare backup for restore: {error}") from error
    return StagedRestore(
        info=info,
        database_tmp=database_tmp,
        settings_tmp=settings_tmp if has_settings else None,
    )


def apply_restore(
    staged: StagedRestore,
    database_path: str,
    settings_path: str,
    close_database: Callable[[], None],
) -> BackupInfo:
    """Close the live database and move the staged files into place."""
    try:
        close_database()
        os.replace(staged.database_tmp, database_path)
        if staged.settings_tmp is not None:
            os.replace(staged.settings_tmp, settings_path)
    except OSError as error:
        _remove_quietly(staged.database_tmp)
        _remove_quietly(staged.settings_tmp)
        raise _wrap_os_error(error, "Could not restore backup") from error
    logger.info("Restored backup %s", staged.info.archive_path)
    return staged.info


def restore_backup(
    archive_path: str,
    database_path: str,
    settings_path: str,
    close_database: Callable[[], None],
    current_schema_version: Optional[int] = None,
) -> BackupInfo:
    """Validate and restore a backup archive over the live data files."""
    staged = stage_restore(
        archive_path, database_path, settings_path, current_schema_version
    )
    return apply_restore(staged, database_path, settings_path, close_database)
