"""Private, bounded temporary storage for archive and upload jobs."""
from __future__ import annotations

import errno
import os
from pathlib import Path
import shutil
import sys


SPACE_ERRORS = {errno.ENOSPC, getattr(errno, 'EDQUOT', errno.ENOSPC)}
RESERVE = 64 * 1024 * 1024


class SpaceError(ValueError):
    """Report a safe, actionable error without disclosing local paths."""


def require_space(directory, size, operation):
    # The output folder may not have been created yet.
    volume = Path(directory).absolute()
    while not volume.exists() and volume.parent != volume:
        volume = volume.parent
    free = shutil.disk_usage(volume).free
    required = size + RESERVE
    if free < required:
        raise SpaceError(
            f'Insufficient disk space for {operation}. Need {required / 1e9:.2f} GB '
            f'including a safety margin, {free / 1e9:.2f} GB available. '
            'Free space and retry. The originals are unchanged.'
        )


def clone_snapshot(source_fd, target):
    """Clone an already-open regular file on macOS, never follow a replaced path."""
    if sys.platform != 'darwin':
        return False

    import ctypes
    clone = getattr(ctypes.CDLL(None, use_errno=True), 'fclonefileat', None)
    if clone is None:
        return False
    clone.argtypes = (ctypes.c_int, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint)
    clone.restype = ctypes.c_int
    directory_fd = os.open(target.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        if clone(source_fd, directory_fd, os.fsencode(target.name), 0) == 0:
            os.chmod(target, 0o600)
            return True
        code = ctypes.get_errno()
        if code in (errno.EXDEV, errno.ENOTSUP, errno.EINVAL, errno.ENOSYS,
                    errno.EPERM, errno.EACCES):
            return False
        raise OSError(code, os.strerror(code))
    finally:
        os.close(directory_fd)
