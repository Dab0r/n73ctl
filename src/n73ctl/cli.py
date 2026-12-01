"""n73ctl command-line interface.

Commands are deliberately one-shot: each invocation opens one OBEX session.
This is the simplest model for a USB channel that does not tolerate parallel
sessions.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

from . import __version__
from . import log as logmod
from . import usb as usbdev
from .errors import (LocalFileError, N73Error, PathError, ProtocolError,
                     Unsupported)
from .listing import Entry, format_time, human_size
from .obex import FBS_UUID, OPP_UUID, SAFE_MTU, ObexSession, mime_for
from .paths import RemotePath, parse as parse_path, split_parent
from .transport import ObexUsbSocket

DEFAULT_PUT_DIR = "C:/Data"

#: Directories n73ctl refuses to write to or delete from.
PROTECTED_C_DIRS = {"sys", "private", "resource", "system", "bin", "libs", "import"}


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #

def _timeout(args) -> int:
    return max(1, int(args.timeout * 1000))


def _open_session(args) -> ObexSession:
    device = usbdev.find_device()
    channel_list = usbdev.channels(device)
    channel = usbdev.select(channel_list, args.channel)
    return ObexSession.open(channel, timeout_ms=_timeout(args),
                            mtu_cap=args.mtu)


def _validate_remote_name(name: str) -> str:
    """Validate a file name to be used on the phone."""
    if (not name or name in (".", "..")
            or any(char in name for char in "/\\\x00")):
        raise PathError(
            f"invalid remote file name: {name!r}",
            hint="the name must not contain '/', '\\' or NUL",
        )
    return name


def _guard_delete(path: RemotePath) -> None:
    if not path.parts:
        raise Unsupported("refusing to delete a volume root")
    if path.volume == "C" and path.parts[0].casefold() in PROTECTED_C_DIRS:
        raise Unsupported(
            f"refusing: {path} is a protected system directory",
            hint="n73ctl does not modify protected system files",
        )


def _guard_write(path: RemotePath) -> None:
    if path.volume == "C" and path.parts and path.parts[0].casefold() in PROTECTED_C_DIRS:
        raise Unsupported(
            f"refusing to write to {path} (system directory)",
            hint="use C:/Data or E:/ for your own files",
        )


class Progress:
    """Progress on stderr; non-interactive runs only print the final result."""

    def __init__(self, label: str):
        self.label = label
        self.tty = sys.stderr.isatty()
        self.last_pct = -1

    def __call__(self, done: int, total: int | None) -> None:
        if not self.tty:
            return
        if total:
            pct = int(done * 100 / total)
            if pct == self.last_pct:
                return
            self.last_pct = pct
            sys.stderr.write(f"\r{self.label}: {pct:3d}%  {human_size(done)} / "
                             f"{human_size(total)}   ")
        else:
            sys.stderr.write(f"\r{self.label}: {human_size(done)}   ")
        sys.stderr.flush()

    def finish(self) -> None:
        if self.tty:
            sys.stderr.write("\r" + " " * 72 + "\r")
            sys.stderr.flush()


def _entry_json(entry: Entry) -> dict:
    return {
        "name": entry.name,
        "type": "dir" if entry.is_dir else "file",
        "size": entry.size,
        "modified": entry.modified.isoformat() if entry.modified else None,
        "user_perm": entry.user_perm,
        "mem_type": entry.mem_type,
        "label": entry.label,
    }


def _print_entries(entries: list[Entry], long: bool) -> None:
    for entry in entries:
        is_volume = entry.name.endswith(":")
        suffix = "/" if entry.is_dir and not is_volume else ""
        if not long:
            print(entry.name + suffix)
            continue

        kind = "d" if entry.is_dir else "-"
        size = "-" if entry.is_dir else human_size(entry.size)
        extras = [x for x in (entry.user_perm, entry.mem_type, entry.label) if x]
        print(f"{kind} {format_time(entry.modified):16} {size:>9}  "
              f"{' '.join(extras):<18} {entry.name}{suffix}".rstrip())


# --------------------------------------------------------------------------- #
# Commands
# --------------------------------------------------------------------------- #

def cmd_probe(args) -> int:
    """List USB channels and try CONNECT with several Target values."""
    device = usbdev.find_device()
    channel_list = usbdev.channels(device)
    results = []

    print(f"Device: {device.idVendor:04x}:{device.idProduct:04x} "
          f"{usbdev._label(device, device.iProduct) or 'Nokia N73'}")
    print(f"OBEX channels: {len(channel_list)}\n")

    for channel in channel_list:
        print(channel.describe())
        variants = [("fbs", FBS_UUID), ("none", None), ("opp", OPP_UUID)]
        for name, target in variants:
            item = {"channel": channel.index, "label": channel.label,
                    "target": name, "ok": False, "error": None, "entries": None}
            sock = None
            session = None
            try:
                sock = ObexUsbSocket(channel, timeout_ms=_timeout(args)).open()
                session = ObexSession(sock)
                session.connect(target=target)
                item["ok"] = True
                if target == FBS_UUID:
                    item["entries"] = len(session.listdir())
            except N73Error as exc:
                item["error"] = f"{exc.code}: {exc}"
            finally:
                if session is not None:
                    session.close()
                elif sock is not None:
                    sock.close()

            mark = "OK " if item["ok"] else "FAIL"
            extra = f", entries: {item['entries']}" if item["entries"] is not None else ""
            print(f"  CONNECT target={name:<4} [{mark}]{extra}"
                  + (f" - {item['error']}" if item["error"] else ""))
            results.append(item)
            time.sleep(0.4)
        print()

    print("Result:")
    for item in results:
        status = "ok" if item["ok"] else "fail"
        print(f"  channel {item['channel']} ({item['label'] or '?'}) "
              f"target={item['target']}: {status}")

    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))

    return 0 if any(item["ok"] for item in results) else 1


def cmd_info(args) -> int:
    with _open_session(args) as session:
        info = {
            "channel": session.sock.channel.label,
            "mtu": session.mtu,
            "entries": [_entry_json(e) for e in session.listdir(None)],
            "capability": None,
        }

        try:
            capability = session.capability()
        except N73Error as exc:
            logmod.LOG.debug("capability unavailable: %s", exc)
            capability = None
        if capability:
            info["capability"] = capability[:200].decode("utf-8", "replace")

        print(f"Channel: {info['channel'] or '?'}")
        print(f"OBEX MTU: {info['mtu']} B")
        if info["capability"]:
            print(f"Capability: {info['capability']!r}")
        else:
            print("Capability: not supported")
        print("Volumes:")
        for entry in info["entries"]:
            label = f" - {entry['label']}" if entry["label"] else ""
            print(f"  {entry['name']}{label}")

        if args.json:
            print(json.dumps(info, ensure_ascii=False, indent=2))
        return 0


def cmd_ls(args) -> int:
    path = parse_path(args.path) if args.path else None
    with _open_session(args) as session:
        entries = session.listdir(path)
    if args.json:
        print(json.dumps([_entry_json(e) for e in entries], ensure_ascii=False, indent=2))
    else:
        _print_entries(entries, args.long)
    return 0


def cmd_tree(args) -> int:
    root = parse_path(args.path) if args.path else None

    def walk(session, path, depth) -> int:
        entries = session.listdir(path)
        for entry in entries:
            if entry.name.endswith(":"):
                print("  " * depth + entry.name)
                continue
            suffix = "/" if entry.is_dir else ""
            size = "" if entry.is_dir else f"  ({human_size(entry.size)})"
            print("  " * depth + entry.name + suffix + size)
            if entry.is_dir and depth + 1 < args.depth:
                child = (path.child(entry.name) if path is not None
                         else RemotePath(None, (entry.name,)))
                try:
                    walk(session, child, depth + 1)
                except N73Error as exc:
                    print("  " * (depth + 1) + f"[error: {exc.code}]")
        return len(entries)

    with _open_session(args) as session:
        walk(session, root, 0)
    return 0


def cmd_get(args) -> int:
    remote = parse_path(args.remote)
    if not remote.parts:
        raise PathError("a file path is required, e.g. C:/Data/file.txt")

    local = Path(args.local).expanduser() if args.local else Path(remote.name)
    if local.is_dir():
        raise LocalFileError(f"{local} is a directory", hint="specify a file name")
    if local.exists() and not args.force:
        raise LocalFileError(f"{local} already exists",
                             hint="add --force to overwrite")

    local.parent.mkdir(parents=True, exist_ok=True)
    temp = local.with_name(local.name + ".part")
    progress = Progress(f"GET {remote.name}")

    with _open_session(args) as session:
        try:
            with temp.open("wb") as fileobj:
                written = session.get(remote, fileobj, progress=progress)
        except Exception:
            try:
                temp.unlink(missing_ok=True)
            except OSError:
                pass
            raise
        finally:
            progress.finish()

    try:
        os.replace(temp, local)
    except OSError:
        try:
            temp.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    print(f"OK: {remote} -> {local} ({human_size(written)})")
    return 0


def cmd_put(args) -> int:
    local = Path(args.local).expanduser()
    if not local.is_file():
        raise LocalFileError(f"{local} is not a file")

    target_dir = parse_path(args.remote_dir) if args.remote_dir else parse_path(DEFAULT_PUT_DIR)
    if target_dir.volume is None:
        raise PathError("a destination directory with a volume is required, e.g. C:/Data")
    name = _validate_remote_name(args.name or local.name)
    remote = target_dir.child(name)
    _guard_write(remote)

    size = local.stat().st_size
    progress = Progress(f"PUT {name}")

    with _open_session(args) as session:
        try:
            with local.open("rb") as fileobj:
                sent = session.put(remote, fileobj, size, progress=progress)
        finally:
            progress.finish()

        # The phone must report the same file size after the transfer.
        entry = next((e for e in session.listdir(target_dir) if e.name == name), None)

    if entry is None:
        raise ProtocolError(f"PUT {remote}: file did not appear in the listing")
    if entry.size is not None and entry.size != sent:
        raise ProtocolError(
            f"PUT {remote}: sent {sent} B, phone reports {entry.size} B")

    print(f"OK: {local} -> {remote} ({human_size(sent)})")
    return 0


def cmd_mkdir(args) -> int:
    path = parse_path(args.path)
    if not path.parts:
        raise PathError("a new directory path is required, e.g. C:/Data/New")
    _guard_write(path)
    with _open_session(args) as session:
        session.mkdir(path)
    print(f"OK: created {path}")
    return 0


def cmd_rm(args) -> int:
    path = parse_path(args.path)
    _guard_delete(path)

    if not args.yes:
        raise Unsupported(
            f"deleting {path} requires confirmation",
            hint="check the path and add --yes",
        )

    with _open_session(args) as session:
        parent, name = split_parent(path)
        entry = next((e for e in session.listdir(parent) if e.name == name), None)
        if entry is None:
            raise PathError(f"{path} not found")
        if entry.is_dir:
            raise Unsupported("directory deletion is not supported (files only)")
        session.delete(path)

    print(f"OK: deleted {path}")
    return 0


INSTALL_EXTENSIONS = {".sis", ".sisx", ".jar", ".jad"}
DEFAULT_INSTALL_DIR = "C:/Data/Installs"


def cmd_install(args) -> int:
    """Copy a package to the phone and explain how to finish installation.

    The N73 exposes no OBEX Object Push over USB (verified: target=opp ->
    Not Found on both CDC-OBEX channels), so the installer cannot be opened
    from the PC. The reliable path is to put the file in a directory that is
    visible in the phone's file manager.
    """
    local = Path(args.file).expanduser()
    if not local.is_file():
        raise LocalFileError(f"{local} is not a file")

    suffix = local.suffix.lower()
    if suffix not in INSTALL_EXTENSIONS:
        raise Unsupported(
            f"{local.name} does not look like a Symbian package",
            hint="supported extensions: .sis, .sisx, .jar, .jad",
        )

    dest_dir = parse_path(args.dir)
    if dest_dir.volume is None:
        raise PathError("a destination directory with a volume is required, e.g. C:/Data/Installs")

    name = _validate_remote_name(args.name or local.name)
    remote = dest_dir.child(name)
    _guard_write(remote)

    size = local.stat().st_size
    mime = mime_for(local)
    progress = Progress(f"INSTALL {name}")

    with _open_session(args) as session:
        try:
            session.goto(dest_dir, create=True)
            with local.open("rb") as fileobj:
                sent = session.put(remote, fileobj, size, mime=mime, progress=progress)
        finally:
            progress.finish()

        entry = next((e for e in session.listdir(dest_dir) if e.name == name), None)

    if entry is None:
        raise ProtocolError(f"INSTALL {remote}: file did not appear in the listing")
    if entry.size is not None and entry.size != sent:
        raise ProtocolError(
            f"INSTALL {remote}: sent {sent} B, phone reports {entry.size} B")

    print(f"OK: {local} -> {remote} ({human_size(sent)})")
    print()
    print("Next on the phone (the USB channel cannot launch the installer):")
    print(f"  1. Open File manager and go to {dest_dir}")
    print(f"  2. Open {name} to start the Symbian installer.")
    if suffix in (".sis", ".sisx"):
        print("  3. For an unsigned package: Tools -> App. manager ->")
        print("     Settings: Software installation = All, Online certificate check = Off.")
    return 0


# --------------------------------------------------------------------------- #
# Argument parser
# --------------------------------------------------------------------------- #

def _add_common_options(parser: argparse.ArgumentParser,
                        suppress_defaults: bool = False) -> None:
    default = argparse.SUPPRESS if suppress_defaults else None

    parser.add_argument("-u", "--channel", type=int, metavar="N", default=default,
                        help="OBEX channel index (default: PC Suite Services)")
    parser.add_argument("--timeout", type=float, metavar="SEC",
                        default=argparse.SUPPRESS if suppress_defaults else 20.0,
                        help="timeout for one USB operation (default: 20 s)")
    parser.add_argument("--mtu", type=int, metavar="BYTES",
                        default=argparse.SUPPRESS if suppress_defaults else SAFE_MTU,
                        help=f"maximum OBEX packet size (default: {SAFE_MTU})")
    parser.add_argument("--log-level", default=argparse.SUPPRESS if suppress_defaults else "warning",
                        choices=["debug", "info", "warning", "error"])
    parser.add_argument("--log-file", metavar="PATH",
                        default=argparse.SUPPRESS if suppress_defaults else None,
                        help="write logs to a file")
    parser.add_argument("--trace", action="store_true",
                        default=argparse.SUPPRESS if suppress_defaults else False,
                        help="hex dump of every OBEX/USB packet")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="n73ctl",
        description="File access for a Nokia N73 over USB OBEX.",
    )
    parser.add_argument("--version", action="version",
                        version=f"n73ctl {__version__}")
    _add_common_options(parser)

    common = argparse.ArgumentParser(add_help=False)
    _add_common_options(common, suppress_defaults=True)

    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("probe", parents=[common],
                       help="check USB channels and CONNECT")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_probe)

    p = sub.add_parser("info", parents=[common],
                       help="show channel, MTU and volumes")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_info)

    p = sub.add_parser("ls", parents=[common], help="list a directory")
    p.add_argument("path", nargs="?",
                   help="e.g. C:/Data (default: server root)")
    p.add_argument("-l", "--long", action="store_true", help="long format")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_ls)

    p = sub.add_parser("tree", parents=[common], help="recursive listing")
    p.add_argument("path", nargs="?", help="directory, e.g. C:/Data")
    p.add_argument("--depth", type=int, default=3, help="depth (default: 3)")
    p.set_defaults(func=cmd_tree)

    p = sub.add_parser("get", parents=[common],
                       help="download a file from the phone")
    p.add_argument("remote", help="e.g. C:/Data/file.txt")
    p.add_argument("local", nargs="?",
                   help="local path (default: the same name)")
    p.add_argument("--force", action="store_true",
                   help="overwrite an existing local file")
    p.set_defaults(func=cmd_get)

    p = sub.add_parser("put", parents=[common],
                       help="upload a file to the phone")
    p.add_argument("local", help="local file")
    p.add_argument("remote_dir", nargs="?",
                   help=f"directory on the phone (default: {DEFAULT_PUT_DIR})")
    p.add_argument("--name", help="different file name on the phone")
    p.set_defaults(func=cmd_put)

    p = sub.add_parser("mkdir", parents=[common], help="create a directory")
    p.add_argument("path", help="e.g. C:/Data/New")
    p.set_defaults(func=cmd_mkdir)

    p = sub.add_parser("rm", parents=[common],
                       help="delete a file (requires --yes)")
    p.add_argument("path")
    p.add_argument("--yes", action="store_true", help="confirm deletion")
    p.set_defaults(func=cmd_rm)

    p = sub.add_parser("install", parents=[common],
                       help="copy .sis/.jar to C:/Data/Installs")
    p.add_argument("file")
    p.add_argument("--dir", default=DEFAULT_INSTALL_DIR,
                   help=f"directory on the phone (default: {DEFAULT_INSTALL_DIR})")
    p.add_argument("--name", help="different file name on the phone")
    p.set_defaults(func=cmd_install)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        logmod.setup(level=args.log_level, log_file=args.log_file, trace=args.trace)
    except OSError as exc:
        print(f"log-file: cannot open {args.log_file}: {exc}",
              file=sys.stderr)
        return 78

    logmod.LOG.debug("n73ctl %s, argv=%s", __version__, argv or sys.argv[1:])

    try:
        return args.func(args)
    except N73Error as exc:
        print(f"{exc.code}: {exc}", file=sys.stderr)
        if exc.hint:
            print(f"hint: {exc.hint}", file=sys.stderr)
        return exc.exit_code
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return 130
    except BrokenPipeError:  # pragma: no cover - stdout closed by the consumer
        try:
            sys.stdout.close()
        except OSError:
            pass
        return 141
    except Exception as exc:  # pragma: no cover - last-resort traceback guard
        logmod.LOG.debug("unexpected error", exc_info=True)
        print(f"internal-error: {exc}", file=sys.stderr)
        print("hint: rerun with --log-level debug for details",
              file=sys.stderr)
        return 70


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
