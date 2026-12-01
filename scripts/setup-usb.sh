#!/usr/bin/env bash
# n73ctl: one-time USB access setup for the Nokia N73 (0421:0486).
# Installs only one udev rule with a uaccess ACL; nothing else is changed.
# The 70-* prefix runs before 73-seat-late.rules, which applies the ACL.
set -euo pipefail

if [ "${EUID}" -ne 0 ]; then
    echo "Run it as: sudo $0" >&2
    exit 1
fi

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
rule="$here/70-nokia-n73.rules"
dest="/etc/udev/rules.d/70-nokia-n73.rules"

echo "Rule to install ($rule):"
sed 's/^/    /' "$rule"
echo

install -m 644 "$rule" "$dest"
udevadm control --reload-rules
udevadm trigger --subsystem-match=usb \
    --attr-match=idVendor=0421 --attr-match=idProduct=0486
udevadm settle

echo "ACL on device 0421:0486:"
line="$(lsusb -d 0421:0486 | head -n1 || true)"
if [ -n "$line" ]; then
    bus="$(awk '{print $2}' <<<"$line")"
    dev="$(awk '{print $4}' <<<"$line" | tr -d ':')"
    getfacl -p "/dev/bus/usb/$bus/$dev"
else
    echo "    (device not found — replug the cable and check PC Suite mode)"
fi

echo
echo "OK. If the ACL did not appear, unplug and replug the Nokia N73."
