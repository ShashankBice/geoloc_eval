# Sourced by pixi on every `pixi shell` / `pixi run` (see [tool.pixi.activation]).
# Puts Ames Stereo Pipeline on PATH, installing it first if needed.
#
# Order of preference:
#   1. $GEOLOC_ASP_DIR            an ASP install you point to explicitly
#   2. <repo>/.asp/current         if it is the build asp-pin.txt pins (or, with
#                                  no asp-pin.txt, any build install_asp.sh put there)
#   3. an ASP already on PATH      only when there is no asp-pin.txt
#   4. otherwise install it now    the pinned build (skip with GEOLOC_ASP_AUTO_INSTALL=0)
# This file is sourced: no `exit`, no `set -e`, messages to stderr only.

# ASP's launcher would otherwise pick pixi's python for sparse_disp & co.
# Set it empty rather than unset: pixi only carries over variables the script
# sets or changes, so an `unset` is lost. ASP treats "" the same as unset.
export ASP_PYTHON_MODULES_PATH=""

_geoloc_root="${PIXI_PROJECT_ROOT:-$(pwd)}"
_geoloc_asp=""

_geoloc_say() {
  # pixi hides activation-script output; write to the terminal if there is one.
  { echo "[geolocation_assessment] $*" >/dev/tty; } 2>/dev/null || echo "[geolocation_assessment] $*" >&2
}

if [ -n "${GEOLOC_ASP_DIR:-}" ] && [ "${GEOLOC_ASP_DIR}" != "${_geoloc_root}/.asp/current" ]; then
  _geoloc_asp="${GEOLOC_ASP_DIR}"
elif bash "${_geoloc_root}/scripts/install_asp.sh" --check 2>/dev/null; then
  _geoloc_asp="${_geoloc_root}/.asp/current"
elif [ ! -f "${_geoloc_root}/asp-pin.txt" ] && command -v stereo >/dev/null 2>&1; then
  :   # no pin: use the ASP already on PATH
elif [ "${GEOLOC_ASP_AUTO_INSTALL:-1}" != "0" ]; then
  if [ -f "${_geoloc_root}/asp-pin.txt" ]; then
    _geoloc_say "Installing the Ames Stereo Pipeline build pinned in asp-pin.txt into ${_geoloc_root}/.asp ..."
  else
    _geoloc_say "Ames Stereo Pipeline not found; installing it into ${_geoloc_root}/.asp (one time)..."
  fi
  if { : >/dev/tty; } 2>/dev/null; then
    bash "${_geoloc_root}/scripts/install_asp.sh" 2>/dev/tty
  else
    bash "${_geoloc_root}/scripts/install_asp.sh"
  fi
  if bash "${_geoloc_root}/scripts/install_asp.sh" --check 2>/dev/null; then
    _geoloc_asp="${_geoloc_root}/.asp/current"
  else
    _geoloc_say "ASP install failed; run 'pixi run install-asp' to retry."
  fi
else
  _geoloc_say "The ASP build pinned in asp-pin.txt is not installed; run 'pixi run install-asp'."
fi

if [ -n "${_geoloc_asp}" ]; then
  # Drop any other ASP from PATH (e.g. a cluster install added in ~/.bashrc):
  # it would come first and shadow the build chosen above.
  _geoloc_path=""
  _geoloc_ifs="${IFS}"; IFS=:
  for _geoloc_d in ${PATH}; do
    if [ -x "${_geoloc_d}/parallel_stereo" ] && [ "${_geoloc_d}" != "${_geoloc_asp}/bin" ]; then
      echo "[geolocation_assessment] Removed another ASP from PATH: ${_geoloc_d}" >&2
      continue
    fi
    _geoloc_path="${_geoloc_path:+${_geoloc_path}:}${_geoloc_d}"
  done
  IFS="${_geoloc_ifs}"
  # Append, not prepend: ASP's bin also ships python, pip and gdal*/ogr* tools,
  # which must not shadow the pixi env's own. ASP-only tools (stereo, ipfind,
  # ipmatch, parallel_stereo, ...) are still found.
  case ":${_geoloc_path}:" in
    *":${_geoloc_asp}/bin:"*) export PATH="${_geoloc_path}" ;;
    *)                        export PATH="${_geoloc_path}:${_geoloc_asp}/bin" ;;
  esac
  export GEOLOC_ASP_DIR="${_geoloc_asp}"
fi
unset _geoloc_root _geoloc_asp _geoloc_path _geoloc_ifs _geoloc_d
unset -f _geoloc_say
