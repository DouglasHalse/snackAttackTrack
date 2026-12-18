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


def _is_tracked_executable(relative):
    result = subprocess.run(
        ["git", "ls-files", "--stage", "--", relative],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.startswith("100755 ")


def test_stage_scripts_are_executable_and_syntax_valid():
    expected = [
        "prerun.sh",
        "01-app/00-run.sh",
        "01-app/00-run-chroot.sh",
        "02-system/00-run.sh",
        "02-system/00-run-chroot.sh",
        "03-device-rules/00-run.sh",
        "03-device-rules/overlay/usr/local/bin/snackattack-mount.sh",
        "04-cleanup/00-run-chroot.sh",
    ]
    for relative in expected:
        path = STAGE_DIR / relative
        assert path.is_file(), f"missing {path}"
        assert _is_executable(path), f"{path} is not executable"
        git_relative = f"pi-image/stage-snackattack/{relative}"
        assert _is_tracked_executable(
            git_relative
        ), f"{git_relative} is not tracked executable"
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
    script = (STAGE_DIR / "01-app" / "00-run.sh").read_text(encoding="utf-8")
    assert "chmod -R a+rX,go-w" in script


def test_system_stage_boot_config_is_idempotent(tmp_path):
    rootfs = tmp_path / "rootfs"
    firmware = rootfs / "boot" / "firmware"
    firmware.mkdir(parents=True)
    config = firmware / "config.txt"
    config.write_text(
        "# base config\ndtparam=spi=off\ngpu_mem=64\n\n[pi4]\narm_64bit=0\n",
        encoding="utf-8",
    )
    cmdline = firmware / "cmdline.txt"
    cmdline.write_text("console=tty1 root=PARTUUID=test rootwait\n", encoding="utf-8")
    env = os.environ.copy()
    env["ROOTFS_DIR"] = str(rootfs)
    run_sh = STAGE_DIR / "02-system" / "00-run.sh"

    for _ in range(2):
        result = _run_bash(run_sh, cwd=run_sh.parent, env=env)
        assert result.returncode == 0, result.stderr

    text = config.read_text(encoding="utf-8")
    expected_lines = [
        "dtparam=spi=on",
        "display_auto_detect=1",
        "dtoverlay=vc4-kms-v3d",
        "max_framebuffers=2",
        "lcd_rotate=2",
        "disable_fw_kms_setup=1",
        "arm_64bit=1",
        "disable_overscan=1",
        "arm_boost=1",
        "gpu_mem=256",
    ]
    for line in expected_lines:
        assert text.count(line) == 1, f"{line!r} count wrong in:\n{text}"
    assert "dtparam=spi=off" not in text
    assert "gpu_mem=64" not in text
    assert "arm_64bit=0" not in text
    assert "[pi4]\n" in text
    cmd = cmdline.read_text(encoding="utf-8").strip()
    assert cmd.count("fbcon=rotate:2") == 1
    assert cmd.count("cfg80211.ieee80211_regdom=SE") == 1


def test_kiosk_cron_and_groups_are_configured():
    text = (STAGE_DIR / "02-system" / "00-run-chroot.sh").read_text(encoding="utf-8")
    assert "@reboot /home/pi/snackAttackTrack/run.sh" in text
    assert "crontab" in text
    assert "chown pi:crontab /var/spool/cron/crontabs/pi" in text
    assert "systemctl enable cron.service" in text
    assert "systemctl enable udisks2.service" in text
    assert "systemctl enable NetworkManager.service" in text
    for group in (
        "spi",
        "i2c",
        "gpio",
        "video",
        "input",
        "render",
        "plugdev",
        "netdev",
    ):
        assert group in text


def test_device_rules_overlay_contents():
    overlay = STAGE_DIR / "03-device-rules" / "overlay"
    network = (overlay / "etc/polkit-1/rules.d/40-snackattack-network.rules").read_text(
        encoding="utf-8"
    )
    assert "org.freedesktop.NetworkManager." in network
    system = (overlay / "etc/polkit-1/rules.d/50-snackattack-system.rules").read_text(
        encoding="utf-8"
    )
    assert "org.freedesktop.timedate1.set-time" in system
    assert "org.freedesktop.login1.reboot" in system
    usb = (overlay / "etc/polkit-1/rules.d/50-snackattack-usb.rules").read_text(
        encoding="utf-8"
    )
    assert "org.freedesktop.udisks2.filesystem-" in usb
    backlight = (overlay / "etc/udev/rules.d/99-snackattack-backlight.rules").read_text(
        encoding="utf-8"
    )
    assert 'SUBSYSTEM=="backlight"' in backlight
    assert 'SUBSYSTEM=="pwm"' in backlight
    usb_rule = (overlay / "etc/udev/rules.d/99-snackattack-usb.rules").read_text(
        encoding="utf-8"
    )
    assert 'KERNEL=="sd[a-z][0-9]"' in usb_rule
    assert "/usr/local/bin/snackattack-mount.sh $kernel" in usb_rule
    mount_script = (overlay / "usr/local/bin/snackattack-mount.sh").read_text(
        encoding="utf-8"
    )
    assert "/media/snackattack_usb" in mount_script
    assert "for FS in auto vfat exfat ntfs" in mount_script


def test_device_rules_stage_copies_overlay(tmp_path):
    stage = tmp_path / "stage"
    shutil.copytree(STAGE_DIR, stage)
    rootfs = tmp_path / "rootfs"
    (rootfs / "etc").mkdir(parents=True)
    env = os.environ.copy()
    env["ROOTFS_DIR"] = str(rootfs)

    result = _run_bash("./00-run.sh", cwd=stage / "03-device-rules", env=env)

    assert result.returncode == 0, result.stderr
    assert _is_executable(rootfs / "usr/local/bin/snackattack-mount.sh")
    assert (rootfs / "etc/udev/rules.d/99-snackattack-usb.rules").is_file()
    assert (rootfs / "etc/polkit-1/rules.d/50-snackattack-usb.rules").is_file()
    assert (rootfs / "media/snackattack_usb").is_dir()
    script = (STAGE_DIR / "03-device-rules" / "00-run.sh").read_text(encoding="utf-8")
    assert "chmod 0755" in script
    assert '"${ROOTFS_DIR}/etc/polkit-1/rules.d"' in script
    assert '"${ROOTFS_DIR}/etc/udev/rules.d"' in script


def test_cleanup_stage_purges_build_tools_and_caches():
    text = (STAGE_DIR / "04-cleanup" / "00-run-chroot.sh").read_text(encoding="utf-8")
    for token in (
        "apt-get purge",
        "build-essential",
        "python3-dev",
        "libsdl2-dev",
        "apt-get autoremove",
        "apt-get clean",
        "/var/lib/apt/lists",
        "/usr/share/doc",
        "kivy-examples",
        "__pycache__",
    ):
        assert token in text
    assert "pip uninstall -y kivy_examples" not in text


def test_build_script_syntax_and_help():
    assert BUILD_SCRIPT.is_file()
    assert _is_tracked_executable("scripts/build_pi_image.sh")
    syntax = _run_bash("-n", BUILD_SCRIPT)
    assert syntax.returncode == 0, syntax.stderr
    result = _run_bash(BUILD_SCRIPT, "--help")
    assert result.returncode == 0
    assert "--dry-run" in result.stdout
    assert "--work-dir" in result.stdout


def test_dry_run_stages_current_checkout_and_config(tmp_path):
    work = tmp_path / "work"
    out = tmp_path / "out"
    result = _run_bash(
        BUILD_SCRIPT,
        "--dry-run",
        "--mode",
        "docker",
        "--name",
        "test-image",
        "--work-dir",
        work.as_posix(),
        "--output-dir",
        out.as_posix(),
    )
    assert result.returncode == 0, result.stderr
    stage = work / "stage-snackattack"
    app = stage / "01-app" / "app"
    assert (app / "GuiApp" / "main.py").is_file()
    assert (app / "GuiApp" / "version.py").is_file()
    assert (app / "requirements-raspberry-pi.txt").is_file()
    assert (app / "update_guard.py").is_file()
    assert _is_executable(app / "run.sh")
    for text_file in (
        stage / "EXPORT_IMAGE",
        stage / "00-packages" / "00-packages-nr",
        app / "run.sh",
        app / "update_guard.py",
        app / "GuiApp" / "main.py",
    ):
        assert b"\r" not in text_file.read_bytes()
    assert not (app / "GuiApp" / "tests").exists()
    assert not (app / "venv").exists()
    assert not (app / ".git").exists()
    for forbidden in (
        "database.db",
        "settings.json",
        "device_settings.json",
        "logs",
        "qr.png",
    ):
        assert not (app / forbidden).exists()
    meta = (stage / "01-app" / "source-meta.txt").read_text(encoding="utf-8")
    assert "image_name=test-image" in meta
    assert "git_commit=" in meta
    config = (work / "config").read_text(encoding="utf-8")
    for expected in (
        'IMG_NAME="test-image"',
        'IMG_FILENAME="test-image"',
        'ARCHIVE_FILENAME="test-image"',
        'STAGE_LIST="stage0 stage1 stage2 /pi-work/stage-snackattack"',
        'WORK_DIR="/pi-work/work/test-image"',
        'DEPLOY_DIR="/pi-work/deploy"',
        'TARGET_HOSTNAME="snackattack"',
        'TIMEZONE_DEFAULT="Europe/Stockholm"',
        'WPA_COUNTRY="SE"',
        'FIRST_USER_NAME="pi"',
        'DISABLE_FIRST_BOOT_USER_RENAME="1"',
        'ENABLE_SSH="1"',
        'DEPLOY_COMPRESSION="xz"',
    ):
        assert expected in config
    assert "MODE=docker" in result.stdout
    assert f"STAGE_DIR={stage.as_posix()}" in result.stdout
    assert f"CONFIG={(work / 'config').as_posix()}" in result.stdout
    assert f"OUTPUT_DIR={out.as_posix()}" in result.stdout


def test_dry_run_rejects_invalid_name(tmp_path):
    result = _run_bash(
        BUILD_SCRIPT,
        "--dry-run",
        "--mode",
        "docker",
        "--name",
        "bad name",
        "--work-dir",
        (tmp_path / "work").as_posix(),
        "--output-dir",
        (tmp_path / "out").as_posix(),
    )
    assert result.returncode != 0
    assert "invalid --name" in result.stderr


def test_dry_run_default_name_is_local_snapshot(tmp_path):
    work = tmp_path / "work"
    result = _run_bash(
        BUILD_SCRIPT,
        "--dry-run",
        "--mode",
        "docker",
        "--work-dir",
        work.as_posix(),
        "--output-dir",
        (tmp_path / "out").as_posix(),
    )
    assert result.returncode == 0, result.stderr
    config = (work / "config").read_text(encoding="utf-8")
    name_line = next(
        line for line in config.splitlines() if line.startswith("IMG_NAME=")
    )
    assert name_line.startswith('IMG_NAME="snackattack-local-')
    assert "unknown" not in name_line
