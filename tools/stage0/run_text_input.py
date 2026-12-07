"""Run a bounded AETH v11 product using one caller-granted text input.

Guest paths are compared with one explicit object name and never touch the
filesystem. This read-only profile cannot decode an artifact with a write port.
"""
from aeth11 import ProfileError
from forge_primitive import execute
from verify_primitive import verified_program

MAX_TEXT_INPUT_BYTES = 4096


def run(artifact: bytes, *, object_name: str, data: bytes | None = None,
        record_values: bool = False) -> tuple[int, bytes]:
    if (type(object_name) is not str or not 1 <= len(object_name) <= 128
            or any(not (ch.isascii() and (ch.isalnum() or ch in "._-")) for ch in object_name)
            or object_name in (".", "..")):
        raise ProfileError("invalid text input object name")
    if data is not None and (type(data) is not bytes or len(data) > MAX_TEXT_INPUT_BYTES):
        raise ProfileError("text input must be bounded caller-provided bytes")
    try:
        source = data.decode("utf-8") if data is not None else None
    except UnicodeDecodeError:
        raise ProfileError("invalid UTF-8 text input") from None
    weaves, names, _ = verified_program(artifact, text_input_port=True, record_values=record_values)
    if "main" not in names or weaves[names["main"]].parameters or weaves[names["main"]].result != 2:
        raise ProfileError("expected zero-argument Whole main")
    read_once = False

    def port(name, values):
        nonlocal read_once
        if name != "read_text" or values != [object_name] or source is None or read_once:
            raise ProfileError("text input memory read refused")
        read_once = True
        return source

    result = execute(weaves, names["main"], (), atlas_ports=port)
    if not read_once:
        raise ProfileError("text input was not consumed")
    return result
