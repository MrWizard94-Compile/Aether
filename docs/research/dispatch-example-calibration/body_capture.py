"""Bounded response-body capture for the local public rehearsal."""
from dataclasses import dataclass
import http.client
import time


@dataclass(frozen=True)
class Body:
    status: str
    data: bytes


def capture_body(response, sock, cap, deadline):
    """Read up to cap bytes, recording failures without invoking a model.

    deadline uses monotonic time. This bounds each body socket wait by the
    remaining time and refuses completions after the deadline. It is not a
    process-level kill deadline or a bound on HTTP connection/headers.
    """
    if type(cap) is not int or not 1 <= cap <= 128 * 1024 * 1024:
        raise ValueError("invalid body capture limit")
    data = bytearray()
    while True:
        left = deadline - time.monotonic()
        if left <= 0:
            return Body("timeout", bytes(data))
        try:
            sock.settimeout(left)
            block = response.read1(min(4096, cap + 1 - len(data)))
        except http.client.IncompleteRead as error:
            data.extend(error.partial[:cap - len(data)])
            return Body("truncated", bytes(data))
        except TimeoutError:
            return Body("timeout", bytes(data))
        except (OSError, http.client.HTTPException):
            return Body("read_error", bytes(data))
        data.extend(block)
        if time.monotonic() >= deadline:
            return Body("timeout", bytes(data[:cap]))
        if len(data) > cap:
            return Body("limit", bytes(data[:cap]))
        if not block:
            return Body("truncated" if response.length else "complete", bytes(data))


def evidence_body(body, secret):
    """Withhold the entire body on a known literal echo or partial suffix."""
    if not secret:
        raise ValueError("missing credential marker")
    if secret in body.data:
        return None
    if body.status != "complete" and any(
        body.data.endswith(secret[:n]) for n in range(1, min(len(secret) - 1, len(body.data)) + 1)
    ):
        return None
    return body.data
