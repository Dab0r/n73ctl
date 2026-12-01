
# n73ctl — Nokia N73 USB File Manager for Linux

Minimal command-line file management for the **Nokia N73** (Symbian 9.1,
S60 3rd Edition) over USB OBEX in **PC Suite** mode.

No Windows, no Nokia PC Suite, no GUI, no firmware flashing.

> [!NOTE]
> This project was developed with substantial AI assistance, primarily using
> OpenCode and ChatGPT. A significant portion of the code was AI-generated,
> while the project direction, requirements, and real-world testing on a
> physical Nokia N73 were handled by me.


## Demo

![n73ctl running on EndeavourOS with a Nokia N73](docs/images/demo.webp)

*n73ctl running on EndeavourOS with a physical Nokia N73.
The demonstration shows directory browsing, file editing on Linux,
and successful file transfer to the phone over USB OBEX.*



`n73ctl` uses `pyusb` for USB transport and a vendored copy of
[PyOBEX](https://gitlab.com/dboddie/pyobex) for OBEX messages. USB channel
discovery, transport, path handling, and the command-line interface are
implemented in this project.

Each invocation opens a single short OBEX session, matching the phone's
behaviour: the N73 does not tolerate parallel sessions on the same channel.

## Features

- Browse files and directories on the phone.
- Display recursive directory trees.
- Upload and download files over USB.
- Create directories and delete files.
- Transfer Symbian SIS and Java JAR installation packages.
- Discover USB OBEX channels and inspect device capabilities.
- Debug USB communication with detailed packet tracing.
- Run without root privileges after initial USB permission setup.


## Requirements

- Nokia N73 (Symbian 9.1, S60 3rd Edition).
- Nokia DKU-2 or CA-53 USB data cable, or a compatible equivalent.
- USB connection mode set to **PC Suite**.
- Linux with `libusb`.
- Python 3.10 or newer.
- `pyusb` 1.2 or newer.
- A one-time udev rule for USB device `0421:0486`.

The tool is intentionally restricted to the Nokia N73 USB product ID.
Compatibility with other Nokia or Symbian devices is not currently claimed.

### USB data cable

The Nokia N73 uses Nokia's proprietary Pop-Port connector.

To communicate with the phone, use one of the following USB data cables:

- **Nokia DKU-2**
- **Nokia CA-53**

Compatible third-party data cables may also work, provided they support
USB data transfer.

A charging-only cable will not work. The phone must be connected in
**PC Suite** mode, not Data Transfer mode.

You can verify that Linux detects the phone by running:

```bash
lsusb -d 0421:0486
```

If no device appears, check the cable, USB connection mode, and physical
condition of the phone's Pop-Port connector.

## Installation

`pipx` keeps `n73ctl` isolated from the distribution's Python packages and
makes the command available in your user PATH.


### Arch Linux / EndeavourOS

Install the required system packages:

```bash
sudo pacman -Syu
sudo pacman -S --needed git python python-pipx libusb usbutils acl
```

Note that the pipx package is named `python-pipx` on Arch Linux.

Clone and install:

```bash
git clone https://github.com/Dab0r/n73ctl.git
cd n73ctl

pipx install .
pipx ensurepath
```

Restart your terminal or reload your Bash configuration:

```bash
source ~/.bashrc
```

Install the USB permission rule:

```bash
sudo ./scripts/setup-usb.sh
```

Connect the Nokia N73, select **PC Suite** mode, and verify the installation:

```bash
n73ctl --help
n73ctl probe
n73ctl info
n73ctl ls
```

Tested on EndeavourOS with Python 3.14.7 and n73ctl 0.1.0
on 2026-12-01, using a fresh clone from GitHub.

### Debian / Ubuntu

```bash
sudo apt update
sudo apt install -y git python3 python3-venv pipx libusb-1.0-0 usbutils acl

git clone https://github.com/Dab0r/n73ctl.git
cd n73ctl

pipx install .
pipx ensurepath

sudo ./scripts/setup-usb.sh
```

### Fedora

```bash
sudo dnf install -y git python3 pipx libusb1 usbutils acl

git clone https://github.com/Dab0r/n73ctl.git
cd n73ctl

pipx install .
pipx ensurepath

sudo ./scripts/setup-usb.sh
```

### openSUSE

```bash
sudo zypper install -y git python3 python3-pipx libusb-1_0-0 usbutils acl

git clone https://github.com/Dab0r/n73ctl.git
cd n73ctl

pipx install .
pipx ensurepath

sudo ./scripts/setup-usb.sh
```

Package names may differ between distribution releases. Install the
equivalents of Python 3.10 or newer, pipx, libusb, `lsusb`, and `getfacl`
if necessary.

After installing the udev rule, unplug and reconnect the phone.
Open a new shell if your PATH was modified.

### Without pipx

Clone the repository first:

```bash
git clone https://github.com/Dab0r/n73ctl.git
cd n73ctl
```

A per-user virtual environment can be used instead of pipx:

```bash
python3 -m venv ~/.local/share/n73ctl
~/.local/share/n73ctl/bin/pip install .

mkdir -p ~/.local/bin
ln -sf ~/.local/share/n73ctl/bin/n73ctl ~/.local/bin/n73ctl
```

Ensure that `~/.local/bin` is in your PATH.

For a system-wide installation:

```bash
sudo python3 -m venv /opt/n73ctl
sudo /opt/n73ctl/bin/pip install .
sudo ln -sf /opt/n73ctl/bin/n73ctl /usr/local/bin/n73ctl
```

Install the USB permission rule:

```bash
sudo ./scripts/setup-usb.sh
```

Unplug and reconnect the phone.

Do not use `sudo pip install`: it bypasses the distribution's package
manager and PEP 668 protections. Use pipx or a dedicated virtual
environment instead.

### USB access (udev)

`scripts/setup-usb.sh` installs the following rule:

```udev
SUBSYSTEM=="usb", ATTR{idVendor}=="0421", ATTR{idProduct}=="0486", TAG+="uaccess"
```

The script targets only `0421:0486`, prints the rule before installing it,
reloads udev, and verifies the ACL with `getfacl`.

It never uses `chmod 666`.

The rule relies on `uaccess` from systemd-logind: the ACL is granted to the
user with an active local login session. On a headless or non-systemd
machine, adapt the rule to a dedicated group instead of loosening device
permissions globally.

### Development installation

```bash
git clone https://github.com/Dab0r/n73ctl.git
cd n73ctl

python3 -m venv .venv
source .venv/bin/activate

pip install -e .

python -m unittest discover -s tests -v
```

## Quick start

Connect the Nokia N73 over USB and select **PC Suite** mode.

```bash
n73ctl probe
n73ctl info
n73ctl ls
n73ctl ls -l C:/Data
n73ctl tree C:/Data --depth 2
```

## Commands

| Command | Description |
|---|---|
| `probe` | Discover USB OBEX channels and attempt a connection |
| `info` | Display channel, MTU, volumes, and capabilities |
| `ls` | List files and directories |
| `tree` | Display a recursive directory tree |
| `get` | Download a file from the phone |
| `put` | Upload a file to the phone |
| `mkdir` | Create a directory |
| `rm` | Delete a file |
| `install` | Transfer an application installation package |

### Download files

```bash
n73ctl get C:/Data/file.txt
n73ctl get C:/Data/file.txt ./copy.txt --force
```

### Upload files

```bash
n73ctl put photo.jpg C:/Data
n73ctl put photo.jpg C:/Data --name p.jpg
```

### Directories and deletion

```bash
n73ctl mkdir C:/Data/New
n73ctl rm C:/Data/New/file.txt --yes
```

File deletion requires explicit confirmation with `--yes`.

### Application packages

```bash
n73ctl install app.sis
n73ctl install app.jar --dir C:/Data/Installs
```

The `install` command transfers the installation package. Installation
itself must be completed manually on the phone.

### Diagnostics

```bash
n73ctl probe --timeout 8
n73ctl ls -l C:/Data --log-level debug
n73ctl put file.bin C:/Data --trace --log-file n73.log
```

Global options (`-u/--channel`, `--timeout`, `--mtu`, `--log-level`,
`--log-file`, `--trace`) may appear before or after the subcommand.

Use the built-in help for additional information:

```bash
n73ctl --help
n73ctl put --help
```

> [!WARNING]
> `--trace` writes a hex dump of every OBEX/USB packet to the log.
> These logs may contain file names, file contents, and other private data.
> Review them before sharing.

## Installing applications

The tested Nokia N73 does not expose OBEX Object Push over USB.

A `Target: 0x1105` CONNECT is rejected with `Not Found` on both CDC-OBEX
channels, and a PUT without SETPATH is handled by the FTP or SyncML
service, not by an installer.

Consequently, `n73ctl` cannot launch the Symbian installer from the PC.

`n73ctl install` copies the package into `C:/Data/Installs` by default and
verifies that the phone reports the expected file size.

To complete the installation:

1. Open **File manager** on the phone.
2. Navigate to the directory containing the uploaded package.
3. Open the `.sis`, `.sisx`, or `.jar` file.
4. Follow the installation instructions.

For self-signed Symbian applications, the following settings may be
required under **Tools → App. manager → Settings**:

- **Software installation:** All
- **Online certificate check:** Off

These settings do not completely disable Symbian's signature verification.
Unsigned applications may still be rejected, and self-signed applications
remain subject to platform capability restrictions.

For Java applications, upload the matching `.jar` and `.jad` files when
required.

## Limitations

The following limitations apply to the tested Nokia N73 and the current
implementation:

- **One OBEX session at a time.** Parallel `n73ctl` or `obexftp` processes
  on the same channel may produce `failed: connect`.

- **External storage (`E:/`).** No miniSD card was available during
  validation, so access to external storage remains untested.

- **Object Push and automatic installation.** Not available over USB on
  the tested device.

- **Incorrect file timestamps.** The phone may report unexpected
  timestamps, such as `2047-12-31`. This is a firmware behaviour observed
  during testing, rather than a transfer error.

- **Protected system directories.** Paths such as `C:/sys`, `C:/private`,
  and `C:/resource` are blocked for writes and deletion by the CLI.

- **Directory deletion.** Not currently supported. The `rm` command
  removes files only.

- **Transfer speed.** USB Full Speed (12 Mbit/s), with observed transfer
  speeds of approximately 300–400 KiB/s.

- **Device compatibility.** Other Nokia and Symbian models have not been
  tested.

All human-readable CLI messages are in English. Error codes such as
`device-not-found`, `obex-refused`, and `bad-path` are stable and suitable
for scripts. Text supplied by the phone itself is displayed unchanged.

## Safety

- No firmware flashing.
- No protected system-file writes.
- No mass-storage formatting.
- File deletion requires `--yes`.
- Protected `C:/` directories are refused.
- USB access is granted only to the active local user through `uaccess`.
- No world-writable USB device nodes.
- No root privileges required for normal CLI operations.
- Remote file names containing path separators are refused.

## Troubleshooting

| Symptom | Check |
|---|---|
| `device-not-found` | Check the cable, select **PC Suite** mode, and run `lsusb -d 0421:0486`. |
| `permission-denied` | Run `sudo ./scripts/setup-usb.sh`, reconnect the phone, and verify the device ACL with `getfacl`. |
| `device-busy` | Close Nokia PC Suite, `obexftp`, `gammu`, and other OBEX clients. Only one session is allowed. |
| `transport-timeout` | Reconnect the phone, close applications on the phone, and retry with `--timeout 30`. |
| `obex-refused` / `Not Found` | Check the volume and remote path using `n73ctl ls`. |
| Empty channel 0 | Channel 0 is SyncML, not a file service. Use the default channel 1. |

## Architecture

```text
src/n73ctl/
├── cli.py        # argparse, commands, progress, human output
├── usb.py        # USB discovery, CDC-OBEX parsing, channel selection
├── transport.py  # socket-like USB transport, bulk IN/OUT, timeouts
├── obex.py       # CONNECT/SETPATH/LIST/GET/PUT/DELETE/MKDIR
├── listing.py    # OBEX folder-listing XML parsing
├── paths.py      # Symbian paths and RemotePath
├── errors.py     # stable error codes and hints
├── log.py        # logging and hex packet tracing
└── vendor/
    └── PyOBEX/   # vendored OBEX message implementation
```

Each CLI invocation opens one session, performs one operation, and closes
the channel. This keeps the state machine small and avoids the N73's
parallel-session problem.

## Tests

```bash
python -m unittest discover -s tests -v
```

The automated test suite runs without a connected phone and covers:

- Remote path parsing.
- Folder-listing XML parsing.
- PyOBEX compatibility with current Python versions.
- Streaming PUT packet sizing.
- OBEX ConnectionId placement.
- CLI safety guards.

Real-device validation is documented separately in
[docs/validation.md](docs/validation.md).

## Contributing

Bug reports, documentation improvements, and compatibility reports are
welcome.

When reporting a device-related issue, please include:

- Nokia model and firmware version.
- Linux distribution and Python version.
- The command that produced the error.
- Relevant diagnostic output.

Remove private information from logs before publishing them.

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).

Vendored PyOBEX 0.31 © 2007 David Boddie is also licensed under
GPL-3.0-or-later. Its license text is available in
`src/n73ctl/vendor/PyOBEX/COPYING`.

Copyright (C) 2026 n73ctl contributors.
