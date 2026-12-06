# Guarded structural edit candidates

Use the guarded candidate path when an agent inspected one file revision and
must not overwrite a newer source or a different output:

```text
aether apply-edit input.ae edit.json --output-new candidate.ae --expect-source-sha256 <64-lowercase-hex-digits>
```

Record the SHA-256 of the exact input file bytes used to build the inspect
result. For example, use `sha256sum input.ae` on Linux, or
`(Get-FileHash -Algorithm SHA256 input.ae).Hash.ToLowerInvariant()` in
PowerShell. Retain the hash with the inspected snapshot, instead of
recomputing it after choosing an edit. LF and CRLF are different byte
revisions even when they have the same canonical representation.

The existing `aether.edit/v8` `baseSource` and operation validation still
apply. After core validation, the CLI rechecks the input and publishes the
complete candidate under a new `.ae` filename without replacing an existing path.
The extension keeps output names separate from internal `.tmp` names even
on case-insensitive filesystems. The candidate name must be UTF-8 and may
not contain a colon (including alternate stream names).
Input, edit request, and unrelated output files are not replaced by this
mode. The final candidate derives from the hash-matched snapshot. This is
not an in-place edit, cross-file compare-and-swap, lock shared with editors,
or a promise that the source cannot change after the last revision check.
Review and integrate the candidate separately.

Use regular-file inputs and trusted input/output directories on a
filesystem supporting hard links. Do not use this mode against directories
where an untrusted writer can replace parents or turn inputs into devices.
The CLI stages a private-named file next to the output, syncs it before
publication, and links it without replacement. It does not fall back to a
clobbering rename or a partial write to the final path. Ordinary failures
clean up the temporary name on a best-effort basis; a process crash can
leave a `.aether-edit-*.tmp` file. The legacy `--output` mode is unchanged
and is not guarded.

- `AE-EDIT-WRITE-001`: revision mismatch. Re-inspect and rebuild the edit.
- `AE-EDIT-WRITE-002`: destination or new-file publication refused. Keep the
  existing file; choose a fresh name in a supported directory.
- `AE-EDIT-WRITE-003`: invalid guard, nonregular or oversized guarded input,
  unreadable/non-UTF-8 input, or a candidate name without the `.ae` extension.
  Correct the request before retrying.
