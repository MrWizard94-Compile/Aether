//! Read-only rename plans for a closed, single-project ordinary weave or record graph.
use super::{
    closed_cone, encode_seed_module_catalog, module_error, parse_module_source, visit_code_parts,
    SeedModuleUnit,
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
const MAX_TEST_ENTRIES: usize = 8;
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

/// Tokenize the body without its exterior conditional block delimiter.
///
/// This mirrors the choose/while expression boundary in the parser. Only
/// a final delimiter is removed; raw line offsets and quoted bytes stay put.
fn rename_body_fragment(line: &str) -> &str {
    let command = line.trim_start_matches(' ');
    if command.starts_with("choose ") || command.starts_with("while ") {
        line.strip_suffix(':').unwrap_or(line)
    } else {
        line
    }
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
            let tokens = tokenize_fragment(rename_body_fragment(line), Span::new(index + 1, 1))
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

#[derive(Copy, Clone, Eq, PartialEq)]
enum RenameTarget {
    Weave,
    Record,
}

fn select_record_symbol(
    unit_key: &str,
    target: &str,
    old: &str,
    aliases_to_target: &BTreeSet<&str>,
    token: &str,
    base_offset: usize,
    kind: &'static str,
) -> Option<Edit> {
    if unit_key == target && token == old {
        return Some(Edit {
            start_byte: base_offset,
            end_byte: base_offset + old.len(),
            kind,
        });
    }
    let (alias, member) = token.split_once('.')?;
    if member == old && aliases_to_target.contains(alias) {
        let start_byte = base_offset + alias.len() + 1;
        return Some(Edit {
            start_byte,
            end_byte: start_byte + old.len(),
            kind,
        });
    }
    None
}

fn record_spans(
    unit: &SeedModuleUnit,
    target: &str,
    old: &str,
    aliases_to_target: &BTreeSet<&str>,
) -> Result<Vec<Edit>, ProjectError> {
    let mut edits = Vec::new();
    let mut offset = 0usize;
    for (index, physical) in unit.source.split_inclusive('\n').enumerate() {
        let line = physical.trim_end_matches(['\n', '\r']);
        if unit.key == target {
            let prefix = "export record ";
            if line.strip_prefix(prefix).is_some_and(|header| {
                header
                    .strip_prefix(old)
                    .is_some_and(|rest| rest.starts_with([' ', '[']))
            }) {
                edits.push(Edit {
                    start_byte: offset + prefix.len(),
                    end_byte: offset + prefix.len() + old.len(),
                    kind: "declaration",
                });
            }
        }
        if line.starts_with("weave ")
            || line.starts_with("export weave ")
            || line.starts_with("host weave ")
            || line.starts_with("foreign weave ")
        {
            let mut part_start = 0usize;
            visit_code_parts(line, |part, code| {
                if code {
                    let mut cursor = 0usize;
                    while cursor < part.len() {
                        let tail = &part[cursor..];
                        let param = tail.find(": ").map(|pos| (pos, ": ", &[',', ']'][..]));
                        let ret = tail.find("-> ").map(|pos| (pos, "-> ", &[':', ' '][..]));
                        let next = match (param, ret) {
                            (Some(a), Some(b)) => Some(if a.0 <= b.0 { a } else { b }),
                            (Some(a), None) | (None, Some(a)) => Some(a),
                            (None, None) => None,
                        };
                        let Some((rel_pos, prefix, delimiters)) = next else {
                            break;
                        };
                        let token_start = cursor + rel_pos + prefix.len();
                        let after = &part[token_start..];
                        let token_end = token_start + after.find(delimiters).unwrap_or(after.len());
                        let token = &part[token_start..token_end];
                        if let Some(edit) = select_record_symbol(
                            &unit.key,
                            target,
                            old,
                            aliases_to_target,
                            token,
                            offset + part_start + token_start,
                            "type",
                        ) {
                            edits.push(edit);
                        }
                        cursor = token_end;
                    }
                }
                part_start += part.len();
            });
        } else if line.starts_with(' ') && !line.trim_start().starts_with('#') {
            let tokens = tokenize_fragment(rename_body_fragment(line), Span::new(index + 1, 1))
                .map_err(|error| refuse(format!("{}: {error}", unit.key)))?;
            let mut end = 0usize;
            let mut after_make = false;
            for token in tokens {
                let start = end + line[end..].bytes().take_while(|byte| *byte == b' ').count();
                end = start + token.len();
                if after_make {
                    if let Some(edit) = select_record_symbol(
                        &unit.key,
                        target,
                        old,
                        aliases_to_target,
                        &token,
                        offset + start,
                        "make",
                    ) {
                        edits.push(edit);
                    }
                }
                after_make = token == "make";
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

fn build_test_entries(
    units: &[SeedModuleUnit],
    label: &str,
) -> Result<BTreeMap<String, String>, ProjectError> {
    units
        .iter()
        .filter(|unit| unit.role == ProjectUnitRole::Test)
        .map(|unit| {
            // Use the same full manifest catalog and selected entry as project test,
            // but compile only. Never run guest code or create host grants here.
            build(&unit.key, units, &format!("{label} test {}", unit.key))
                .map(|digest| (unit.key.clone(), digest))
        })
        .collect()
}

pub(super) struct SourceSnapshot {
    pub(super) manifest: Vec<u8>,
    pub(super) units: Vec<SeedModuleUnit>,
    paths: BTreeMap<String, PathBuf>,
}

fn project_root(project: &Path) -> &Path {
    project
        .parent()
        .filter(|path| !path.as_os_str().is_empty())
        .unwrap_or(Path::new("."))
}

impl SourceSnapshot {
    pub(super) fn recheck(&self, project: &Path) -> Result<(), ProjectError> {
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
pub type ProjectRecordRenameCandidate = ProjectCandidate;

/// A one-shot review object retaining the exact locally compiled rename.
///
/// It cannot be deserialized or mutated by a caller. Approval still requires
/// the exact displayed digest and rechecks the manifest and original sources.
pub struct ProjectWeaveRenameReview {
    project: PathBuf,
    prepared: PreparedProject,
}

impl ProjectWeaveRenameReview {
    pub fn plan(&self) -> &Value {
        &self.prepared.0
    }

    pub fn approve(self, expected: &str) -> Result<ProjectWeaveRenameCandidate, ProjectError> {
        check_rename_digest(expected)?;
        let (plan, snapshot, candidate, document) = self.prepared;
        if plan["plan_sha256"].as_str() != Some(expected) {
            return Err(refuse("stale rename plan; no files were changed"));
        }
        snapshot.recheck(&self.project)?;
        package_candidate(
            &self.project,
            "aether.project-weave-rename-candidate/v1",
            plan,
            snapshot,
            candidate,
            document,
        )
    }
}

/// Resolve, compile and retain a weave rename in one address space.
/// This does not publish files. The caller must recheck again at publication.
pub fn prepare_project_weave_rename_review(
    project: &Path,
    target: &str,
    old: &str,
    new: &str,
) -> Result<ProjectWeaveRenameReview, ProjectError> {
    // Anchor the input without canonicalizing away a path that can itself drift.
    let project = std::path::absolute(project).map_err(|error| refuse(error.to_string()))?;
    let prepared = prepare_rename_kind(&project, target, old, new, None, RenameTarget::Weave)?;
    Ok(ProjectWeaveRenameReview { project, prepared })
}

/// Prepare a new candidate without modifying the originals or writing anything.
/// The expected digest is mandatory; no client-supplied edit ranges are applied.
pub fn prepare_project_weave_rename_candidate(
    project: &Path,
    target: &str,
    old: &str,
    new: &str,
    expected: &str,
) -> Result<ProjectWeaveRenameCandidate, ProjectError> {
    let (plan, snapshot, candidate, document) = prepare_rename_kind(
        project,
        target,
        old,
        new,
        Some(expected),
        RenameTarget::Weave,
    )?;
    package_candidate(
        project,
        "aether.project-weave-rename-candidate/v1",
        plan,
        snapshot,
        candidate,
        document,
    )
}

/// Prepare a new candidate for renaming an exported library record across units.
/// The expected plan digest is mandatory; no client-supplied edit ranges are applied.
pub fn prepare_project_record_rename_candidate(
    project: &Path,
    target: &str,
    old: &str,
    new: &str,
    expected: &str,
) -> Result<ProjectRecordRenameCandidate, ProjectError> {
    let (plan, snapshot, candidate, document) = prepare_rename_kind(
        project,
        target,
        old,
        new,
        Some(expected),
        RenameTarget::Record,
    )?;
    package_candidate(
        project,
        "aether.project-record-rename-candidate/v1",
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
    let mut bundle = json!({
        "schema": schema,
        "plan_sha256": plan["plan_sha256"],
        "original_project_sha256": plan["project_sha256"],
        "candidate_aeth_sha256": plan["candidate_aeth_sha256"],
        "manifest_sha256": sha256_hex(manifest.as_bytes()),
        "manifest": manifest,
        "files": files,
    });
    if let Some(tests) = plan.get("test_entries") {
        bundle["test_entries"] = Value::Array(
            tests.as_array().expect("internal test entry list").iter().map(|test| {
                json!({"unit": test["unit"], "candidate_aeth_sha256": test["candidate_aeth_sha256"]})
            }).collect(),
        );
    }
    let bundle = bundle.to_string();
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
    prepare_rename_kind(project, target, old, new, expected, RenameTarget::Weave)
        .map(|(plan, _, _, _)| plan)
}

/// Plan a cross-module exported record rename without modifying source or manifests.
pub fn plan_project_record_rename(
    project: &Path,
    target: &str,
    old: &str,
    new: &str,
    expected: Option<&str>,
) -> Result<Value, ProjectError> {
    prepare_rename_kind(project, target, old, new, expected, RenameTarget::Record)
        .map(|(plan, _, _, _)| plan)
}

type PreparedProject = (Value, SourceSnapshot, Vec<SeedModuleUnit>, ProjectDocument);

fn check_rename_digest(digest: &str) -> Result<(), ProjectError> {
    if digest.len() != 64
        || !digest
            .bytes()
            .all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
    {
        return Err(refuse("expected a lowercase SHA-256 plan digest"));
    }
    Ok(())
}

fn prepare_rename_kind(
    project: &Path,
    target: &str,
    old: &str,
    new: &str,
    expected: Option<&str>,
    kind: RenameTarget,
) -> Result<PreparedProject, ProjectError> {
    let label = match kind {
        RenameTarget::Weave => "weave name",
        RenameTarget::Record => "record name",
    };
    for name in [old, new] {
        if name.len() > 128 {
            return Err(refuse(format!("{label} exceeds rename limit")));
        }
        validate_name(name, Span::new(1, 1), label, false)
            .map_err(|error| refuse(error.to_string()))?;
    }
    if old == new {
        return Err(refuse("rename must change the name"));
    }
    if let Some(digest) = expected {
        check_rename_digest(digest)?;
    }
    let (entry, snapshot, document) = load_snapshot(project, true)?;
    let units = &snapshot.units;
    let modules = closed_modules(&entry, units)?;
    let owner = modules
        .get(target)
        .ok_or_else(|| refuse("target is not a project unit"))?;
    match kind {
        RenameTarget::Weave => {
            if owner.role != ProjectUnitRole::Lib || owner.weaves.get(old) != Some(&true) {
                return Err(refuse(
                    "target must be an exact exported weave in a library unit",
                ));
            }
        }
        RenameTarget::Record => {
            if owner.role != ProjectUnitRole::Lib || owner.records.get(old) != Some(&true) {
                return Err(refuse(
                    "target must be an exact exported record in a library unit",
                ));
            }
        }
    }
    if owner.weaves.contains_key(new)
        || owner.records.contains_key(new)
        || owner.imports.iter().any(|import| import.alias == new)
    {
        return Err(refuse("name collision in the declaring unit"));
    }
    let baseline = build(&entry, units, "original")?;
    let baseline_tests = build_test_entries(units, "original")?;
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
        let edits = match kind {
            RenameTarget::Weave => spans(unit, target, old, &aliases)?,
            RenameTarget::Record => record_spans(unit, target, old, &aliases)?,
        };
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
    let renamed_tests = build_test_entries(&candidate, "renamed")?;
    snapshot.recheck(project)?;
    let schema = match kind {
        RenameTarget::Weave => "aether.project-weave-rename-plan/v1",
        RenameTarget::Record => "aether.project-record-rename-plan/v1",
    };
    let mut report = json!({
        "schema": schema,
        "project_sha256": sha256_hex(&snapshot.manifest), "entry": entry,
        "target": target, "from": old, "to": new, "baseline_aeth_sha256": baseline,
        "candidate_aeth_sha256": renamed, "files": files,
    });
    if !baseline_tests.is_empty() {
        report["test_entries"] = Value::Array(
            baseline_tests
                .into_iter()
                .map(|(unit, original)| {
                    json!({"baseline_aeth_sha256": original,
                       "candidate_aeth_sha256": renamed_tests[&unit], "unit": unit})
                })
                .collect(),
        );
    }
    let digest = sha256_hex(report.to_string().as_bytes());
    if expected.is_some_and(|expected| expected != digest) {
        return Err(refuse("stale rename plan; no files were changed"));
    }
    report["plan_sha256"] = json!(digest);
    Ok((report, snapshot, candidate, document))
}

pub(super) fn load_snapshot(
    project: &Path,
    allow_test_entries: bool,
) -> Result<(String, SourceSnapshot, ProjectDocument), ProjectError> {
    let signature = read_bounded(project)?;
    let document = parse_project_document(
        std::str::from_utf8(&signature).map_err(|_| refuse("project manifest is not UTF-8"))?,
    )?;
    let test_count = document
        .units
        .iter()
        .filter(|unit| unit.role == ProjectUnitRole::Test)
        .count();
    if document.units.len() > MAX_UNITS || test_count > MAX_TEST_ENTRIES {
        return Err(refuse("closed project exceeds 32 units or 8 test entries"));
    }
    if test_count != 0 && !allow_test_entries {
        return Err(refuse("project transactions do not cover test entries"));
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

pub(super) fn closed_modules(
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
    let mut reached: BTreeSet<_> = closed_cone(entry, &modules)?.into_iter().collect();
    for test in units
        .iter()
        .filter(|unit| unit.role == ProjectUnitRole::Test)
    {
        reached.extend(closed_cone(&test.key, &modules)?);
    }
    if reached.len() != units.len() {
        return Err(refuse(
            "all declared units must be in the validated main or test import graphs",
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
    source: Option<String>,
    edits: Option<Vec<SpanReplacement>>,
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
struct SpanReplacement {
    start_byte: usize,
    end_byte: usize,
    before: String,
    after: String,
}

fn resolve_span_replacements(
    source: &str,
    edits: &[SpanReplacement],
) -> Result<String, ProjectError> {
    if edits.is_empty() || edits.len() > MAX_EDITS {
        return Err(refuse("unsupported transaction span count"));
    }
    let mut out = String::with_capacity(source.len());
    let mut cursor = 0;
    let mut previous_start = None;
    for edit in edits {
        if edit.start_byte < cursor || previous_start == Some(edit.start_byte) {
            return Err(refuse(
                "transaction spans must be increasing and non-overlapping",
            ));
        }
        let current = source
            .get(edit.start_byte..edit.end_byte)
            .ok_or_else(|| refuse("transaction span is not a valid UTF-8 byte range"))?;
        if current != edit.before || edit.before == edit.after {
            return Err(refuse("transaction span text is stale or unchanged"));
        }
        let unchanged = &source[cursor..edit.start_byte];
        if out.len() + unchanged.len() + edit.after.len() > MAX_FILE_BYTES {
            return Err(refuse("transaction span result exceeds file size limit"));
        }
        out.push_str(unchanged);
        out.push_str(&edit.after);
        cursor = edit.end_byte;
        previous_start = Some(edit.start_byte);
    }
    let tail = &source[cursor..];
    if out.len() + tail.len() > MAX_FILE_BYTES {
        return Err(refuse("transaction span result exceeds file size limit"));
    }
    out.push_str(tail);
    Ok(out)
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
    let spans = match req.schema.as_str() {
        "aether.project-transaction/v1" => false,
        "aether.project-transaction/v2" => true,
        _ => return Err(refuse("unsupported transaction schema")),
    };
    if req.changes.is_empty() || req.changes.len() > MAX_UNITS {
        return Err(refuse("unsupported transaction change count"));
    }
    let mut remaining_edits = MAX_EDITS;
    let (entry, snapshot, document) = load_snapshot(project, false)?;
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
        let source = match (spans, replacement.source, replacement.edits) {
            (false, Some(source), None) => source,
            (true, None, Some(edits)) => {
                remaining_edits = remaining_edits
                    .checked_sub(edits.len())
                    .ok_or_else(|| refuse("transaction exceeds total span limit"))?;
                resolve_span_replacements(&unit.source, &edits)?
            }
            _ => return Err(refuse("v1 requires source and v2 requires edits")),
        };
        if source.is_empty() || source.len() > MAX_FILE_BYTES || source == unit.source {
            return Err(refuse(
                "transaction replacement is empty, too large, or unchanged",
            ));
        }
        unit.source = source;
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
    fn span_replacements_use_original_utf8_boundaries() {
        let edit = |start_byte, end_byte, before: &str, after: &str| SpanReplacement {
            start_byte,
            end_byte,
            before: before.into(),
            after: after.into(),
        };
        assert_eq!(
            resolve_span_replacements(
                "aéb",
                &[
                    edit(0, 0, "", "x"),
                    edit(1, 3, "é", ""),
                    edit(3, 4, "b", "z")
                ]
            )
            .expect("independent original ranges"),
            "xaz"
        );
        assert!(resolve_span_replacements("aéb", &[edit(2, 3, "", "x")])
            .unwrap_err()
            .message
            .contains("UTF-8 byte range"));
        assert!(
            resolve_span_replacements("aéb", &[edit(0, 3, "aé", "x"), edit(1, 3, "é", "z")])
                .unwrap_err()
                .message
                .contains("non-overlapping")
        );
        assert!(
            resolve_span_replacements("a", &[edit(1, 1, "", &"x".repeat(MAX_FILE_BYTES))])
                .unwrap_err()
                .message
                .contains("file size limit")
        );
    }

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

    #[test]
    fn rename_scanners_preserve_inline_text_before_block_colons() {
        let unit = SeedModuleUnit {
            key: "main.ae".to_owned(),
            role: ProjectUnitRole::Main,
            source: concat!(
                "world app\r\n",
                "weave main [] -> Whole:\r\n",
                "  choose same \"café call lib.probe\" \"café call lib.probe\":\r\n",
                "    bind item <- make lib.card 7\r\n",
                "    yield call lib.probe\r\n",
                "  while same \"make lib.card:\" \"make lib.card:\":\r\n",
                "    yield 1\r\n",
                "  yield 0\r\n",
            )
            .to_owned(),
        };
        let aliases = BTreeSet::from(["lib"]);
        for (edits, name, kind) in [
            (spans(&unit, "lib.ae", "probe", &aliases), "probe", "call"),
            (
                record_spans(&unit, "lib.ae", "card", &aliases),
                "card",
                "make",
            ),
        ] {
            let edits = edits.expect("valid block delimiter is outside the quoted expression");
            assert_eq!(edits.len(), 1);
            let edit = &edits[0];
            assert_eq!(edit.kind, kind);
            assert_eq!(&unit.source[edit.start_byte..edit.end_byte], name);
            assert!(unit.source[..edit.start_byte].ends_with(&format!("{kind} lib.")));
        }
        let invalid = SeedModuleUnit {
            source: "  speak \"test\":\n".to_owned(),
            ..unit
        };
        assert!(spans(&invalid, "lib.ae", "probe", &aliases).is_err());
        assert!(record_spans(&invalid, "lib.ae", "card", &aliases).is_err());
    }

    #[test]
    fn rename_covers_test_only_imports_and_pins_compiled_test_entries() {
        let unique = format!(
            "aether-rename-test-entry-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        );
        let root = std::env::temp_dir().join(unique);
        std::fs::create_dir(&root).unwrap();
        let project = root.join("aether.project.json");
        let units = [
            ("entry.ae", "main", "world entry\n\nweave main [] -> Whole:\n  yield 0\n"),
            ("exports.ae", "lib", "world utility\n\nexport weave check_legacy [] -> Whole:\n  yield 9\n"),
            ("test.ae", "test", "world regression\n\nimport unit \"exports.ae\" as util\n\nweave main [] -> Whole:\n  speak \"util.check_legacy must remain Text\"\n  yield call util.check_legacy\n"),
        ];
        let manifest = json!({
            "schema": "aether.project/v1",
            "name": "rename_test_entry",
            "version": "0.1.0",
            "units": units.map(|(path, role, _)| json!({"path": path, "role": role})),
        });
        std::fs::write(&project, manifest.to_string()).unwrap();
        for (path, _, source) in units {
            std::fs::write(root.join(path), source).unwrap();
        }
        let args = ("exports.ae", "check_legacy", "inspect_value");
        let plan = plan_project_weave_rename(&project, args.0, args.1, args.2, None).unwrap();
        assert_eq!(plan["test_entries"].as_array().unwrap().len(), 1);
        assert_eq!(plan["test_entries"][0]["unit"], "test.ae");
        assert_ne!(
            plan["test_entries"][0]["baseline_aeth_sha256"],
            plan["test_entries"][0]["candidate_aeth_sha256"]
        );
        // The only renamed weave is reachable from the test; main is untouched.
        assert_eq!(plan["baseline_aeth_sha256"], plan["candidate_aeth_sha256"]);
        let plan_digest = plan["plan_sha256"].as_str().unwrap();
        let candidate =
            prepare_project_weave_rename_candidate(&project, args.0, args.1, args.2, plan_digest)
                .unwrap();
        let bundle: Value = serde_json::from_str(&candidate.bundle).unwrap();
        assert_eq!(bundle["manifest"], manifest.to_string());
        assert_eq!(
            bundle["test_entries"][0]["candidate_aeth_sha256"],
            plan["test_entries"][0]["candidate_aeth_sha256"]
        );
        let test_source = bundle["files"]
            .as_array()
            .unwrap()
            .iter()
            .find(|row| row["unit"] == "test.ae")
            .unwrap()["source"]
            .as_str()
            .unwrap();
        assert!(test_source.contains("yield call util.inspect_value"));
        assert!(test_source.contains("\"util.check_legacy must remain Text\""));
        assert_eq!(
            std::fs::read_to_string(root.join("test.ae")).unwrap(),
            units[2].2
        );
        let document = parse_project_document(&manifest.to_string()).unwrap();
        let original = super::super::compile_project_entry(&root, &document, "test.ae").unwrap();
        assert_eq!(
            plan["test_entries"][0]["baseline_aeth_sha256"],
            sha256_hex(&original)
        );
        assert_eq!(crate::run_bytecode(&original).unwrap().exit_code, 9);

        // A test-unit source revision invalidates a candidate plan, even with unchanged main.
        std::fs::write(root.join("test.ae"), format!("{}\n", units[2].2)).unwrap();
        let err = plan_project_weave_rename(&project, args.0, args.1, args.2, Some(plan_digest))
            .unwrap_err();
        assert!(err.message.contains("stale rename plan"));
        let _ = std::fs::remove_dir_all(&root);
    }

    #[test]
    fn rename_weave_refuses_collision_with_record_in_same_unit() {
        let unique = format!(
            "aether-rename-record-{}",
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        );
        let root = std::env::temp_dir().join(unique);
        std::fs::create_dir_all(root.join("src")).unwrap();
        std::fs::create_dir_all(root.join("lib")).unwrap();
        let project = root.join("aether.project.json");
        std::fs::write(
            &project,
            "{\n  \"schema\": \"aether.project/v1\",\n  \"name\": \"rename_record\",\n  \"version\": \"0.1.0\",\n  \"units\": [\n    { \"path\": \"src/main.ae\", \"role\": \"main\" },\n    { \"path\": \"lib/cards.ae\", \"role\": \"lib\" }\n  ]\n}",
        )
        .unwrap();
        std::fs::write(
            root.join("lib/cards.ae"),
            "world cards\n\nrecord card [score: Whole]\n\nexport weave helper [] -> Whole:\n  bind c <- make card 42\n  yield field borrow c score\n",
        )
        .unwrap();
        std::fs::write(
            root.join("src/main.ae"),
            "world app\n\nimport unit \"lib/cards.ae\" as cards\n\nweave main [] -> Whole:\n  yield call cards.helper\n",
        )
        .unwrap();

        let err = plan_project_weave_rename(&project, "lib/cards.ae", "helper", "card", None)
            .expect_err("weave rename must not collide with existing record in same unit");
        assert_eq!(err.code, "AE-RENAME-001", "{err}");
        assert!(err.message.contains("name collision"), "{err}");
        let _ = std::fs::remove_dir_all(&root);
    }

    #[test]
    fn record_spans_select_only_exact_decl_types_and_make_in_utf8_crlf() {
        let entry_unit = SeedModuleUnit {
            key: "src/main.ae".to_owned(),
            role: ProjectUnitRole::Main,
            source: concat!(
                "world app\r\n",
                "import unit \"lib/view.ae\" as codec\r\n",
                "record card [tag: Text]\r\n",
                "weave inspect [borrow v: codec.card, extra: codec.card_v2] -> codec.card:\r\n",
                "  bind label <- \"café make codec.card 1\"\r\n",
                "  bind other <- make decoy.card 1\r\n",
                "  bind local <- make card \"keep\"\r\n",
                "  bind v2 <- make codec.card_v2 2\r\n",
                "  yield make codec.card \"é\" 1\r\n",
            )
            .to_owned(),
        };
        let consumer_edits = record_spans(
            &entry_unit,
            "lib/view.ae",
            "card",
            &BTreeSet::from(["codec"]),
        )
        .unwrap();
        assert_eq!(consumer_edits.len(), 3);
        assert_eq!(consumer_edits[0].kind, "type");
        assert_eq!(consumer_edits[1].kind, "type");
        assert_eq!(consumer_edits[2].kind, "make");
        for edit in &consumer_edits {
            assert_eq!(&entry_unit.source[edit.start_byte..edit.end_byte], "card");
        }

        let library = SeedModuleUnit {
            key: "lib/view.ae".to_owned(),
            role: ProjectUnitRole::Lib,
            source: concat!(
                "world view\r\n",
                "export record card [café: Text, n: Whole]\r\n",
                "export weave make_card [borrow c: card] -> card:\r\n",
                "  bind t <- \"make card 0\"\r\n",
                "  yield make card borrow t 1\r\n",
            )
            .to_owned(),
        };
        let lib_edits = record_spans(&library, "lib/view.ae", "card", &BTreeSet::new()).unwrap();
        assert_eq!(lib_edits.len(), 4);
        assert_eq!(lib_edits[0].kind, "declaration");
        assert_eq!(lib_edits[1].kind, "type");
        assert_eq!(lib_edits[2].kind, "type");
        assert_eq!(lib_edits[3].kind, "make");
        for edit in &lib_edits {
            assert_eq!(&library.source[edit.start_byte..edit.end_byte], "card");
        }
    }

    #[test]
    fn rename_record_plan_and_candidate_work_on_gate_drill_console() {
        let project =
            Path::new(env!("CARGO_MANIFEST_DIR")).join("../../gate-drill-console.project.json");
        let plan = plan_project_record_rename(
            &project,
            "showcases/gate_drill/view.ae",
            "drill_view",
            "hud_view",
            None,
        )
        .expect("record rename plan on gate drill console");
        assert_eq!(plan["schema"], "aether.project-record-rename-plan/v1");
        let plan_sha = plan["plan_sha256"].as_str().expect("plan digest");
        assert_eq!(
            plan_project_record_rename(
                &project,
                "showcases/gate_drill/view.ae",
                "drill_view",
                "hud_view",
                Some(plan_sha),
            )
            .expect("pinned record rename plan revalidates")["plan_sha256"],
            plan_sha
        );
        let candidate = prepare_project_record_rename_candidate(
            &project,
            "showcases/gate_drill/view.ae",
            "drill_view",
            "hud_view",
            plan_sha,
        )
        .expect("record rename candidate");
        let bundle: Value = serde_json::from_str(candidate.bundle()).expect("bundle json");
        assert_eq!(
            bundle["schema"],
            "aether.project-record-rename-candidate/v1"
        );
        assert_eq!(bundle["plan_sha256"], plan_sha);

        let collision = plan_project_record_rename(
            &project,
            "showcases/gate_drill/view.ae",
            "drill_view",
            "decode_view",
            None,
        )
        .expect_err("colliding with existing weave must fail");
        assert_eq!(collision.code, "AE-RENAME-001");

        let stale = prepare_project_record_rename_candidate(
            &project,
            "showcases/gate_drill/view.ae",
            "drill_view",
            "hud_view",
            &"0".repeat(64),
        )
        .map(|_| ())
        .expect_err("stale plan digest must fail");
        assert_eq!(stale.code, "AE-RENAME-001");
    }
}
