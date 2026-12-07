//! Read-only rename plans for a closed, single-project ordinary weave graph.
use super::{
    closed_cone, encode_seed_module_catalog, module_error, parse_module_source, SeedModuleUnit,
};
use crate::project::{
    parse_project_document, resolve_unit_path, serialize_project_document, ProjectDocument,
    ProjectError, ProjectUnitRole,
};
use crate::{compile_product_seed_modules, sha256_hex, tokenize_fragment, validate_name, Span};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::fs::File;
use std::io::Read;
use std::path::{Path, PathBuf};

const MAX_FILE_BYTES: usize = 128 * 1024;
const MAX_SOURCE_BYTES: usize = 1024 * 1024;
const MAX_UNITS: usize = 32;
const MAX_EDITS: usize = 4096;

fn refuse(message: impl Into<String>) -> ProjectError {
    module_error("AE-RENAME-001", message)
}

fn read_bounded(path: &Path) -> Result<Vec<u8>, ProjectError> {
    if !path.is_file() {
        return Err(refuse(format!("{} is not a regular file", path.display())));
    }
    let mut bytes = Vec::new();
    File::open(path)
        .and_then(|file| {
            file.take((MAX_FILE_BYTES + 1) as u64)
                .read_to_end(&mut bytes)
        })
        .map_err(|error| refuse(format!("could not read {}: {error}", path.display())))?;
    if bytes.len() > MAX_FILE_BYTES {
        return Err(refuse("rename input exceeds file size limit"));
    }
    Ok(bytes)
}

#[derive(Serialize)]
struct Edit {
    start_byte: usize,
    end_byte: usize,
    kind: &'static str,
}

fn spans(
    unit: &SeedModuleUnit,
    target: &str,
    old: &str,
    aliases_to_target: &BTreeSet<&str>,
) -> Result<Vec<Edit>, ProjectError> {
    let mut edits = Vec::new();
    let mut offset = 0;
    for (index, physical) in unit.source.split_inclusive('\n').enumerate() {
        let line = physical.trim_end_matches(['\n', '\r']);
        if unit.key == target {
            let prefix = "export weave ";
            if line.strip_prefix(prefix).is_some_and(|header| {
                header
                    .strip_prefix(old)
                    .is_some_and(|rest| rest.starts_with(' '))
            }) {
                edits.push(Edit {
                    start_byte: offset + prefix.len(),
                    end_byte: offset + prefix.len() + old.len(),
                    kind: "declaration",
                });
            }
        }
        // Only body-level call expressions are admitted. Quoted Aether Text
        // is one token; offsets remain relative to the raw UTF-8 bytes.
        if line.starts_with(' ') {
            let tokens = tokenize_fragment(line, Span::new(index + 1, 1))
                .map_err(|error| refuse(format!("{}: {error}", unit.key)))?;
            let mut end = 0;
            let mut after_call = false;
            for token in tokens {
                let start = end + line[end..].bytes().take_while(|byte| *byte == b' ').count();
                end = start + token.len();
                if after_call {
                    let name = token.strip_suffix(':').unwrap_or(&token);
                    let selected = if let Some((alias, member)) = name.split_once('.') {
                        member == old && aliases_to_target.contains(alias)
                    } else {
                        unit.key == target && name == old
                    };
                    if selected {
                        let start_byte = offset + start + name.len() - old.len();
                        edits.push(Edit {
                            start_byte,
                            end_byte: start_byte + old.len(),
                            kind: "call",
                        });
                    }
                }
                after_call = token == "call";
            }
        }
        offset += physical.len();
    }
    Ok(edits)
}

fn build(entry: &str, units: &[SeedModuleUnit], label: &str) -> Result<String, ProjectError> {
    let wire = encode_seed_module_catalog(entry, &[], units)?;
    let bytes = compile_product_seed_modules(&wire)
        .map_err(|error| refuse(format!("{label} project does not build: {error}")))?;
    Ok(sha256_hex(&bytes))
}

struct SourceSnapshot {
    manifest: Vec<u8>,
    units: Vec<SeedModuleUnit>,
    paths: BTreeMap<String, PathBuf>,
}

fn project_root(project: &Path) -> &Path {
    project
        .parent()
        .filter(|path| !path.as_os_str().is_empty())
        .unwrap_or(Path::new("."))
}

impl SourceSnapshot {
    fn recheck(&self, project: &Path) -> Result<(), ProjectError> {
        if read_bounded(project)? != self.manifest {
            return Err(refuse("stale project manifest"));
        }
        for unit in &self.units {
            let current = resolve_unit_path(project_root(project), &unit.key)?;
            if current != self.paths[&unit.key] || read_bounded(&current)? != unit.source.as_bytes()
            {
                return Err(refuse(format!("stale unit {}", unit.key)));
            }
        }
        Ok(())
    }
}

/// A fully compiled project snapshot, serialized as a single portable bundle.
pub struct ProjectCandidate {
    bundle: String,
    snapshot: SourceSnapshot,
    project: PathBuf,
}

impl ProjectCandidate {
    pub fn bundle(&self) -> &str {
        &self.bundle
    }

    /// Re-read every original immediately before publishing the new bundle.
    pub fn recheck(&self) -> Result<(), ProjectError> {
        self.snapshot.recheck(&self.project)
    }
}

pub type ProjectWeaveRenameCandidate = ProjectCandidate;

/// Prepare a new candidate without modifying the originals or writing anything.
/// The expected digest is mandatory; no client-supplied edit ranges are applied.
pub fn prepare_project_weave_rename_candidate(
    project: &Path,
    target: &str,
    old: &str,
    new: &str,
    expected: &str,
) -> Result<ProjectWeaveRenameCandidate, ProjectError> {
    let (plan, snapshot, candidate, document) =
        prepare_rename(project, target, old, new, Some(expected))?;
    package_candidate(
        project,
        "aether.project-weave-rename-candidate/v1",
        plan,
        snapshot,
        candidate,
        document,
    )
}

fn package_candidate(
    project: &Path,
    schema: &str,
    plan: Value,
    snapshot: SourceSnapshot,
    candidate: Vec<SeedModuleUnit>,
    mut document: ProjectDocument,
) -> Result<ProjectCandidate, ProjectError> {
    let manifest = if let Some(lock) = &mut document.lock {
        let hashes: BTreeMap<_, _> = candidate
            .iter()
            .map(|unit| (unit.key.as_str(), sha256_hex(unit.source.as_bytes())))
            .collect();
        for locked in &mut lock.units {
            locked.sha256.clone_from(&hashes[locked.path.as_str()]);
        }
        serialize_project_document(&document)?
    } else {
        // Preserve the exact original manifest when no lock needs updating.
        String::from_utf8(snapshot.manifest.clone()).map_err(|_| refuse("manifest is not UTF-8"))?
    };
    let files: Vec<_> = candidate
        .into_iter()
        .map(|unit| {
            json!({
                "unit": unit.key,
                "sha256": sha256_hex(unit.source.as_bytes()),
                "source": unit.source,
            })
        })
        .collect();
    let bundle = json!({
        "schema": schema,
        "plan_sha256": plan["plan_sha256"],
        "original_project_sha256": plan["project_sha256"],
        "candidate_aeth_sha256": plan["candidate_aeth_sha256"],
        "manifest_sha256": sha256_hex(manifest.as_bytes()),
        "manifest": manifest,
        "files": files,
    })
    .to_string();
    if bundle.len() > 12 * 1024 * 1024 {
        return Err(refuse("serialized rename candidate exceeds bundle limit"));
    }
    Ok(ProjectCandidate {
        bundle,
        snapshot,
        project: project.to_path_buf(),
    })
}

/// Plan a rename without writing source, manifests or candidate artifacts.
///
/// The exact closed source snapshot is built before and after the planned
/// substitutions. Comparing a saved plan digest rechecks the whole snapshot.
pub fn plan_project_weave_rename(
    project: &Path,
    target: &str,
    old: &str,
    new: &str,
    expected: Option<&str>,
) -> Result<Value, ProjectError> {
    prepare_rename(project, target, old, new, expected).map(|(plan, _, _, _)| plan)
}

type PreparedProject = (Value, SourceSnapshot, Vec<SeedModuleUnit>, ProjectDocument);

fn prepare_rename(
    project: &Path,
    target: &str,
    old: &str,
    new: &str,
    expected: Option<&str>,
) -> Result<PreparedProject, ProjectError> {
    for name in [old, new] {
        if name.len() > 128 {
            return Err(refuse("weave name exceeds rename limit"));
        }
        validate_name(name, Span::new(1, 1), "weave name", false)
            .map_err(|error| refuse(error.to_string()))?;
    }
    if old == new {
        return Err(refuse("rename must change the name"));
    }
    if let Some(digest) = expected {
        if digest.len() != 64
            || !digest
                .bytes()
                .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
        {
            return Err(refuse("expected a lowercase SHA-256 plan digest"));
        }
    }
    let (entry, snapshot, document) = load_snapshot(project)?;
    let units = &snapshot.units;
    let modules = closed_modules(&entry, units)?;
    let owner = modules
        .get(target)
        .ok_or_else(|| refuse("target is not a project unit"))?;
    if owner.role != ProjectUnitRole::Lib || owner.weaves.get(old) != Some(&true) {
        return Err(refuse(
            "target must be an exact exported weave in a library unit",
        ));
    }
    if owner.weaves.contains_key(new) || owner.imports.iter().any(|import| import.alias == new) {
        return Err(refuse("name collision in the declaring unit"));
    }
    let baseline = build(&entry, units, "original")?;
    let mut candidate = units.to_vec();
    let mut files = Vec::new();
    let mut declarations = 0;
    let mut total_edits = 0;
    for (unit, proposed) in units.iter().zip(&mut candidate) {
        let aliases = modules[&unit.key]
            .imports
            .iter()
            .filter(|import| import.path == target)
            .map(|import| import.alias.as_str())
            .collect();
        let edits = spans(unit, target, old, &aliases)?;
        declarations += edits
            .iter()
            .filter(|edit| edit.kind == "declaration")
            .count();
        total_edits += edits.len();
        if total_edits > MAX_EDITS {
            return Err(refuse("rename exceeds edit limit"));
        }
        for edit in edits.iter().rev() {
            proposed
                .source
                .replace_range(edit.start_byte..edit.end_byte, new);
        }
        files.push(json!({
            "unit": unit.key, "before_sha256": sha256_hex(unit.source.as_bytes()),
            "after_sha256": sha256_hex(proposed.source.as_bytes()), "edits": edits,
        }));
    }
    if declarations != 1 {
        return Err(refuse("expected exactly one exported declaration span"));
    }
    let renamed = build(&entry, &candidate, "renamed")?;
    snapshot.recheck(project)?;
    let mut report = json!({
        "schema": "aether.project-weave-rename-plan/v1",
        "project_sha256": sha256_hex(&snapshot.manifest), "entry": entry,
        "target": target, "from": old, "to": new, "baseline_aeth_sha256": baseline,
        "candidate_aeth_sha256": renamed, "files": files,
    });
    let digest = sha256_hex(report.to_string().as_bytes());
    if expected.is_some_and(|expected| expected != digest) {
        return Err(refuse("stale rename plan; no files were changed"));
    }
    report["plan_sha256"] = json!(digest);
    Ok((report, snapshot, candidate, document))
}

fn load_snapshot(
    project: &Path,
) -> Result<(String, SourceSnapshot, ProjectDocument), ProjectError> {
    let signature = read_bounded(project)?;
    let document = parse_project_document(
        std::str::from_utf8(&signature).map_err(|_| refuse("project manifest is not UTF-8"))?,
    )?;
    if document.units.len() > MAX_UNITS
        || document
            .units
            .iter()
            .any(|unit| unit.role == ProjectUnitRole::Test)
    {
        return Err(refuse(
            "rename supports one closed project, at most 32 units and no test entry",
        ));
    }
    let root = project_root(project);
    let entry = document
        .units
        .iter()
        .find(|unit| unit.role == ProjectUnitRole::Main)
        .ok_or_else(|| refuse("project has no main unit"))?
        .path
        .clone();
    let mut units = Vec::new();
    let mut total = 0;
    let mut paths = BTreeMap::new();
    let mut real_paths = BTreeSet::new();
    for unit in &document.units {
        let path = resolve_unit_path(root, &unit.path)?;
        if !real_paths.insert(path.clone()) {
            return Err(refuse("project units must resolve to distinct files"));
        }
        let raw = read_bounded(&path)?;
        total += raw.len();
        if total > MAX_SOURCE_BYTES {
            return Err(refuse("project source exceeds rename limit"));
        }
        if let Some(lock) = &document.lock {
            let sha = sha256_hex(&raw);
            if !lock
                .units
                .iter()
                .any(|locked| locked.path == unit.path && locked.sha256 == sha)
            {
                return Err(refuse(format!("stale project lock for {}", unit.path)));
            }
        }
        let source = String::from_utf8(raw).map_err(|_| refuse("project unit is not UTF-8"))?;
        paths.insert(unit.path.clone(), path);
        units.push(SeedModuleUnit {
            key: unit.path.clone(),
            role: unit.role,
            source,
        });
    }
    units.sort_by(|a, b| a.key.cmp(&b.key));
    Ok((
        entry,
        SourceSnapshot {
            manifest: signature,
            units,
            paths,
        },
        document,
    ))
}

fn closed_modules(
    entry: &str,
    units: &[SeedModuleUnit],
) -> Result<BTreeMap<String, super::ParsedModule>, ProjectError> {
    let mut modules = BTreeMap::new();
    for unit in units {
        if unit
            .source
            .lines()
            .any(|line| line.starts_with("task weave ") || line.starts_with("comptime "))
        {
            return Err(refuse(
                "closed project candidates do not cover tasks or top-level comptime",
            ));
        }
        let parsed = parse_module_source(&unit.key, &unit.source, unit.role)?;
        if parsed.imports.iter().any(|import| import.package.is_some()) {
            return Err(refuse(
                "closed project candidates do not cover workspace package imports",
            ));
        }
        modules.insert(unit.key.clone(), parsed);
    }
    if closed_cone(entry, &modules)?.len() != units.len() {
        return Err(refuse(
            "all declared units must be in the validated main import graph",
        ));
    }
    Ok(modules)
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct TransactionRequest {
    schema: String,
    expected_project_sha256: String,
    changes: Vec<UnitReplacement>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct UnitReplacement {
    unit: String,
    expected_unit_sha256: String,
    source: String,
}

fn is_sha256(digest: &str) -> bool {
    digest.len() == 64
        && digest
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

fn prepare_transaction(
    project: &Path,
    request_bytes: &[u8],
    expected: Option<&str>,
) -> Result<PreparedProject, ProjectError> {
    if request_bytes.len() > 12 * MAX_SOURCE_BYTES {
        return Err(refuse("transaction packet exceeds size limit"));
    }
    if expected.is_some_and(|value| !is_sha256(value)) {
        return Err(refuse("expected a lowercase SHA-256 plan digest"));
    }
    let req: TransactionRequest = serde_json::from_slice(request_bytes)
        .map_err(|error| refuse(format!("invalid transaction packet: {error}")))?;
    if req.schema != "aether.project-transaction/v1"
        || req.changes.is_empty()
        || req.changes.len() > MAX_UNITS
    {
        return Err(refuse("unsupported schema or transaction change count"));
    }
    let (entry, snapshot, document) = load_snapshot(project)?;
    let project_digest = sha256_hex(&snapshot.manifest);
    if req.expected_project_sha256 != project_digest {
        return Err(refuse("transaction manifest pin is stale"));
    }
    let mut candidate = snapshot.units.clone();
    let mut changed = BTreeSet::new();
    for replacement in req.changes {
        if !changed.insert(replacement.unit.clone()) {
            return Err(refuse("duplicate transaction unit"));
        }
        let unit = candidate
            .iter_mut()
            .find(|unit| unit.key == replacement.unit)
            .ok_or_else(|| refuse("transaction unit is outside the closed project"))?;
        if replacement.expected_unit_sha256 != sha256_hex(unit.source.as_bytes()) {
            return Err(refuse(format!(
                "transaction unit pin is stale: {}",
                unit.key
            )));
        }
        if replacement.source.is_empty()
            || replacement.source.len() > MAX_FILE_BYTES
            || replacement.source == unit.source
        {
            return Err(refuse(
                "transaction replacement is empty, too large, or unchanged",
            ));
        }
        unit.source = replacement.source;
    }
    if candidate
        .iter()
        .map(|unit| unit.source.len())
        .sum::<usize>()
        > MAX_SOURCE_BYTES
    {
        return Err(refuse("transaction source exceeds size limit"));
    }
    closed_modules(&entry, &snapshot.units)?;
    closed_modules(&entry, &candidate)?;
    let baseline = build(&entry, &snapshot.units, "original")?;
    let proposed = build(&entry, &candidate, "transaction")?;
    let files: Vec<_> = snapshot.units.iter().zip(&candidate).map(|(before, after)| {
        json!({"unit": before.key, "before_sha256": sha256_hex(before.source.as_bytes()),
               "after_sha256": sha256_hex(after.source.as_bytes()), "changed": changed.contains(&before.key)})
    }).collect();
    snapshot.recheck(project)?;
    let mut report = json!({
        "schema": "aether.project-transaction-plan/v1", "project_sha256": project_digest, "entry": entry,
        "request_sha256": sha256_hex(request_bytes), "baseline_aeth_sha256": baseline,
        "candidate_aeth_sha256": proposed, "files": files,
    });
    let digest = sha256_hex(report.to_string().as_bytes());
    if expected.is_some_and(|value| value != digest) {
        return Err(refuse("stale transaction plan; no files were changed"));
    }
    report["plan_sha256"] = json!(digest);
    Ok((report, snapshot, candidate, document))
}

/// Validate all explicitly pinned unit replacements together without writing files.
pub fn plan_project_transaction(project: &Path, request: &[u8]) -> Result<Value, ProjectError> {
    prepare_transaction(project, request, None).map(|(plan, _, _, _)| plan)
}

/// Revalidate a reviewed plan and package its whole candidate snapshot.
pub fn prepare_project_transaction_candidate(
    project: &Path,
    request: &[u8],
    expected: &str,
) -> Result<ProjectCandidate, ProjectError> {
    let (plan, snapshot, candidate, document) =
        prepare_transaction(project, request, Some(expected))?;
    package_candidate(
        project,
        "aether.project-transaction-candidate/v1",
        plan,
        snapshot,
        candidate,
        document,
    )
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn spans_select_only_the_exact_alias_and_callee_in_utf8_crlf() {
        let unit = SeedModuleUnit {
            key: "main.ae".to_owned(),
            role: ProjectUnitRole::Main,
            source: "world test\r\n  speak \"café call stock.total\"\r\n  bind other <- call decoy.total\r\n  bind plus <- call stock.totalized\r\n  yield call stock.total\r\n".to_owned(),
        };
        let updates = spans(&unit, "lib/stock.ae", "total", &BTreeSet::from(["stock"])).unwrap();
        assert_eq!(updates.len(), 1);
        let edit = &updates[0];
        assert_eq!(edit.kind, "call");
        assert_eq!(edit.start_byte, unit.source.rfind("total").unwrap());
        assert_eq!(&unit.source[edit.start_byte..edit.end_byte], "total");

        let library = SeedModuleUnit {
            key: "lib/stock.ae".to_owned(),
            role: ProjectUnitRole::Lib,
            source: "world stock\nexport weave total [] -> Whole:\n  yield 1\nweave other [] -> Whole:\n  yield call total\n".to_owned(),
        };
        let updates = spans(&library, "lib/stock.ae", "total", &BTreeSet::new()).unwrap();
        assert_eq!(updates.len(), 2);
        assert_eq!(updates[0].kind, "declaration");
        assert_eq!(updates[1].kind, "call");
    }
}
