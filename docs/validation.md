# Validation journal

Date: **2026-11-30**. Device: Nokia N73, USB ID `0421:0486`, USB mode
**PC Suite**. Host: EndeavourOS/Arch, kernel 7.1.8, Python 3.14.7,
pyusb 1.3.1, libusb 1.0.30.

## 1. USB access

The installed rule is `scripts/70-nokia-n73.rules`:

```
SUBSYSTEM=="usb", ATTR{idVendor}=="0421", ATTR{idProduct}=="0486", TAG+="uaccess"
```

- The `70-*` prefix is processed before `73-seat-late.rules`, which applies
  the `uaccess` ACL.
- After `sudo ./scripts/setup-usb.sh` and replugging the cable,
  `getfacl /dev/bus/usb/001/018` showed a real ACL of the form
  `user:<login>:rw-`.
- `chmod 666` was not used. Before the rule the device was `root:root 0644`
  and CONNECT failed.

## 2. Reference OpenOBEX + ObexFTP build

The system `cmake` 4.5.1 on the test machine could not start because
`libjsoncpp.so.27` was missing while the installed jsoncpp package provided
`libjsoncpp.so.26`. The reference build used a local `cmake` 4.4.5 from a
Python virtual environment. No system package was replaced.

| Component | Version | Prefix |
|---|---|---|
| OpenOBEX | 1.7.2 | `$WORK/prefix` |
| ObexFTP | 0.24.2 | `$WORK/prefix` |

`WORK` defaults to `${TMPDIR:-/tmp}/n73-ref`. `cmake --install` was run with
`DESTDIR`, so OpenOBEX's udev rule did not land in `/usr`. In the ObexFTP
source copy, `swig`, `doc` and `fuse` were disabled because the CLI does not
need them. The build is reproducible with `scripts/build-reference.sh`.

## 3. OBEX channels

`obexftp -u` (reference build) reported:

```
0 (Nokia N73 ... Interface description: SYNCML-SYNC)
1 (Nokia N73 ... Interface description: PC Suite Services)
```

`n73ctl probe` tried CONNECT with three Target values:

| Channel | Target | Result |
|---|---|---|
| 0 SYNCML-SYNC | `fbs` (Folder Browsing) | ❌ Not Found (0xC4) |
| 0 SYNCML-SYNC | no Target | ✅ CONNECT |
| 0 SYNCML-SYNC | `opp` (0x1105) | ❌ Not Found |
| 1 PC Suite Services | `fbs` | ✅ CONNECT + root listing |
| 1 PC Suite Services | no Target | ✅ CONNECT |
| 1 PC Suite Services | `opp` | ❌ Not Found |

Conclusions:

- File access is available **only on channel 1** with the Folder Browsing
  Target UUID `F9EC7BC4-953C-11D2-984E-525400DC9E09`.
- Channel 0 is SyncML. It accepts a CONNECT without a Target but is not a
  file service.
- **OBEX Object Push over USB is not available.** A further test sent a PUT
  without SETPATH after CONNECT:
  - channel 1, FBS → `Not Found`;
  - channel 1, no Target → `Not Found`;
  - channel 0, no Target → `Database Locked` (0xCF).

  The USB channels therefore do not export an OPP service, and an
  installer cannot be started from the PC through them.

## 4. Listings

```
$ n73ctl ls
C:            # label: "Пам'ять телефону" (phone memory)

$ n73ctl ls -l C:/
d ...  RWD DEV            Data/
- ...  104 B  RWD         preInstalledAppsCache.dat

$ n73ctl ls -l C:/Data
Documents/ Games/ Images/ Installs/ NEF/ Others/ Sounds/ Videos/
```

`E:` was absent from the root listing because no miniSD card was inserted.
Work with `E:` is therefore **not verified**; the path logic is identical to
`C:`.

`n73ctl info` also retrieved `x-obex/capability`:

```
Manufacturer: Nokia
Model: ...
OBEX MTU: 16384 B (phone advertised 65535)
```

## 5. File transfer

### 5.1 Reference ObexFTP

```
$ obexftp -u 1 -c "C:/Data" -p test.txt     # 5433 B
$ obexftp -u 1 -c "C:/Data" -g test.txt
```

The SHA-256 of the original and the copy matched, and `cmp` reported no
difference. The reference `obexftp` exits with code 255 even after a
successful operation.

### 5.2 n73ctl: text file

```
$ n73ctl put n73ctl-cli-test.txt C:/Data/n73ctl-test
OK: ... (30.3 KiB)

$ n73ctl get C:/Data/n73ctl-test/n73ctl-cli-test.txt back/n73ctl-cli-test.txt
OK: ... (30.3 KiB)
```

```
28ca2add2bc00b4cf86c1381358386af2c82994e21fecb4f3ed020c01f528d8d  n73ctl-cli-test.txt
28ca2add2bc00b4cf86c1381358386af2c82994e21fecb4f3ed020c01f528d8d  back/n73ctl-cli-test.txt
IDENTICAL: byte-for-byte
```

### 5.3 n73ctl: 200 KiB binary

```
$ n73ctl put e2e.bin C:/Data
OK: e2e.bin → C:/Data/e2e.bin (195.3 KiB)   time ≈ 0.52 s

$ n73ctl get C:/Data/e2e.bin back/e2e.bin
OK: ... (195.3 KiB)                          time ≈ 0.43 s
```

```
1aa66d556af6198e40c24c5c1b2d676a38561efde859681f83545fcab2a75ef3  e2e.bin
1aa66d556af6198e40c24c5c1b2d676a38561efde859681f83545fcab2a75ef3  back/e2e.bin
IDENTICAL: byte-for-byte
```

The effective speed was roughly 300–400 KiB/s (USB Full Speed 12 Mbit/s
plus OBEX headers).

### 5.4 Release wheel smoke test

On 2026-12-01 the final `v0.1.0` wheel was installed into a clean virtual
environment and tested against the phone, independent of the editable
development install:

```
$ n73ctl put n73ctl-release.bin C:/Data --name n73ctl-v010.bin
OK: n73ctl-release.bin → C:/Data/n73ctl-v010.bin (4.0 KiB)

$ n73ctl get C:/Data/n73ctl-v010.bin ./back/n73ctl-release-back.bin
OK: ... (4.0 KiB)
```

```
63004a7d1b0103c027d1f02d666a772ef3bb3f79a988dd14153dd790050bbb6e  n73ctl-release.bin
63004a7d1b0103c027d1f02d666a772ef3bb3f79a988dd14153dd790050bbb6e  n73ctl-release-back.bin
IDENTICAL: byte-for-byte
```

The uploaded file was removed afterwards; `C:/Data` was back to its
original state.

## 6. N73 quirks and fixes

1. **ConnectionId only in the first packet of an operation.**
   If `ConnectionId` is added to every PUT fragment, the phone stops
   responding and the session times out. Removing it from Body/EndOfBody
   packets fixed the transfer. Regression test:
   `tests/test_obex_stream.py`.
2. **SETPATH with the create flag on an existing directory returns
   Unauthorized (0xC1).** `goto(create=True)` first tries a normal SETPATH
   and creates the directory only after `Not Found`.
3. **MTU.** The phone advertises 65535; `n73ctl` caps it at 16384. Packet
   sizing accounts for the 3-byte request header, the 3-byte
   Body/EndOfBody prefix and a 5-byte reserve for ConnectionId.
4. **Wrong modification time** for uploaded files: the phone shows
   `2047-12-31 21:00`. This is firmware behaviour, not a transfer error.
5. **Parallel sessions are rejected.** Two simultaneous clients on channel
   1 produce `failed: connect`; sequential commands work.
6. An empty directory produces an empty listing (0 rows), which is normal.
7. `PyOBEX headers.Type` expects `bytes`, not `str`; the MIME type is
   encoded to ASCII before sending.

## 7. Package installation

`n73ctl install` was tested with a dummy `n73ctl-install-test.sis`:

```
$ n73ctl install n73ctl-install-test.sis --dir C:/Data/n73ctl-install-test-dir
OK: ... (55 B)
Next on the phone: open the file in File manager...
```

The file appeared in the listing with the correct size. A real `.sis` or
`.jar` was not installed: no prepared package was available, and installing
would modify the phone. Automatic installer launch over USB is impossible
(see §3).

## 8. Automated tests

```
$ python -m unittest discover -s tests -v
Ran 27 tests ... OK
```

Coverage without a phone:

- `test_paths.py` — volumes, slashes, `.`/`..`, NUL, split parent;
- `test_listing.py` — real N73 XML with DOCTYPE, sizes, dates, errors;
- `test_pyobex_compat.py` — CONNECT/ConnectionId/LIST/PUT/GET/DELETE on a
  fake socket;
- `test_obex_stream.py` — packet size, ConnectionId only in the first
  packet, complete Body data, MTU overflow rejection;
- `test_cli.py` — remote filename validation, protected-directory guards,
  refusal to overwrite a directory, log-file error handling.

## 9. Code audit (v0.1.0)

Performed before the v0.1.0 freeze:

- **Dangerous operations.** No `subprocess`, `os.system`, `eval`, `exec` or
  `shell=True` in the package. The only destructive operations are
  `os.replace` for the temporary download file, `Path.unlink` for that
  temporary file, and a checked `OBEX DELETE` after `--yes`. The reference
  build script uses `rm -rf` only on a fixed directory below its own
  `$WORK`.
- **Resource handling.** Every USB socket and OBEX session is closed by a
  context manager or `finally`; `ObexSession.open()` closes the socket if
  CONNECT fails; `ObexUsbSocket` releases claimed interfaces and disposes
  libusb resources on every exit path. Log handlers are closed when logging
  is reconfigured. Downloads are written to a `.part` file and renamed only
  after successful completion; the temporary file is removed on failure.
- **Error handling.** Typed errors carry stable codes and human hints.
  Timeouts, permission errors, busy devices, malformed listings, OBEX
  failure codes and local-file errors are reported without tracebacks;
  unexpected exceptions still produce a short `internal-error` message.
  A bad `--log-file` path returns exit code 78 instead of a traceback.
- **Input validation.** Remote paths are parsed explicitly; `--name` values
  cannot contain `/`, `\` or NUL; `rm` requires `--yes`; `C:/sys`,
  `C:/private`, `C:/resource`, `C:/system`, `C:/bin`, `C:/libs` and
  `C:/import` are blocked for writes and deletion. OBEX packets are capped
  at the negotiated MTU.
- **Dependencies and data.** Runtime dependency: `pyusb` only. PyOBEX is
  vendored to avoid PyBluez, which does not build on current Python. No
  credentials, tokens, personal names, home-directory paths or machine
  identifiers are present in the repository. The reference-build default
  path is `${TMPDIR:-/tmp}/n73-ref`.

Known residual risks: `--trace` and `--log-file` can record file names and
file contents; phone-supplied file names are printed as-is; an XML listing
is capped at 8 MiB but is still parsed in memory. These are acceptable for
a locally connected, trusted phone.

## 10. Cleanup

All objects created during testing were removed from the phone:

- `C:/Data/test.txt` (ObexFTP reference);
- `C:/Data/n73ctl-test/` (directory and file);
- `C:/Data/n73ctl-install-test-dir/` (directory and dummy `.sis`);
- `C:/Data/e2e.bin`.

The final `n73ctl ls C:/Data` shows only the original directories:
`Documents, Games, Images, Installs, NEF, Others, Sounds, Videos`.
System directories, firmware and unrelated files were not modified.

## 11. Not verified

- `E:` — requires an inserted miniSD card.
- Real installation of a signed or self-signed `.sis`, and of a `.jar`.
- Reading `C:/sys` / `C:/private` — no listing was requested, to avoid
  touching protected data.
- Behaviour when the 42 MiB internal memory is nearly full.
