#!/usr/bin/env bash
# Install a prebuilt Ames Stereo Pipeline (ASP) into <repo>/.asp/ and point
# <repo>/.asp/current at it.
#
# Which build:
#   * <repo>/asp-pin.txt, if present (the default): the build pinned there for
#     this platform, downloaded from the URL listed and checked against its
#     sha256. Every checkout runs the build its own asp-pin.txt names.
#   * without asp-pin.txt: a build from the ASP GitHub releases, chosen by
#     ASP_RELEASE=latest (default, the daily build) | stable | X.Y.Z.
#
# Usage:  pixi run install-asp              install / switch to the build wanted
#         ASP_FORCE=1 pixi run install-asp  download and unpack it again
#         bash scripts/install_asp.sh --check
#             exit 0 if .asp/current is already the build wanted; no output,
#             no network (used by scripts/activate_asp.sh)
#
# All messages go to stderr, so this is safe to call from a pixi activation script.
set -euo pipefail

log() { echo "[install-asp] $*" >&2; }

REPO="NeoGeographyToolkit/StereoPipeline"
ROOT="${PIXI_PROJECT_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
ASP_HOME="${ROOT}/.asp"
PIN_FILE="${ROOT}/asp-pin.txt"
CHECK_ONLY=0
[[ "${1:-}" == "--check" ]] && CHECK_ONLY=1

case "$(uname -s)-$(uname -m)" in
  Linux-x86_64)            PLAT="x86_64-Linux" ;;
  Linux-aarch64)           PLAT="aarch64-Linux" ;;
  Darwin-arm64)            PLAT="arm64-OSX" ;;
  Darwin-x86_64)           PLAT="x86_64-OSX" ;;
  *) log "No prebuilt ASP for $(uname -s)-$(uname -m)."; exit 1 ;;
esac

installed() { [[ -x "${ASP_HOME}/current/bin/stereo" ]]; }
current_name() { readlink "${ASP_HOME}/current" 2>/dev/null || true; }

# --- what is wanted -----------------------------------------------------------
PIN_URL="" PIN_SHA="" PIN_NAME=""
if [[ -f "${PIN_FILE}" ]]; then
  read -r PIN_SHA PIN_URL <<<"$(awk -v p="${PLAT}" '$1 == p { print $2, $3; exit }' "${PIN_FILE}")"
  if [[ -z "${PIN_URL}" ]]; then
    log "asp-pin.txt pins no ASP build for ${PLAT}."
    exit 1
  fi
  PIN_NAME="$(basename "${PIN_URL}" .tar.bz2)"
  [[ -n "${ASP_RELEASE:-}" && ${CHECK_ONLY} == 0 ]] && log "Ignoring ASP_RELEASE=${ASP_RELEASE}: asp-pin.txt pins ${PIN_NAME}."
fi
RELEASE="${ASP_RELEASE:-latest}"

# Is .asp/current already what we want? Pinned: exactly that build. Not
# pinned: any working install for latest/stable (update with ASP_FORCE=1),
# but a requested tag such as 3.6.0 always goes on so we can switch to it.
satisfied() {
  installed || return 1
  if [[ -n "${PIN_NAME}" ]]; then
    [[ "$(current_name)" == "${PIN_NAME}" ]]
  else
    case "${RELEASE}" in latest|daily|stable) return 0 ;; *) return 1 ;; esac
  fi
}

if [[ ${CHECK_ONLY} == 1 ]]; then
  satisfied
  exit $?
fi
if [[ "${ASP_FORCE:-0}" != "1" ]] && satisfied; then
  log "ASP $(current_name) is installed in ${ASP_HOME}; set ASP_FORCE=1 to reinstall it."
  exit 0
fi

# --- helpers --------------------------------------------------------------------
sha256_of() {
  if command -v sha256sum >/dev/null 2>&1; then sha256sum "$1"; else shasum -a 256 "$1"; fi | awk '{ print $1 }'
}

api() { curl -fsSL -H "Accept: application/vnd.github+json" "$@"; }
urls() { grep -o '"browser_download_url": *"[^"]*"' | sed 's/.*"\(https[^"]*\)"/\1/' | grep -- "-${PLAT}\.tar\.bz2$"; }

resolve_url() {
  case "$1" in
    stable)  # newest release whose tag is a plain version number (X.Y.Z)
      api "https://api.github.com/repos/${REPO}/releases?per_page=30" | urls \
        | grep -E '/download/[0-9]+\.[0-9]+\.[0-9]+/' | head -n1 || true ;;
    daily|latest)
      api "https://api.github.com/repos/${REPO}/releases/latest" | urls | head -n1 || true ;;
    *)
      api "https://api.github.com/repos/${REPO}/releases/tags/$1" | urls | head -n1 || true ;;
  esac
}

# fetch_unpack URL_OR_PATH NAME [SHA256]: put the tarball's NAME/ folder in .asp/.
fetch_unpack() {
  local src="$1" name="$2" want="${3:-}" tmp="${ASP_HOME}/.tmp.$$" got
  rm -rf "${tmp}"; mkdir -p "${tmp}"
  log "Downloading ${src}"
  log "(~0.4-0.7 GB download, ~2 GB unpacked; this happens once)"
  case "${src}" in
    http://*|https://*) curl -fL --retry 3 -o "${tmp}/asp.tar.bz2" "${src}" || return 1 ;;
    *)                  cp "${src}" "${tmp}/asp.tar.bz2" || return 1 ;;
  esac
  if [[ -n "${want}" ]]; then
    got="$(sha256_of "${tmp}/asp.tar.bz2")"
    if [[ "${got}" != "${want}" ]]; then
      log "Checksum mismatch for ${src}: expected ${want}, got ${got}. Not installing it."
      return 1
    fi
    log "Checksum OK (sha256 ${want})"
  fi
  tar -xjf "${tmp}/asp.tar.bz2" -C "${tmp}" || return 1
  rm -rf "${ASP_HOME:?}/${name}"
  mv "${tmp}/${name}" "${ASP_HOME}/${name}"
  rm -rf "${tmp}"
}

# use NAME: make .asp/current point at .asp/NAME if that build runs here.
use() {
  if "${ASP_HOME}/$1/bin/stereo" --version >/dev/null 2>&1; then
    ln -sfn "$1" "${ASP_HOME}/current"
    log "Installed $("${ASP_HOME}/current/bin/stereo" --version 2>&1 | head -n1) -> ${ASP_HOME}/current"
    return 0
  fi
  log "$1 does not run on this machine:"
  "${ASP_HOME}/$1/bin/stereo" --version 2>&1 | grep -m1 -iE 'not found|error' >&2 || true
  return 1
}

# --- install ----------------------------------------------------------------------
mkdir -p "${ASP_HOME}"

# Simple portable lock so parallel jobs (e.g. Slurm arrays) do not all download at once.
LOCK="${ASP_HOME}/.lock"
for i in $(seq 1 720); do
  mkdir "${LOCK}" 2>/dev/null && break
  [[ $i == 1 ]] && log "Another install is running; waiting..."
  sleep 5
done
[[ -d "${LOCK}" ]] || { log "Timed out waiting for ${LOCK}"; exit 1; }
trap 'rm -rf "${LOCK}" "${ASP_HOME}/.tmp.$$"' EXIT

if [[ "${ASP_FORCE:-0}" != "1" ]] && satisfied; then
  exit 0   # someone else finished while we waited
fi

if [[ -n "${PIN_NAME}" ]]; then
  # Pinned build: that one or nothing.
  if [[ "${ASP_FORCE:-0}" == "1" || ! -x "${ASP_HOME}/${PIN_NAME}/bin/stereo" ]]; then
    fetch_unpack "${PIN_URL}" "${PIN_NAME}" "${PIN_SHA}" || { log "Could not install the pinned ASP ${PIN_NAME}."; exit 1; }
  fi
  use "${PIN_NAME}" && exit 0
  log "The ASP build pinned in asp-pin.txt does not run on this machine."
  exit 1
fi

# Not pinned. If the requested build does not run here, try the other one: a
# stable release can need a newer glibc than this machine has (ASP 3.7.0 needs
# GLIBC 2.29; RHEL 8 has 2.28), and a daily build can have a bad day. A tag
# such as 3.6.0 has no fallback.
CANDIDATES=("${RELEASE}")
case "${RELEASE}" in
  stable)       CANDIDATES+=("latest") ;;
  latest|daily) CANDIDATES+=("stable") ;;
esac

for rel in "${CANDIDATES[@]}"; do
  URL="$(resolve_url "${rel}")"
  if [[ -z "${URL}" ]]; then
    log "Could not find an ASP '${rel}' tarball for ${PLAT} on GitHub."
    continue
  fi
  NAME="$(basename "${URL}" .tar.bz2)"
  if [[ "${ASP_FORCE:-0}" == "1" || ! -x "${ASP_HOME}/${NAME}/bin/stereo" ]]; then
    fetch_unpack "${URL}" "${NAME}" || continue
  fi
  use "${NAME}" && exit 0
  rm -rf "${ASP_HOME:?}/${NAME}"
done

log "No ASP build that runs on this machine was installed."
exit 1
