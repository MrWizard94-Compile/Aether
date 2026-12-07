"""Bounded, versioned event-tape files for independent showcase hosts.

The caller supplies the host path and format tag; the guest validates event
semantics before any loaded tape becomes live. The digest detects corruption,
not authenticity. There is no guest filesystem capability here.
"""
from hashlib import sha256
from hmac import compare_digest
import os
from pathlib import Path
import stat
from tempfile import NamedTemporaryFile


class TapeFileError(ValueError):
    """The file is not a valid tape under the caller's format and bounds."""


def read_tape(path: Path, *, tag: bytes, limit: int) -> bytes:
    maximum = len(tag) + 32 + limit
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as handle:
        if not stat.S_ISREG(os.fstat(handle.fileno()).st_mode):
            raise TapeFileError("expected a regular save file")
        frame = handle.read(maximum + 1)
    if len(frame) > maximum:
        raise TapeFileError("save file exceeds the tape limit")
    if len(frame) < len(tag) + 32 or not frame.startswith(tag):
        raise TapeFileError("unrecognized save format or version")
    payload, digest = frame[:-32], frame[-32:]
    if not compare_digest(sha256(payload).digest(), digest):
        raise TapeFileError("save checksum mismatch")
    return payload[len(tag):]


def write_tape(path: Path, tape: bytes, *, tag: bytes, limit: int) -> None:
    if len(tape) > limit:
        raise TapeFileError("tape exceeds the save limit")
    payload = tag + tape
    temporary = None
    try:
        with NamedTemporaryFile(mode="wb", dir=path.parent, prefix=".aether-tape-",
                                delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(payload + sha256(payload).digest())
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
