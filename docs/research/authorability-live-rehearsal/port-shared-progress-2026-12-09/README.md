# Shared navigation progression calibration

Granite 3.3 8B, four threads, same local runtime and navigation capabilities
for both workflow labels. Unlike the [earlier repeated-list run](../port-transport-2026-12-09/README.md),
both sides started with the actual inventory. The controller permitted
reads of unvisited units until it observed the requested phrase and then
allowed a report. The model still picked the unit and copied the actual
line number and text. Arm order was reversed between the two public tasks.

| Public task | Text | Semantic label | Input + output tokens per arm |
| --- | --- | --- | ---: |
| Find arithmetic | Pass, one read then report | Pass, one read then report | 334 + 68 |
| Find invocation | Pass, wrong unit then correct unit and report | Same | 712 + 103 |

All ten model calls were local. The same ephemeral loopback server refused
an unauthenticated request with HTTP 401 before inference. No credential
is in the archive. The [archive index](archive-index.json) covers all prompts,
replies, source reads, receipts, grades, timing and setup logs. Public
copies remove Windows path prefixes and ephemeral directory names and
normalize newlines; raw originals are held separately.

**Scope:** This shows that the shared, bounded navigation controller
can move past the listing trap on two public checks. Compared with the
previous run, the prompt and available actions both changed. It does not
isolate either change, test semantic inspection or editing, establish
sandbox isolation, or measure a workflow advantage. In particular both
labels saw the same interface and made the same wrong first choice on one
task. The next calibration is a real write and independently verified
behavior from each workflow, with the same navigation and comparable
repair budgets.
