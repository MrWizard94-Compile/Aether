#!/usr/bin/env python3
"""Run verified AETH v11 primitive main (including calls), with no guest services."""
import argparse
from pathlib import Path

from aeth11 import ProfileError
from forge_primitive import bounded_read, execute
from verify_primitive import verified_program


def run(artifact, **limits):
    weaves, names, _ = verified_program(artifact)
    return execute(weaves, names["main"], (), **limits)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    args = parser.parse_args()
    try:
        result, spoken = run(bounded_read(args.artifact))
    except (OSError, ProfileError) as error:
        parser.exit(1, f"AETH stage-0 run refused input: {error}\n")
    # Guest Text is shown as escaped data, including control characters.
    if spoken:
        print(f"AETH stage-0 guest Text: {ascii(spoken.decode('utf-8'))}")
    print(f"AETH stage-0 primitive main returned {result}")


if __name__ == "__main__":
    main()
