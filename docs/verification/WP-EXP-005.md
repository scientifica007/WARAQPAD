# WP-EXP-005 — Native Wayland protocol verification

**Result: PASS — direct Wayland window creation and buffer submission observed.**

- Test date: 23 December 2026
- Application: [WARAQPAD 1.0.0 stable](https://github.com/scientifica007/WARAQPAD/releases/tag/v1.0.0), installed Debian package
- Environment: Ubuntu 26.04.1 LTS, GNOME Wayland
- Test profiles: disposable, synthetic data, independent D-Bus sessions
- Tested release commit: `231626d41099fc6ee8c731d813c865141a1f26d5`

## Objective

Verify native Wayland operation using client-side protocol evidence rather than inferring it solely from GTK4 or the desktop session type.

## Method

The [verification script](waraqpad-wayland-verify.sh) launches the installed application twice with isolated HOME and XDG data, configuration, cache and state directories. It retains access to the current compositor. Each launch has a ten-second timeout, with client-side protocol tracing enabled using `WAYLAND_DEBUG=client`. Raw traces remain temporary; the script reports only selected protocol evidence and counts.

- **NW-01 — default backend, notes manager:** no GDK backend override; the X11 DISPLAY variable was available in the original test.
- **NW-02 — forced Wayland, sticky note:** `GDK_BACKEND=wayland`, with DISPLAY and XAUTHORITY absent from the test process environment.
- **NW-03 — protocol evidence:** identify linked XDG and Wayland surface object IDs, detect toplevel creation, configure and acknowledgement messages, and a non-null buffer attachment followed by a commit on the linked Wayland surface.

## Observed results

| Observation | NW-01: manager | NW-02: note |
|---|---:|---:|
| Wayland registry requests | 4 | 5 |
| XDG surface links | 1 | 1 |
| Toplevel surfaces meeting the protocol criteria | 1 | 1 |
| Isolated synthetic database created | Yes | Yes |
| Exit code (expected test timeout) | 124 | 124 |
| Result | PASS | PASS |

In both independent launches, the analyzer reported the following object relationship and message evidence:

```text
EVIDENCE: xdg_surface 49 -> wl_surface 46: get_toplevel; configure; ack_configure; non-null buffer attach; commit
PASS: direct Wayland toplevel and rendered buffer verified.
```

Object IDs are local to each connection; they are not stable identifiers or necessarily the same on another run.

```text
NW-01 default GTK backend (manager): PASS
NW-02 forced Wayland, no DISPLAY/XAUTHORITY (note): PASS
NW-03 protocol evidence: PASS in both cases
FINAL: PASS — native Wayland observed in default and forced cases.
```

## Reproduce

Install the official WARAQPAD 1.0.0 package and open a terminal in a GNOME Wayland session. Download the companion script and review it before executing it. The script requires Bash, Python 3, dbus-run-session, timeout and mktemp; no sudo, package changes or network access are required during the test.

```sh
bash waraqpad-wayland-verify.sh
```

Two temporary test windows may appear. Do not interact with them. The test uses a separate profile and D-Bus session for each launch and removes temporary profiles and logs at exit. The default test permits normal X11 authentication configuration when available, without publishing it. It does not disable XWayland globally.

Script SHA-256 (exact script used for this report):

```text
65713ef7cbfcbffa43c51887251a1770c8b3e568684e27800b9f11f0f18ec377
```

## Interpretation and limitations

WARAQPAD 1.0.0 directly created Wayland toplevel surfaces and submitted non-null buffers in the tested default and forced-Wayland cases. XWayland was not needed to display the tested windows. This supports the statement **Native Wayland support experimentally verified on Ubuntu 26.04.1 LTS with GNOME.**

The test does not establish universal compositor compatibility, all window-management features, the absence of every possible X11 connection, or every application workflow. Buffer submission is not an independent measurement of pixel presentation. Removing X11 environment variables is not a system-wide X11 access prohibition. The analyzer checks message presence for linked objects and the buffer-attachment/commit relationship; it is not a full protocol conformance checker. Alternate protocol trace formats may require analyzer adjustments.

This report records the experimenter's terminal summary. Raw traces were removed as designed and are not available for independent retrospective inspection; the script permits a fresh replication. No personal notes, credentials, private paths or raw diagnostic logs are published.

This is post-release documentation. The released DEB, tagged source and application code are unchanged.
