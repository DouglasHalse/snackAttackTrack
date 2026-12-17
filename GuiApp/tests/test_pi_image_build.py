"""Tests for the local Raspberry Pi image build."""

# pylint: disable=redefined-outer-name,protected-access

import os
import shutil
import stat
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
BUILD_SCRIPT = REPO_ROOT / "scripts" / "build_pi_image.sh"
STAGE_DIR = REPO_ROOT / "pi-image" / "stage-snackattack"


def _run_bash(*args, cwd=REPO_ROOT, env=None):
    return subprocess.run(
        ["bash", *[str(arg) for arg in args]],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _is_executable(path):
    if os.name == "nt":
        result = _run_bash("-c", 'test -x "$1"', "_", path.as_posix())
        return result.returncode == 0
    return bool(path.stat().st_mode & stat.S_IXUSR)


def test_stage_scripts_are_executable_and_syntax_valid():
    expected = [
        "prerun.sh",
        "01-app/00-run.sh",
        "01-app/00-run-chroot.sh",
    ]
    for relative in expected:
        path = STAGE_DIR / relative
        assert path.is_file(), f"missing {path}"
        assert _is_executable(path), f"{path} is not executable"
    for path in sorted(STAGE_DIR.rglob("*.sh")):
        result = _run_bash("-n", path)
        assert result.returncode == 0, f"{path}: {result.stderr}"


def test_package_list_has_runtime_and_device_dependencies():
    packages = {
        line.strip()
        for line in (STAGE_DIR / "00-packages" / "00-packages-nr")
        .read_text(encoding="utf-8")
        .splitlines()
        if line.strip() and not line.startswith("#")
    }
    required = {
        "build-essential",
        "ca-certificates",
        "cron",
        "dosfstools",
        "exfatprogs",
        "fonts-dejavu-core",
        "git",
        "libegl1",
        "libgl1",
        "libgl1-mesa-dev",
        "libgl1-mesa-dri",
        "libgles2",
        "libgles2-mesa-dev",
        "libgstreamer1.0-0",
        "libgstreamer1.0-dev",
        "libjpeg-dev",
        "libmtdev-dev",
        "libmtdev1",
        "libpng-dev",
        "libsdl2-2.0-0",
        "libsdl2-dev",
        "libsdl2-image-2.0-0",
        "libsdl2-image-dev",
        "libsdl2-mixer-2.0-0",
        "libsdl2-mixer-dev",
        "libsdl2-ttf-2.0-0",
        "libsdl2-ttf-dev",
        "libfreetype-dev",
        "network-manager",
        "ntfs-3g",
        "pkg-config",
        "pkexec",
        "policykit-1",
        "polkitd",
        "polkitd-pkla",
        "python3-dev",
        "python3-venv",
        "udisks2",
        "wpasupplicant",
        "xclip",
        "xsel",
        "zlib1g-dev",
    }
    missing = required - packages
    assert not missing, f"missing packages: {sorted(missing)}"


def test_app_stage_copies_payload_and_metadata(tmp_path):
    stage = tmp_path / "stage"
    shutil.copytree(STAGE_DIR, stage)
    app_src = stage / "01-app" / "app"
    (app_src / "GuiApp").mkdir(parents=True)
    (app_src / "GuiApp" / "main.py").write_text("print('ok')\n", encoding="utf-8")
    (app_src / "run.sh").write_text("#!/bin/bash\n", encoding="utf-8")
    (stage / "01-app" / "source-meta.txt").write_text(
        "image_name=test\n", encoding="utf-8"
    )
    rootfs = tmp_path / "rootfs"
    (rootfs / "home" / "pi").mkdir(parents=True)
    (rootfs / "etc").mkdir()
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    chown = fake_bin / "chown"
    chown.write_text("#!/bin/bash\nexit 0\n", encoding="utf-8")
    chown.chmod(0o755)
    env = os.environ.copy()
    env["ROOTFS_DIR"] = str(rootfs)
    env["PATH"] = f"{fake_bin}{os.pathsep}{env['PATH']}"

    result = _run_bash("./00-run.sh", cwd=stage / "01-app", env=env)

    assert result.returncode == 0, result.stderr
    dest = rootfs / "home" / "pi" / "snackAttackTrack"
    assert (dest / "GuiApp" / "main.py").read_text(encoding="utf-8") == "print('ok')\n"
    assert _is_executable(dest / "run.sh")
    assert (rootfs / "etc" / "snackattack-image").read_text(
        encoding="utf-8"
    ) == "image_name=test\n"
