# Aether Constitution pin: v7.16.0

Historical evidence: the locally prepared update pinned the v7.16.0 source at [76600fa](https://github.com/MrWizard94-Compile/Agents-Constitution/commit/76600fac5b98f0b4a7e6bd58c1aef856a1e79886).
The version declared by that exact source, all 25 binding file hashes, and the
[canonical main push](https://github.com/MrWizard94-Compile/Agents-Constitution/actions/runs/48360702769)
were independently verified. All five jobs passed across Windows and Ubuntu.
The verifier SHA-256 is unchanged. This is a project dependency refresh, not
a canonical Constitution amendment or proof that Aether CI passed. This pin
proposal was superseded before staging by the v7.17.0 refresh.

Review focus: compatibility fixtures must isolate each compatibility axis,
cross-owner byte contracts need an explicit reviewed record, and GitHub CI
passing is distinct from hosting enforcement. The existing sibling parity
pins for [SEF](https://github.com/MrWizard94-Compile/WPAI-Shared-Execution-Framework/commit/4c2bfaca944302b49b5fd943033984a129858b30)
and [CGP](https://github.com/MrWizard94-Compile/Composable-Game-Platform/commit/0deefa50d6580719f0e30a61112915335aeca8cb)
are deliberate historical baseline commits rather than releases; both exact
objects resolved through the owning GitHub repositories. They are unchanged.

## CI versus hosting enforcement

On December 9, 2026, the GitHub branch endpoint for Aether main reported
protection disabled and no required contexts. Its effective branch rules
endpoint returned no rules. This work relies on an observed, manually checked
CI gate; GitHub does not currently enforce it. To make CI a merge barrier,
a repository administrator would need to configure the exact job contexts
windows-latest and ubuntu-latest on main, then verify them against a real
push and the effective hosting rules. This pin refresh does not change
hosting rules or workflow permission settings.

The repository Actions defaults report read-only token permissions and no
permission to approve pull requests. The workflow retains its explicit scope.
