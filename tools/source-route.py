#!/usr/bin/env python3
"""Find bounded source and test anchors in the exact committed Aether snapshot."""
import argparse
import json
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SCOPE = ("crates", "apps", "seed", "stdlib", "tools", "showcases", "examples")
SYMBOL = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,95}\Z", re.ASCII)
DECLARATION = re.compile(
    r"^\s*(?:(?:pub(?:\([^)]*\))?|async|unsafe|const|export|task)\s+)*"
    r"(?:fn|weave|def|class|struct|enum|trait|type|const)\s+(?P<name>[A-Za-z_][A-Za-z0-9_]*)\b"
)
SOURCE_SUFFIXES = {".rs", ".ae", ".py", ".ps1"}


def git(*args, allowed=(0,)):
    result = subprocess.run(
        ["git", "--no-pager", "-C", str(ROOT), *args],
        capture_output=True, timeout=20, check=False,
    )
    if result.returncode not in allowed:
        raise ValueError(result.stderr.decode("utf-8", errors="replace").strip() or
                         f"git returned {result.returncode}")
    return result.stdout


def test_path(path):
    parts = Path(path).parts
    stem = Path(path).stem
    return ("tests" in parts or stem.startswith(("test_", "test-")) or
            stem.endswith(("_test", "_tests", "-test")))


def excerpt(line, match):
    start = max(0, match.start() - 48)
    end = min(len(line), start + 160)
    return ("…" if start else "") + line[start:end].strip() + ("…" if end < len(line) else "")


def locate(revision, symbol, cap):
    # Only first-party executable source from HEAD, never untracked or dirty
    # worktree content. -z separates path and location, not the line ending.
    raw = git("grep", "-n", "-z", "-I", "-F", "-B2", "--no-color", "-m", "80",
              "-e", symbol, revision, "--", *SCOPE, allowed=(0, 1))
    wanted = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(symbol)}(?![A-Za-z0-9_])")
    seen = set()
    hits = []
    prior = {}
    for row in raw.split(b"\n"):
        if not row or row == b"--":
            continue
        key, line_number, content = row.split(b"\0", 2)
        path = key.decode().removeprefix(revision + ":")
        if Path(path).suffix not in SOURCE_SUFFIXES:
            continue
        line = content.decode("utf-8", errors="replace")
        index = int(line_number)
        previous, attributes = prior.get(path, (0, ()))
        is_inline_test = (index == previous + 1 and "#[test]" in attributes)
        prior[path] = (index, (*attributes[-1:], line.strip()) if index == previous + 1 else
                       (line.strip(),))
        match = wanted.search(line)
        if not match:
            continue
        seen.add(path)
        decl = DECLARATION.match(line)
        defined = decl is not None and decl.group("name") == symbol
        is_test = test_path(path) or (defined and (symbol.startswith("test_") or is_inline_test))
        kind = ("test-definition" if is_test else "definition") if defined else (
            "test-reference" if is_test else "reference")
        rank = {"definition": 0, "test-definition": 0, "test-reference": 1, "reference": 2}
        hits.append((rank[kind], path, index, kind, excerpt(line, match)))
    ranked = sorted(hits)[:cap]
    return ([{"path": path, "line": number, "kind": kind, "excerpt": snippet}
             for _, path, number, kind, snippet in ranked],
            len(hits), seen)


def build_report(symbols, cap):
    if not 1 <= len(symbols) <= 8 or len(set(symbols)) != len(symbols):
        raise ValueError("provide one to eight distinct symbols")
    if not 1 <= cap <= 12:
        raise ValueError("hit limit must be between 1 and 12")
    if any(not SYMBOL.fullmatch(symbol) for symbol in symbols):
        raise ValueError("symbols must be ASCII source identifiers")
    revision = git("rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    queries, emitted, scanned = [], set(), set()
    for name in symbols:
        hits, found, paths = locate(revision, name, cap)
        queries.append({"symbol": name, "hits": hits, "ranked_hit_count": found,
                        "truncated": found > cap})
        emitted.update(h["path"] for h in hits)
        scanned.update(paths)
    # Report only file sizes, not their contents. This comparison is bytes of
    # hints versus loading the same full files, not token or time savings.
    full_bytes = sum(int(git("cat-file", "-s", f"{revision}:{path}")) for path in sorted(emitted))
    hint_bytes = len(json.dumps(queries, sort_keys=True, ensure_ascii=True,
                                separators=(",", ":")).encode())
    return {"schema": "aether.source-route/v1", "commit": revision, "queries": queries,
            "basis": "lexical hints from committed source, not semantic dependencies",
            "max_hits_per_symbol": cap, "git_match_cap_per_file": 80,
            "matching_file_count": len(scanned), "returned_file_count": len(emitted),
            "compact_query_json_bytes": hint_bytes, "returned_full_source_bytes": full_bytes}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("symbols", nargs="+")
    parser.add_argument("--hits", type=int, default=6)
    args = parser.parse_args()
    try:
        result = build_report(args.symbols, args.hits)
    except (OSError, subprocess.TimeoutExpired, ValueError) as error:
        parser.exit(2, f"Aether source route refused: {error}\n")
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if all(query["hits"] for query in result["queries"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
