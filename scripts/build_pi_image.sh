#!/usr/bin/env bash
# Build a preloaded Raspberry Pi image from the current checkout.
set -euo pipefail

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
REPO_ROOT="$(CDPATH= cd -- "${SCRIPT_DIR}/.." && pwd)"

PIGEN_REPO_URL="${PIGEN_REPO_URL:-https://github.com/RPi-Distro/pi-gen.git}"
PIGEN_BRANCH="${PIGEN_BRANCH:-bookworm-arm64}"
PIGEN_IMAGE="${PIGEN_IMAGE:-snackattack-pi-gen:bookworm-arm64}"
STAGE_SOURCE="${REPO_ROOT}/pi-image/stage-snackattack"

NAME=""
OUTPUT_DIR="${REPO_ROOT}/dist/pi-image"
WORK_DIR="${SNACKATTACK_PI_BUILD_DIR:-${REPO_ROOT}/.pi-image-build}"
MODE="auto"
KEEP_WORK=0
DRY_RUN=0
PI_USER_PASS="${SNACKATTACK_PI_USER_PASS:-snackattack}"

usage() {
    cat <<'EOF'
Usage: scripts/build_pi_image.sh [options]

Build a Raspberry Pi OS Lite (Bookworm arm64) image from the current checkout.

Options:
  --name NAME         Image name (default: snackattack-local-<sha>[-dirty])
  --output-dir DIR    Directory for the final .img.xz (default: dist/pi-image)
  --work-dir DIR      Build workspace (default: .pi-image-build, or SNACKATTACK_PI_BUILD_DIR)
  --mode MODE         auto, docker or native (default: auto)
  --keep-work         Keep the pi-gen workspace after a successful build
  --dry-run           Prepare staging and config, print paths, do not build
  -h, --help          Show this help
EOF
}

die() {
    printf 'error: %s\n' "$*" >&2
    exit 1
}

resolve_path() {
    case "$1" in
        /*|[A-Za-z]:/*) printf '%s\n' "$1" ;;
        *) printf '%s/%s\n' "$PWD" "$1" ;;
    esac
}

host_path() {
    if command -v cygpath >/dev/null 2>&1; then
        cygpath -m "$1"
    else
        printf '%s\n' "$1"
    fi
}
GIT_REPO="$(host_path "$REPO_ROOT")"

while [ $# -gt 0 ]; do
    case "$1" in
        --name)
            [ $# -ge 2 ] || die "--name needs a value"
            NAME="$2"
            shift 2
            ;;
        --output-dir)
            [ $# -ge 2 ] || die "--output-dir needs a value"
            OUTPUT_DIR="$2"
            shift 2
            ;;
        --work-dir)
            [ $# -ge 2 ] || die "--work-dir needs a value"
            WORK_DIR="$2"
            shift 2
            ;;
        --mode)
            [ $# -ge 2 ] || die "--mode needs a value"
            MODE="$2"
            shift 2
            ;;
        --keep-work)
            KEEP_WORK=1
            shift
            ;;
        --dry-run)
            DRY_RUN=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            die "unknown argument: $1"
            ;;
    esac
done

case "$MODE" in
    auto|docker|native) ;;
    *) die "--mode must be auto, docker or native" ;;
esac

OUTPUT_DIR="$(resolve_path "$OUTPUT_DIR")"
WORK_DIR="$(resolve_path "$WORK_DIR")"
case "$WORK_DIR" in
    *" "*) die "work directory must not contain spaces: $WORK_DIR" ;;
esac
case "$PI_USER_PASS" in
    ""|*[!A-Za-z0-9._-]*) die "SNACKATTACK_PI_USER_PASS contains unsupported characters" ;;
esac
[ -d "$STAGE_SOURCE" ] || die "missing stage directory: $STAGE_SOURCE"

if [ -z "$NAME" ]; then
    if command -v git >/dev/null 2>&1 && git -C "$GIT_REPO" rev-parse --git-dir >/dev/null 2>&1; then
        GIT_SHORT="$(git -C "$GIT_REPO" rev-parse --short=12 HEAD)"
        GIT_COMMIT="$(git -C "$GIT_REPO" rev-parse HEAD)"
        GIT_BRANCH="$(git -C "$GIT_REPO" rev-parse --abbrev-ref HEAD)"
        if [ -n "$(git -C "$GIT_REPO" status --porcelain --untracked-files=no)" ]; then
            GIT_DIRTY="true"
            NAME="snackattack-local-${GIT_SHORT}-dirty"
        else
            GIT_DIRTY="false"
            NAME="snackattack-local-${GIT_SHORT}"
        fi
    else
        GIT_COMMIT="unknown"
        GIT_SHORT="unknown"
        GIT_BRANCH="unknown"
        GIT_DIRTY="false"
        NAME="snackattack-local-unknown"
    fi
else
    GIT_COMMIT="$(git -C "$GIT_REPO" rev-parse HEAD 2>/dev/null || echo unknown)"
    GIT_BRANCH="$(git -C "$GIT_REPO" rev-parse --abbrev-ref HEAD 2>/dev/null || echo unknown)"
    if [ -n "$(git -C "$GIT_REPO" status --porcelain --untracked-files=no 2>/dev/null)" ]; then
        GIT_DIRTY="true"
    else
        GIT_DIRTY="false"
    fi
fi

case "$NAME" in
    ""|*[!a-z0-9._-]*) die "invalid --name: $NAME (use lowercase letters, digits, '.', '_' or '-')" ;;
esac

STAGE_DIR="${WORK_DIR}/stage-snackattack"
rm -rf "$STAGE_DIR"
mkdir -p "$STAGE_DIR"
cp -a "${STAGE_SOURCE}/." "$STAGE_DIR/"
rm -rf "${STAGE_DIR}/01-app/app" "${STAGE_DIR}/01-app/source-meta.txt"
mkdir -p "${STAGE_DIR}/01-app/app"
cp -a "${REPO_ROOT}/GuiApp" "${STAGE_DIR}/01-app/app/GuiApp"
rm -rf "${STAGE_DIR}/01-app/app/GuiApp/tests"
find "${STAGE_DIR}/01-app/app/GuiApp" -type d -name '__pycache__' -prune -exec rm -rf {} +
find "${STAGE_DIR}/01-app/app/GuiApp" -type f -name '*.pyc' -delete
for file in requirements.txt requirements-raspberry-pi.txt run.sh update_guard.py README.md; do
    if [ -f "${REPO_ROOT}/${file}" ]; then
        cp "${REPO_ROOT}/${file}" "${STAGE_DIR}/01-app/app/${file}"
    fi
done
chmod +x "${STAGE_DIR}/01-app/app/run.sh"
# Git for Windows checkouts can carry CRLF; pi-gen sources config/package
# files and shell scripts in Linux, where CR breaks names and syntax.
find "${STAGE_DIR}" -type f -exec grep -Il '' {} + 2>/dev/null \
    | while IFS= read -r crlf_file; do sed -i 's/\r$//' "$crlf_file"; done || true
{
    printf 'image_name=%s\n' "$NAME"
    printf 'git_commit=%s\n' "$GIT_COMMIT"
    printf 'git_branch=%s\n' "$GIT_BRANCH"
    printf 'git_dirty=%s\n' "$GIT_DIRTY"
    printf 'built_at=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
} > "${STAGE_DIR}/01-app/source-meta.txt"

if [ "$MODE" = "auto" ]; then
    if [ "$DRY_RUN" = "1" ]; then
        MODE="docker"
    elif command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
        MODE="docker"
    elif [ "$(uname -s)" = "Linux" ]; then
        MODE="native"
    else
        die "Docker is unavailable and native mode requires Linux; start Docker Desktop or use a Linux host"
    fi
fi
if [ "$MODE" = "docker" ]; then
    if [ "$DRY_RUN" != "1" ]; then
        command -v docker >/dev/null 2>&1 || die "docker command not found"
        docker info >/dev/null 2>&1 || die "Docker daemon is not running"
    fi
    STAGE_LIST_PATH="/pi-work/stage-snackattack"
    BUILD_WORK_DIR="/pi-work/work/${NAME}"
    BUILD_DEPLOY_DIR="/pi-work/deploy"
else
    [ "$(uname -s)" = "Linux" ] || die "native mode requires Linux"
    STAGE_LIST_PATH="$STAGE_DIR"
    BUILD_WORK_DIR="${WORK_DIR}/work/${NAME}"
    BUILD_DEPLOY_DIR="${WORK_DIR}/deploy"
fi

cat > "${WORK_DIR}/config" <<EOF
IMG_NAME="${NAME}"
IMG_FILENAME="${NAME}"
ARCHIVE_FILENAME="${NAME}"
PI_GEN_RELEASE="Snack Attack"
RELEASE="bookworm"
DEPLOY_COMPRESSION="xz"
COMPRESSION_LEVEL="6"
LOCALE_DEFAULT="en_GB.UTF-8"
KEYBOARD_KEYMAP="gb"
KEYBOARD_LAYOUT="English (UK)"
TIMEZONE_DEFAULT="Europe/Stockholm"
TARGET_HOSTNAME="snackattack"
FIRST_USER_NAME="pi"
FIRST_USER_PASS="${PI_USER_PASS}"
DISABLE_FIRST_BOOT_USER_RENAME="1"
WPA_COUNTRY="SE"
ENABLE_SSH="1"
STAGE_LIST="stage0 stage1 stage2 ${STAGE_LIST_PATH}"
WORK_DIR="${BUILD_WORK_DIR}"
DEPLOY_DIR="${BUILD_DEPLOY_DIR}"
EOF

if [ "$DRY_RUN" = "1" ]; then
    printf 'MODE=%s\n' "$MODE"
    printf 'STAGE_DIR=%s\n' "$STAGE_DIR"
    printf 'CONFIG=%s\n' "${WORK_DIR}/config"
    printf 'OUTPUT_DIR=%s\n' "$OUTPUT_DIR"
    exit 0
fi

command -v git >/dev/null 2>&1 || die "git is required to clone pi-gen"
PIGEN_DIR="${WORK_DIR}/pi-gen"
PIGEN_DIR_GIT="$(host_path "$PIGEN_DIR")"
if [ ! -d "${PIGEN_DIR}/.git" ]; then
    git -c core.autocrlf=false clone --branch "$PIGEN_BRANCH" --single-branch "$PIGEN_REPO_URL" "$PIGEN_DIR_GIT"
fi
git -C "$PIGEN_DIR_GIT" config core.autocrlf false
find "$PIGEN_DIR" -path "${PIGEN_DIR}/.git" -prune -o -type f -exec grep -Il $'\r' {} + 2>/dev/null \
    | while IFS= read -r crlf_file; do sed -i 's/\r$//' "$crlf_file"; done || true
echo "pi-gen commit: $(git -C "$PIGEN_DIR_GIT" rev-parse --short=12 HEAD)"

rm -rf "${WORK_DIR}/work/${NAME}" "${WORK_DIR}/deploy"
mkdir -p "${WORK_DIR}/work" "${WORK_DIR}/deploy"

if [ "$MODE" = "docker" ]; then
    docker build --build-arg BASE_IMAGE=debian:bookworm -t "$PIGEN_IMAGE" "$(host_path "$PIGEN_DIR")"
    HOST_WORK_DIR="$(host_path "$WORK_DIR")"
    VOLUME_NAME="snackattack-pi-work-$$"
    docker volume create "$VOLUME_NAME" >/dev/null
    docker run --rm \
        --volume "${HOST_WORK_DIR}:/host-work:ro" \
        --volume "${VOLUME_NAME}:/pi-work" \
        "$PIGEN_IMAGE" \
        bash -c 'rm -rf /pi-work/stage-snackattack /pi-work/config /pi-work/work /pi-work/deploy && cp -a /host-work/stage-snackattack /pi-work/stage-snackattack && cp /host-work/config /pi-work/config'
    BUILD_OK=0
    if docker run --rm --privileged \
        --name "snackattack-pi-gen-build-$$" \
        --volume "${VOLUME_NAME}:/pi-work" \
        "$PIGEN_IMAGE" \
        bash -e -o pipefail -c 'printf "#!/bin/sh\nexit 0\n" > /usr/local/sbin/sync && chmod +x /usr/local/sbin/sync && cp /usr/local/sbin/sync /usr/bin/sync && (mount binfmt_misc -t binfmt_misc /proc/sys/fs/binfmt_misc || true) && dpkg-reconfigure qemu-user-static && touch /pi-gen/stage2/SKIP_IMAGES && cd /pi-gen && ./build.sh -c /pi-work/config'; then
        BUILD_OK=1
    fi
    if [ "$BUILD_OK" -eq 1 ]; then
        docker run --rm \
            --volume "${VOLUME_NAME}:/pi-work" \
            --volume "${HOST_WORK_DIR}:/work" \
            "$PIGEN_IMAGE" \
            bash -c 'rm -rf /work/deploy && mkdir -p /work/deploy && cp -a /pi-work/deploy/. /work/deploy/'
    else
        docker run --rm \
            --volume "${VOLUME_NAME}:/pi-work" \
            --volume "${HOST_WORK_DIR}:/work" \
            "$PIGEN_IMAGE" \
            bash -c 'rm -rf /work/work && mkdir -p /work/work && (cd /pi-work && find work -maxdepth 3 -name "*.log" -print0 2>/dev/null | tar --null -T - -cf - 2>/dev/null) | (cd /work && tar xf - 2>/dev/null) || true'
    fi
    if [ "$KEEP_WORK" -eq 0 ]; then
        docker volume rm "$VOLUME_NAME" >/dev/null 2>&1 || true
    else
        echo "Docker work volume kept: $VOLUME_NAME"
    fi
    [ "$BUILD_OK" -eq 1 ] || exit 1
else
    if [ "$(id -u)" -ne 0 ]; then
        command -v sudo >/dev/null 2>&1 || die "native mode needs root or sudo"
        SUDO="sudo"
    else
        SUDO=""
    fi
    (cd "$PIGEN_DIR" && $SUDO ./build.sh -c "${WORK_DIR}/config")
fi

IMAGE_SRC="${WORK_DIR}/deploy/${NAME}.img.xz"
if [ ! -f "$IMAGE_SRC" ]; then
    printf 'error: expected image not found: %s\n' "$IMAGE_SRC" >&2
    ls -lah "${WORK_DIR}/deploy" >&2 || true
    exit 1
fi

mkdir -p "$OUTPUT_DIR"
cp "$IMAGE_SRC" "${OUTPUT_DIR}/${NAME}.img.xz"
(
    cd "$OUTPUT_DIR"
    sha256sum "${NAME}.img.xz" > "${NAME}.img.xz.sha256"
)
echo "Image: ${OUTPUT_DIR}/${NAME}.img.xz"
echo "Checksum: ${OUTPUT_DIR}/${NAME}.img.xz.sha256"
ls -lh "${OUTPUT_DIR}/${NAME}.img.xz"

if [ "$KEEP_WORK" -eq 0 ]; then
    rm -rf "${WORK_DIR}/work" "${WORK_DIR}/deploy"
fi
