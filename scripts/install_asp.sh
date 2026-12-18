#!/usr/bin/env bash
# Download and unpack a prebuilt Ames Stereo Pipeline (ASP) release from GitHub
# into <repo>/.asp/, and point <repo>/.asp/current at it.
#
# Usage:  pixi run install-asp            (latest stable release, e.g. 3.7.0)
#         ASP_RELEASE=daily pixi run install-asp     (newest daily build)
#         ASP_RELEASE=3.6.0 pixi run install-asp     (a specific release tag)
#         ASP_FORCE=1 pixi run install-asp           (reinstall even if present)
#
# All messages go to stderr, so this is safe to call from a pixi activation script.
set -euo pipefail

log() { echo "[install-asp] $*" >&2; }

REPO="NeoGeographyToolkit/StereoPipeline"
ROOT="${PIXI_PROJECT_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
ASP_HOME="${ROOT}/.asp"
RELEASE="${ASP_RELEASE:-stable}"

if [[ -x "${ASP_HOME}/current/bin/stereo" && "${ASP_FORCE:-0}" != "1" ]]; then
  log "ASP already installed at $(readlink "${ASP_HOME}/current" || echo "${ASP_HOME}/current"); set ASP_FORCE=1 to reinstall."
  exit 0
fi

case "$(uname -s)-$(uname -m)" in
  Linux-x86_64)            PLAT="x86_64-Linux" ;;
  Linux-aarch64)           PLAT="aarch64-Linux" ;;
  Darwin-arm64)            PLAT="arm64-OSX" ;;
  Darwin-x86_64)           PLAT="x86_64-OSX" ;;
  *) log "No prebuilt ASP for $(uname -s)-$(uname -m)."; exit 1 ;;
esac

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

if [[ -x "${ASP_HOME}/current/bin/stereo" && "${ASP_FORCE:-0}" != "1" ]]; then
  exit 0   # someone else finished while we waited
fi

# A stable release can be built against a newer glibc than this machine has
# (e.g. ASP 3.7.0 needs GLIBC 2.29; RHEL 8 has 2.28). Then fall back to the
# daily build, which has run on RHEL 8.
CANDIDATES=("${RELEASE}")
[[ "${RELEASE}" == "stable" ]] && CANDIDATES+=("daily")

for rel in "${CANDIDATES[@]}"; do
  URL="$(resolve_url "${rel}")"
  if [[ -z "${URL}" ]]; then
    log "Could not find an ASP '${rel}' tarball for ${PLAT} on GitHub."
    continue
  fi
  NAME="$(basename "${URL}" .tar.bz2)"

  if [[ ! -x "${ASP_HOME}/${NAME}/bin/stereo" ]]; then
    log "Downloading ${URL}"
    log "(~0.4-0.7 GB download, ~2 GB unpacked; this happens once)"
    TMP="${ASP_HOME}/.tmp.$$"
    rm -rf "${TMP}"; mkdir -p "${TMP}"
    curl -fL --retry 3 "${URL}" | tar -xjf - -C "${TMP}"
    rm -rf "${ASP_HOME:?}/${NAME}"
    mv "${TMP}/${NAME}" "${ASP_HOME}/${NAME}"
  fi

  if "${ASP_HOME}/${NAME}/bin/stereo" --version >/dev/null 2>&1; then
    ln -sfn "${NAME}" "${ASP_HOME}/current"
    log "Installed $("${ASP_HOME}/current/bin/stereo" --version 2>&1 | head -n1) -> ${ASP_HOME}/current"
    exit 0
  fi
  log "${NAME} does not run on this machine:"
  "${ASP_HOME}/${NAME}/bin/stereo" --version 2>&1 | grep -m1 -iE 'not found|error' >&2 || true
  rm -rf "${ASP_HOME:?}/${NAME}"
done

log "No ASP build that runs on this machine was installed."
exit 1
