"""One-shot UTF-8 object capabilities shared by stage-zero applications.

This is an in-memory adapter, not a filesystem, provider discovery mechanism or
bytecode verifier. Callers choose which objects may be accessed; an output is
private to the adapter until the caller accepts the application's result.
"""
from aeth11 import ProfileError

MAX_INPUT_BYTES = 4096
MAX_OUTPUT_BYTES = 512


def _valid_object(name):
    return (type(name) is str and 1 <= len(name) <= 128 and name not in (".", "..")
            and all(ch.isascii() and (ch.isalnum() or ch in "._-") for ch in name))


class TextMemory:
    """A single exact read grant and an optional write grant after successful read."""

    def __init__(self, read_name, data, *, write_name=None, input_label="text input"):
        if not _valid_object(read_name):
            raise ProfileError("invalid text input object name")
        if write_name is not None and (not _valid_object(write_name) or write_name == read_name):
            raise ProfileError("invalid text output object name")
        if data is not None and (type(data) is not bytes or len(data) > MAX_INPUT_BYTES):
            raise ProfileError(f"{input_label} must be bounded caller-provided bytes")
        try:
            self._source = data.decode("utf-8") if data is not None else None
        except UnicodeDecodeError:
            raise ProfileError(f"invalid UTF-8 {input_label}") from None
        self._read_name = read_name
        self._write_name = write_name
        self._read = False
        self._output = None

    @property
    def consumed(self):
        return self._read

    @property
    def output(self):
        return self._output

    def call(self, name, values):
        if name == "read_text":
            if (len(values) != 1 or values[0] != self._read_name
                    or self._source is None or self._read):
                raise ProfileError("text memory read refused")
            self._read = True
            return self._source
        if (name != "write_text" or len(values) != 2 or self._write_name is None
                or values[0] != self._write_name or not self._read or self._output is not None
                or type(values[1]) is not str):
            raise ProfileError("text memory write refused")
        try:
            encoded = values[1].encode("utf-8")
        except UnicodeEncodeError:
            raise ProfileError("invalid UTF-8 text output") from None
        if len(encoded) > MAX_OUTPUT_BYTES:
            raise ProfileError("text output exceeds the memory port limit")
        self._output = encoded
        return len(encoded)
