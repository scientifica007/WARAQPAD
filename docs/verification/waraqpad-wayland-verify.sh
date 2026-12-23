#!/usr/bin/env bash
# WP-EXP-005: verify the installed stable app on the current Wayland compositor.
# No sudo, no network, no real WARAQPAD profile, no package changes.
set -euo pipefail
umask 077
export LC_ALL=C

printf '%s\n' '========== WP-EXP-005 — NATIVE WAYLAND =========='
for cmd in dbus-run-session timeout python3 mktemp; do
  command -v "$cmd" >/dev/null || { echo "NOT VERIFIED: missing $cmd"; exit 1; }
done
[[ -x /usr/bin/waraqpad ]] || { echo 'NOT VERIFIED: installed launcher missing'; exit 1; }
version=$(/usr/bin/waraqpad --version)
printf 'Application: %s\n' "$version"
[[ "$version" == 'WARAQPAD 1.0.0' ]] || { echo 'NOT VERIFIED: unexpected version'; exit 1; }
printf 'Session type: %s\n' "${XDG_SESSION_TYPE:-unset}"
[[ "${XDG_SESSION_TYPE:-}" == wayland ]] || { echo 'NOT VERIFIED: current session is not identified as Wayland'; exit 1; }
[[ -n "${XDG_RUNTIME_DIR:-}" && -d "$XDG_RUNTIME_DIR" ]] || { echo 'NOT VERIFIED: missing session runtime directory'; exit 1; }
wl=${WAYLAND_DISPLAY:-wayland-0}
if [[ "$wl" = /* ]]; then socket=$wl; else socket="$XDG_RUNTIME_DIR/$wl"; fi
[[ -S "$socket" ]] || { echo 'NOT VERIFIED: Wayland socket not found'; exit 1; }
[[ -z "${WAYLAND_SOCKET:-}" ]] || { echo 'NOT VERIFIED: inherited Wayland file descriptor requires a separate test'; exit 1; }
echo 'Wayland socket: present'
printf 'Original GDK_BACKEND: %s\n' "${GDK_BACKEND:-unset}"
if [[ -n "${DISPLAY:-}" ]]; then echo 'Default case: X11 DISPLAY available'; else echo 'Default case: X11 DISPLAY absent'; fi
root=$(mktemp -d "${TMPDIR:-/tmp}/wp-exp-005.XXXXXXXX")
trap 'rm -rf -- "$root"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# Analyze only protocol object IDs and message types. Do not print raw logs.
cat > "$root/analyze.py" <<'PY'
import re, sys
from pathlib import Path
p = Path(sys.argv[1]); s = p.read_text(errors='replace')
# libwayland uses @ or # depending on version; direction markers are not required.
obj = r'[@#]'
links = re.findall(r'xdg_wm_base'+obj+r'\d+\.get_xdg_surface\(new id xdg_surface'+obj+r'(\d+),\s*wl_surface'+obj+r'(\d+)\)', s)
verified = []
for x, w in links:
    xp = r'xdg_surface'+obj+x+r'\.'
    wp = r'wl_surface'+obj+w+r'\.'
    top = bool(re.search(xp+r'get_toplevel\(', s))
    cfg = bool(re.search(xp+r'configure\(', s))
    ack = bool(re.search(xp+r'ack_configure\(', s))
    # A non-null wl_buffer attachment followed by a commit on this surface.
    attach_commit = bool(re.search(wp+r'attach\(wl_buffer'+obj+r'\d+[^\n]*\).*?'+wp+r'commit\(', s, re.S))
    if top and cfg and ack and attach_commit:
        verified.append((x,w))
print('Wayland registry requests:', len(re.findall(r'wl_display'+obj+r'\d+\.get_registry\(', s)))
print('XDG surface links:', len(links))
print('Verified toplevel surfaces (configure + ack + buffer + commit):', len(set(verified)))
for x,w in sorted(set(verified)):
    print(f'EVIDENCE: xdg_surface {x} -> wl_surface {w}: get_toplevel; configure; ack_configure; non-null buffer attach; commit')
# Detect common failure conditions but do not disclose raw diagnostics.
for label, regex in [('display connection error', r'cannot open display|failed to open display|Failed to connect to Wayland'),('Python exception',r'Traceback \(most recent call last\)'),('application database error',r'Cannot open your notes|Unable to read the notes database')]:
    if re.search(regex,s,re.I):
        print('WARNING:',label)
        sys.exit(2)
if not verified:
    print('NOT VERIFIED: no complete surface evidence detected (may require log-format review).')
    sys.exit(1)
print('PASS: direct Wayland toplevel and rendered buffer verified.')
PY

run_case() {
  local name=$1 mode=$2 status=0 check=0
  local d="$root/$name"
  mkdir -p "$d/home" "$d/config" "$d/data" "$d/cache" "$d/state"
  local -a e=("PATH=/usr/bin:/bin" "HOME=$d/home" "LANG=C.UTF-8"
    "XDG_CONFIG_HOME=$d/config" "XDG_DATA_HOME=$d/data"
    "XDG_CACHE_HOME=$d/cache" "XDG_STATE_HOME=$d/state"
    "XDG_RUNTIME_DIR=$XDG_RUNTIME_DIR" "WAYLAND_DISPLAY=$wl"
    "XDG_SESSION_TYPE=wayland" "XDG_CURRENT_DESKTOP=GNOME"
    "GSETTINGS_BACKEND=memory" "GIO_USE_VFS=local" "GTK_A11Y=none" "NO_AT_BRIDGE=1"
    "WAYLAND_DEBUG=client")
  if [[ "$name" == NW-01 ]]; then
    # Allow either display backend; do not force GDK's choice.
    [[ -z "${DISPLAY:-}" ]] || e+=("DISPLAY=$DISPLAY")
    if [[ -n "${XAUTHORITY:-}" ]]; then e+=("XAUTHORITY=$XAUTHORITY");
    elif [[ -f "$HOME/.Xauthority" ]]; then e+=("XAUTHORITY=$HOME/.Xauthority"); fi
  else
    # env -i also removes DISPLAY, XAUTHORITY, and any inherited backend override.
    e+=("GDK_BACKEND=wayland")
  fi
  printf '\n========== %s (%s) ==========\n' "$name" "$mode"
  echo 'A temporary test window may appear; do not type or interact with it.'
  env -i "${e[@]}" dbus-run-session -- timeout --signal=TERM --kill-after=3s 10s /usr/bin/waraqpad "$mode" >"$d/protocol.log" 2>&1 || status=$?
  printf 'Exit status: %s (124 = expected test timeout)\n' "$status"
  python3 "$root/analyze.py" "$d/protocol.log" || check=$?
  if [[ "$status" != 124 && "$status" != 0 ]]; then
    echo 'NOT VERIFIED: unexpected application/runner exit.'; return 1
  fi
  if [[ ! -f "$d/data/waraqpad/notes.sqlite3" ]]; then
    echo 'NOT VERIFIED: expected isolated database was not created.'; return 1
  fi
  echo 'Isolated synthetic database: created'
  [[ "$check" == 0 ]] || return 1
}

r1=FAIL; r2=FAIL
if run_case NW-01 --manager; then r1=PASS; fi
if run_case NW-02 --new; then r2=PASS; fi
printf '\n========== SUMMARY ==========\nNW-01 default GTK backend (manager): %s\nNW-02 forced Wayland, no DISPLAY/XAUTHORITY (note): %s\n' "$r1" "$r2"
if [[ "$r1" == PASS && "$r2" == PASS ]]; then
  echo 'NW-03 protocol evidence: PASS in both cases'
  echo 'FINAL: PASS — native Wayland observed in default and forced cases.'
  echo 'Scope: installed WARAQPAD 1.0.0, current GNOME Wayland session; isolated test profiles.'
  echo 'No source/package changes; temporary logs and test profiles removed on exit.'
else
  echo 'FINAL: NOT FULLY VERIFIED — inspect the reported evidence before making a claim.'
  echo 'Temporary logs and test profiles removed on exit; real WARAQPAD data not targeted.'
  exit 1
fi
