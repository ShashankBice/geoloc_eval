# Sourced by pixi on every `pixi shell` / `pixi run` (see [tool.pixi.activation]).
# Puts Ames Stereo Pipeline on PATH, installing it on first use if needed.
#
# Order of preference:
#   1. $GEOLOC_ASP_DIR            an ASP install you point to explicitly
#   2. <repo>/.asp/current         installed by scripts/install_asp.sh
#   3. an ASP already on PATH      (e.g. a cluster install in ~/.bashrc)
#   4. otherwise download it now   (skip with GEOLOC_ASP_AUTO_INSTALL=0)
# This file is sourced: no `exit`, no `set -e`, messages to stderr only.

# ASP's launcher would otherwise pick pixi's python for sparse_disp & co.
# Set it empty rather than unset: pixi only carries over variables the script
# sets or changes, so an `unset` is lost. ASP treats "" the same as unset.
export ASP_PYTHON_MODULES_PATH=""

_geoloc_root="${PIXI_PROJECT_ROOT:-$(pwd)}"
_geoloc_asp=""

if [ -n "${GEOLOC_ASP_DIR:-}" ]; then
  _geoloc_asp="${GEOLOC_ASP_DIR}"
elif [ -x "${_geoloc_root}/.asp/current/bin/stereo" ]; then
  _geoloc_asp="${_geoloc_root}/.asp/current"
elif command -v stereo >/dev/null 2>&1; then
  :   # use the ASP already on PATH
elif [ "${GEOLOC_ASP_AUTO_INSTALL:-1}" != "0" ]; then
  { echo "[geolocation_assessment] Ames Stereo Pipeline not found; installing it into ${_geoloc_root}/.asp (one time)..." >/dev/tty; } 2>/dev/null || echo "[geolocation_assessment] Ames Stereo Pipeline not found; installing it into ${_geoloc_root}/.asp (one time)..." >&2
  # pixi hides activation-script output; write progress to the terminal if there is one.
  if { : >/dev/tty; } 2>/dev/null; then
    bash "${_geoloc_root}/scripts/install_asp.sh" 2>/dev/tty
  else
    bash "${_geoloc_root}/scripts/install_asp.sh"
  fi
  if [ -x "${_geoloc_root}/.asp/current/bin/stereo" ]; then
    _geoloc_asp="${_geoloc_root}/.asp/current"
  else
    echo "[geolocation_assessment] ASP install failed; run 'pixi run install-asp' to retry." >&2
  fi
fi

if [ -n "${_geoloc_asp}" ]; then
  # Append, not prepend: ASP's bin also ships python, pip and gdal*/ogr* tools,
  # which must not shadow the pixi env's own. ASP-only tools (stereo, ipfind,
  # ipmatch, parallel_stereo, ...) are still found.
  export PATH="${PATH}:${_geoloc_asp}/bin"
  export GEOLOC_ASP_DIR="${_geoloc_asp}"
fi
unset _geoloc_root _geoloc_asp
