# Aether Constitution pin refresh

Historical evidence: this staging batch pinned WPAI Constitution v7.11.0 at
[commit 99d4677](https://github.com/MrWizard94-Compile/Agents-Constitution/commit/99d46778fa4665b152509bf87d671bf9e2e059eb).
Its [canonical push checks](https://github.com/MrWizard94-Compile/Agents-Constitution/actions/runs/48356078447)
passed on Windows and Ubuntu. The 25 binding files were checked against the
same frozen Git object. The checker file's digest is unchanged, so only
the commit line changes in the pin file, together with the CI checkout ref.
The prior v7.9.0 validation remains evidence for the earlier frozen batch,
not proof of the refreshed gate.

The new source clarifies how checks with historical Git oracles must behave
in shallow clones and records Constitution stewardship for the canonical
repository. This change updates Aether's pinned input only. It does not
amend canonical law, grant new Aether permissions, or establish a product
gate pass in advance of the new CI run.
