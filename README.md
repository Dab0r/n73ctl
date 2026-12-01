# n73ctl

Minimal command-line file access for a **Nokia N73** (Symbian 9.1,
S60 3rd Edition) over USB in **PC Suite** mode. No Windows, no GUI, no
firmware flashing.

`n73ctl` uses `pyusb` for the USB transport and a vendored copy of
[PyOBEX](https://gitlab.com/dboddie/pyobex) for OBEX messages. The USB
channel discovery, transport, path handling and CLI are implemented here.
Every run is one short OBEX session, which matches the phone's behaviour:
the N73 does not tolerate parallel sessions on the same channel.

## Status

Tested on a real N73 on 2026-11-30:

| Operation | Status |
|---|---|
| USB device discovery, both CDC-OBEX channels | ✅ |
| CONNECT + Folder Browsing (FBS) | ✅ channel 1, "PC Suite Services" |
| List `C:/`, `C:/Data`, recursive `tree` | ✅ |
| `put` / `get` (30 KiB and 200 KiB) | ✅ SHA-256 matches |
| `mkdir` / `rm` | ✅ |
| `install` (copy `.sis` / `.jar`) | ✅ file arrives; installer is opened on the phone |
| Automatic installer launch from the PC | ❌ the N73 exposes no OBEX Push over USB |

The complete test journal, checksums and firmware quirks are in
[docs/validation.md](docs/validation.md).

## Requirements

- Nokia N73, USB cable, **USB mode = PC Suite**.
- Linux with `libusb`; the CLI itself does not need root.
- Python ≥ 3.10 and `pyusb` ≥ 1.2.
- A one-time udev rule for access to device `0421:0486`.

The tool is intentionally tied to the N73 product ID. It does not claim to
support other Nokia models.

## Installation

Replace `<repository-url>` below with this repository's clone URL. `pipx`
keeps `n73ctl` isolated from the distribution's Python packages and puts
the command in your user PATH.

### Arch Linux (recommended: pipx)

```bash
sudo pacman -S --needed python python-pipx libusb usbutils acl

git clone <repository-url> n73ctl
cd n73ctl

pipx install .
pipx ensurepath          # only if ~/.local/bin is not in PATH yet
```

Open a new shell after `pipx ensurepath`, then install the udev rule from
the checkout:

```bash
sudo ./scripts/setup-usb.sh
```

Unplug and replug the phone. The script prints the rule before writing it
and then shows the resulting ACL.

### Debian / Ubuntu

```bash
sudo apt update
sudo apt install -y python3 python3-venv pipx libusb-1.0-0 usbutils acl

git clone <repository-url> n73ctl
cd n73ctl

pipx install .
pipx ensurepath
sudo ./scripts/setup-usb.sh
```

### Fedora

```bash
sudo dnf install -y python3 pipx libusb1 usbutils acl

git clone <repository-url> n73ctl
cd n73ctl

pipx install .
pipx ensurepath
sudo ./scripts/setup-usb.sh
```

### openSUSE

```bash
sudo zypper install -y python3 python3-pipx libusb-1_0-0 usbutils acl

git clone <repository-url> n73ctl
cd n73ctl

pipx install .
pipx ensurepath
sudo ./scripts/setup-usb.sh
```

Package names differ slightly between releases; install the equivalents of
Python 3, pipx, the libusb runtime, `lsusb` and `getfacl` if your
distribution uses different names.

### Without pipx

A per-user virtual environment works too:

```bash
python -m venv ~/.local/share/n73ctl
~/.local/share/n73ctl/bin/pip install .
mkdir -p ~/.local/bin
ln -sf ~/.local/share/n73ctl/bin/n73ctl ~/.local/bin/n73ctl
```

For a system-wide installation:

```bash
sudo python -m venv /opt/n73ctl
sudo /opt/n73ctl/bin/pip install .
sudo ln -sf /opt/n73ctl/bin/n73ctl /usr/local/bin/n73ctl
```

Do not use `sudo pip install`: it bypasses the distribution's package
manager and PEP 668 protections. `pipx` or a dedicated venv is preferred.

### USB access (udev)

`scripts/setup-usb.sh` installs exactly one rule:

```
SUBSYSTEM=="usb", ATTR{idVendor}=="0421", ATTR{idProduct}=="0486", TAG+="uaccess"
```

It targets only `0421:0486`, prints the rule before installing it, reloads
udev, and verifies the ACL with `getfacl`. It never uses `chmod 666`.

The rule relies on `uaccess` from systemd-logind: the ACL is granted to the
user with an active local login session. On a headless or non-systemd
machine, adapt the rule to a dedicated group instead of loosening the
device permissions globally.

### Development install

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e .

python -m unittest discover -s tests -v
```

## Quick start

```bash
n73ctl probe                  # discover channels and try CONNECT
n73ctl info                   # channel, MTU, volumes, capability
n73ctl ls                     # server root (C:, E: if a card is inserted)
n73ctl ls -l C:/Data          # detailed listing
n73ctl tree C:/Data --depth 2
```

## Commands

```bash
# Download
n73ctl get C:/Data/file.txt
n73ctl get C:/Data/file.txt ./copy.txt --force

# Upload
n73ctl put photo.jpg C:/Data
n73ctl put photo.jpg C:/Data --name p.jpg

# Directories and deletion
n73ctl mkdir C:/Data/New
n73ctl rm C:/Data/New/file.txt --yes    # refuses without --yes

# Symbian packages: copy to C:/Data/Installs
n73ctl install app.sis
n73ctl install app.jar --dir C:/Data/Installs
```

Global options (`-u/--channel`, `--timeout`, `--mtu`, `--log-level`,
`--log-file`, `--trace`) may appear before or after the subcommand.

Diagnostics:

```bash
n73ctl probe --timeout 8
n73ctl ls -l C:/Data --log-level debug
n73ctl put file.bin C:/Data --trace --log-file n73.log
```

`--trace` writes a hex dump of every OBEX/USB packet to the log. It can
contain file names and file contents, so handle the log accordingly.

## Installing applications

The N73 does not expose OBEX Object Push over USB. A `Target: 0x1105`
CONNECT is rejected with `Not Found` on both CDC-OBEX channels, and a PUT
without SETPATH is handled by the FTP or SyncML service, not by an
installer. Consequently `n73ctl` cannot launch the Symbian installer from
the PC.

`n73ctl install` copies the package into `C:/Data/Installs` and verifies
that the phone reports the expected size. Finish the installation on the
phone:

1. Open **File manager** and go to `C:/Data/Installs`.
2. Open the `.sis` / `.sisx` / `.jar` file.
3. For an unsigned SIS: **Tools → App. manager → Settings**, set
   **Software installation = All** and **Online certificate check =
   Off**. Self-signed applications receive user capabilities only.

For Java, upload the matching `.jar` and `.jad` pair.

## Limitations (confirmed on the N73)

- **One OBEX session at a time.** Parallel `n73ctl` or `obexftp` processes
  on the same channel produce `failed: connect`.
- **`E:`** appears only when a miniSD card is inserted. No card was
  available during validation, so `E:` is untested. The path logic is the
  same as for `C:`.
- **Object Push / automatic installation:** not available over USB, as
  described above.
- **Downloaded file timestamps** shown by the phone can be wrong
  (`2047-12-31`). This is firmware behaviour, not a transfer error.
- **System directories** (`C:/sys`, `C:/private`, `C:/resource`, ...) are
  blocked for writes and deletion by the CLI.
- **Directory deletion** is not supported; `rm` removes files only.
- **Transfer speed** is USB Full Speed (12 Mbit/s), in practice roughly
  300–400 KiB/s.
- All human-readable CLI messages (help, progress, errors, hints) are in
  English. Error codes (for example `device-not-found`, `obex-refused`,
  `bad-path`) are stable and suitable for scripts. Text supplied by the
  phone itself (such as volume labels) is shown unchanged.

## Safety

- No firmware flashing, no protected system-file writes, no mass-storage
  formatting.
- `rm` requires `--yes`; protected `C:` directories are refused.
- The udev rule grants access only to the active local user via `uaccess`;
  no world-writable device node and no root for the CLI.
- `n73ctl` refuses to write to a remote filename containing path
  separators.

## Troubleshooting

| Symptom | Check |
|---|---|
| `device-not-found` | Cable, USB mode **PC Suite**, `lsusb -d 0421:0486`. |
| `permission-denied` | Run `sudo ./scripts/setup-usb.sh`, replug the cable, confirm `getfacl` shows `user:<you>:rw-`. |
| `device-busy` | Close Nokia PC Suite, `obexftp`, `gammu` and other OBEX clients. Only one session is allowed. |
| `transport-timeout` | Replug the phone, close applications on the phone, retry with `--timeout 30`; inspect `--trace`. |
| `obex-refused` / `Not Found` | Check the volume and path (`n73ctl ls`); `E:` requires a miniSD card. |
| Empty channel 0 | Channel 0 is SyncML, not a file service. Use the default channel 1. |

## Architecture

```
src/n73ctl/
├── cli.py        # argparse, commands, progress, human output
├── usb.py        # find 0421:0486, parse CDC-OBEX/Union, select channel
├── transport.py  # socket-like USB transport (bulk IN/OUT, timeouts)
├── obex.py       # CONNECT/SETPATH/LIST/GET/PUT/DELETE/MKDIR
├── listing.py    # x-obex/folder-listing -> entries
├── paths.py      # C:/Data/... -> RemotePath
├── errors.py     # stable error codes and hints
├── log.py        # logging and hex packet tracing
└── vendor/PyOBEX # OBEX messages, GPL-3.0-or-later
```

Each CLI invocation opens one session, performs one operation and closes
the channel. This keeps the state machine small and avoids the N73's
parallel-session problem.

## Tests

```bash
python -m unittest discover -s tests -v
```

The suite runs without a phone: path parsing, folder-listing XML,
PyOBEX-on-current-Python compatibility, streaming PUT packet sizing, the
N73 rule that `ConnectionId` belongs only in the first packet of an
operation, and CLI guards.

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).

Vendored PyOBEX 0.31 © 2007 David Boddie is also
GPL-3.0-or-later; its license text is in
`src/n73ctl/vendor/PyOBEX/COPYING`.

Copyright (C) 2026 n73ctl contributors.
