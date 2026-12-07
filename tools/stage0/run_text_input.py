"""Run a bounded AETH v11 product using one caller-granted text input.

Guest paths are compared with one explicit object name and never touch the
filesystem. This read-only profile cannot decode an artifact with a write port.
"""
from aeth11 import ProfileError
from forge_primitive import execute
from text_memory import TextMemory
from verify_primitive import verified_program


def run(artifact: bytes, *, object_name: str, data: bytes | None = None,
        record_values: bool = False, arena_buffers: bool = False) -> tuple[int, bytes]:
    memory = TextMemory(object_name, data)
    weaves, names, _ = verified_program(artifact, text_input_port=True,
                                       record_values=record_values, arena_buffers=arena_buffers)
    if "main" not in names or weaves[names["main"]].parameters or weaves[names["main"]].result != 2:
        raise ProfileError("expected zero-argument Whole main")
    result = execute(weaves, names["main"], (), atlas_ports=memory.call)
    if not memory.consumed:
        raise ProfileError("text input was not consumed")
    return result
