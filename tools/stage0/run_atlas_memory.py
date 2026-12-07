"""Execute the exact Atlas operator with two explicitly granted memory ports.

The opt-in runner cannot open guest-supplied paths or invoke real I/O.
The pure bootstrap and forge still use the original no-host profile.
"""
from aeth11 import ProfileError
from forge_primitive import execute
from verify_primitive import verified_program

MAX_JOURNAL_BYTES = 4096
MAX_RECEIPT_BYTES = 512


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
    if journal is not None and (type(journal) is not bytes or len(journal) > MAX_JOURNAL_BYTES):
        raise ProfileError("Atlas journal must be bounded caller-provided bytes")
    try:
        source = journal.decode("utf-8") if journal is not None else None
    except UnicodeDecodeError as error:
        raise ProfileError("invalid UTF-8 Atlas journal") from error
    weaves, names, _ = verified_program(artifact, atlas_ports=True)
    read_once = False
    receipt = None

    def port(name, values):
        nonlocal read_once, receipt
        if name == "read_text":
            if values[0] != "atlas.journal" or source is None or read_once:
                raise ProfileError("Atlas journal memory read refused")
            read_once = True
            return source
        if (name != "write_text" or values[0] != output_object or
                not permit_output or not read_once or receipt is not None):
            raise ProfileError("Atlas receipt memory write refused")
        encoded = values[1].encode("utf-8")
        if len(encoded) > MAX_RECEIPT_BYTES:
            raise ProfileError("Atlas receipt exceeds the memory port limit")
        receipt = encoded
        return len(encoded)

    status, output = execute(weaves, names["main"], (), atlas_ports=port)
    if (output_object == "atlas.state" and read_once and receipt is None and status == 0
            and output == b"ATLAS: no snapshot written; journal rejected"):
        return status, None, output
    if not read_once or receipt is None or status != len(receipt):
        raise ProfileError("Atlas memory run did not complete the expected receipt contract")
    return status, receipt, output
