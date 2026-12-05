"""Linux local-storage prerequisite; no host configuration is changed or disclosed."""

from pathlib import Path

from steamcompass.maintenance import MaintenanceError

LOCAL = {"ext2", "ext3", "ext4", "xfs", "btrfs", "zfs", "tmpfs", "overlay", "ramfs"}


def local_filesystem(path: Path) -> None:
    """Mount type is a prerequisite, never proof against operator-managed file syncing."""
    best = -1
    selected = ""
    try:
        for line in Path("/proc/self/mountinfo").read_text().splitlines():
            left, right = line.split(" - ", 1)
            mount = left.split()[4]
            for source, target in (("\\040", " "), ("\\011", "\t"), ("\\134", "\\")):
                mount = mount.replace(source, target)
            root = Path(mount)
            if path.is_relative_to(root) and len(root.parts) > best:
                best, selected = len(root.parts), right.split()[0]
    except (OSError, ValueError, IndexError):
        raise MaintenanceError() from None
    if selected not in LOCAL:
        raise MaintenanceError()
