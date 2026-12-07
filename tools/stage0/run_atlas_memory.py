"""Execute the exact Atlas operator with two explicitly granted memory ports.

The opt-in runner cannot open guest-supplied paths or invoke real I/O.
The pure bootstrap and forge still use the original no-host profile.
"""
from aeth11 import ProfileError
from forge_primitive import execute
from text_memory import TextMemory
from verify_primitive import verified_program


def run(artifact: bytes, *, journal: bytes | None = None,
        permit_receipt: bool = False) -> tuple[int, bytes, bytes]:
    status, receipt, diagnostic = _run(artifact, journal, permit_receipt, "atlas.receipt")
    if receipt is None:
        raise ProfileError("Atlas memory operator did not return a receipt")
    return status, receipt, diagnostic


def run_state(artifact: bytes, *, journal: bytes | None = None,
              permit_snapshot: bool = False) -> tuple[int, bytes | None, bytes]:
    return _run(artifact, journal, permit_snapshot, "atlas.state")


def _run(artifact, journal, permit_output, output_object):
    memory = TextMemory("atlas.journal", journal,
                        write_name=output_object if permit_output else None,
                        input_label="Atlas journal")
    weaves, names, _ = verified_program(artifact, atlas_ports=True)
    status, output = execute(weaves, names["main"], (), atlas_ports=memory.call)
    receipt = memory.output
    if (output_object == "atlas.state" and memory.consumed and receipt is None and status == 0
            and output == b"ATLAS: no snapshot written; journal rejected"):
        return status, None, output
    if not memory.consumed or receipt is None or status != len(receipt):
        raise ProfileError("Atlas memory run did not complete the expected receipt contract")
    return status, receipt, output
