# Changelog

## v0.1.0 — 2026-11-30

First working release, validated on a real Nokia N73 (0421:0486, USB mode
"PC Suite").

- USB discovery for the N73 and both CDC-OBEX channels.
- OBEX FTP over channel 1 ("PC Suite Services"): listing, recursive tree,
  streaming GET/PUT, MKDIR, DELETE.
- `probe` for both channels with FBS/no-Target/OPP CONNECT targets.
- `install` helper that copies `.sis`/`.sisx`/`.jar`/`.jad` to
  `C:/Data/Installs` and verifies the size. Automatic installer launch is
  not possible because the N73 exposes no OBEX Push over USB.
- udev setup script for `0421:0486` using `uaccess` (no `chmod 666`).
- Round-trip checksums verified for a 30 KiB text file and a 200 KiB
  binary; reference OpenOBEX/ObexFTP cross-check.
- 27 offline tests covering paths, XML listings, PyOBEX compatibility,
  streaming PUT and CLI guards.
- Hardened v0.1.0 release: no personal paths or identifiers in the
  repository, only `pyusb` as a runtime dependency, GPL-3.0-or-later.
- The entire CLI interface is in English: help, progress output, errors,
  hints and log messages. Phone-supplied text (such as volume labels) is
  displayed unchanged.
