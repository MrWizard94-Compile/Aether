//! Bounded inspection of one authored, project-resolved tail call.
use super::rename::{closed_modules, load_snapshot};
use super::{encode_seed_module_catalog, mangle_weave, module_error};
use crate::project::ProjectError;
use crate::{
    compile_product_seed_modules, decode_instruction, parse_artifact, sha256_hex,
    tokenize_fragment, validate_name, verify_bytecode, Effect, Instruction, ParameterMode, Span,
    ValueType,
};
use serde_json::json;
use std::path::Path;

fn refusal(message: impl Into<String>) -> ProjectError {
    module_error("AE-PROJ-INSPECT-001", message)
}

fn restricted_name(name: &str, label: &str) -> Result<(), ProjectError> {
    if name.len() > 128 {
        return Err(refusal("name exceeds inspection limit"));
    }
    validate_name(name, Span::new(1, 1), label, false).map_err(|error| refusal(error.to_string()))
}

fn physical_main_statement(source: &str, line: usize) -> Result<&str, ProjectError> {
    if line == 0 {
        return Err(refusal("source lines are one-based"));
    }
    let mut in_main = false;
    for (index, physical) in source.lines().enumerate() {
        if !physical.is_empty() && !physical.starts_with(' ') && !physical.starts_with('#') {
            in_main = physical.starts_with("weave main ");
        }
        if index + 1 == line {
            if !in_main || !physical.starts_with(' ') || physical.len() > 1024 {
                return Err(refusal(
                    "select a bounded body line in the ordinary main weave",
                ));
            }
            return Ok(physical);
        }
    }
    Err(refusal("selected source line does not exist"))
}

fn exported_whole_parameters(source: &str, target: &str) -> Result<Vec<String>, ProjectError> {
    let prefix = format!("export weave {target} [");
    let header = source
        .lines()
        .find_map(|line| line.strip_prefix(&prefix))
        .ok_or_else(|| refusal("callee header is outside the supported signature shape"))?;
    let (parameters, result) = header
        .split_once(']')
        .ok_or_else(|| refusal("callee parameter list is not closed"))?;
    if result.trim() != "-> Whole:" {
        return Err(refusal("callee must return total Whole"));
    }
    if parameters.trim().is_empty() {
        return Ok(Vec::new());
    }
    parameters
        .split(',')
        .map(|parameter| {
            let (name, kind) = parameter
                .trim()
                .split_once(": ")
                .ok_or_else(|| refusal("callee requires named Whole parameters"))?;
            if kind != "Whole" {
                return Err(refusal("callee requires named Whole parameters"));
            }
            restricted_name(name, "parameter name")?;
            Ok(name.to_owned())
        })
        .collect()
}

/// Resolve one direct imported Whole tail call in a closed project's main.
/// It will not resolve ambiguous compiled edges, execute code, or create edits.
pub fn inspect_project_call(project: &Path, selected_line: usize) -> Result<String, ProjectError> {
    let (entry, snapshot, _) =
        load_snapshot(project, true).map_err(|error| refusal(error.to_string()))?;
    let modules =
        closed_modules(&entry, &snapshot.units).map_err(|error| refusal(error.to_string()))?;
    let unit = snapshot
        .units
        .iter()
        .find(|unit| unit.key == entry)
        .ok_or_else(|| refusal("project main unit missing from snapshot"))?;
    let physical = physical_main_statement(&unit.source, selected_line)?;
    let parts = tokenize_fragment(
        physical.trim_start_matches(' '),
        Span::new(selected_line, 1),
    )
    .map_err(|error| refusal(error.to_string()))?;
    let [verb, call, qualified, arguments @ ..] = parts.as_slice() else {
        return Err(refusal(
            "expected yield call alias.member on the selected line",
        ));
    };
    if verb != "yield" || call != "call" || arguments.len() > 16 {
        return Err(refusal("expected one bounded yield call alias.member"));
    }
    let (alias, member) = qualified
        .split_once('.')
        .ok_or_else(|| refusal("expected a qualified imported callee"))?;
    restricted_name(alias, "import alias")?;
    restricted_name(member, "callee")?;
    for argument in arguments {
        restricted_name(argument, "named argument")?;
    }
    let resolved = modules[&entry]
        .imports
        .iter()
        .find(|item| item.alias == alias)
        .ok_or_else(|| refusal("callee alias is not imported by the main unit"))?;
    let library = modules
        .get(&resolved.path)
        .ok_or_else(|| refusal("callee library missing from the closed project"))?;
    if library.weaves.get(member) != Some(&true) {
        return Err(refusal("callee must be a directly imported exported weave"));
    }
    let target = snapshot
        .units
        .iter()
        .find(|unit| unit.key == resolved.path)
        .ok_or_else(|| refusal("callee source missing from snapshot"))?;
    let exported = exported_whole_parameters(&target.source, member)?;
    let catalog = encode_seed_module_catalog(&entry, &[], &snapshot.units)
        .map_err(|error| refusal(error.to_string()))?;
    let bytes =
        compile_product_seed_modules(&catalog).map_err(|error| refusal(error.to_string()))?;
    verify_bytecode(&bytes).map_err(|error| refusal(error.to_string()))?;
    let artifact = parse_artifact(&bytes).map_err(|error| refusal(error.to_string()))?;
    let caller = artifact
        .functions
        .iter()
        .find(|f| f.name == "main")
        .ok_or_else(|| refusal("verified project has no ordinary main"))?;
    let compiled_name = mangle_weave(&resolved.path, member);
    let (target_id, compiled) = artifact
        .functions
        .iter()
        .enumerate()
        .find(|(_, f)| f.name == compiled_name)
        .ok_or_else(|| refusal("resolved export is missing from verified artifact"))?;
    if compiled.is_host()
        || compiled.is_task()
        || compiled.effect != Effect::Total
        || compiled.result != ValueType::Whole
        || compiled.parameters.len() != arguments.len()
        || exported.len() != arguments.len()
        || compiled
            .parameters
            .iter()
            .any(|p| *p != (ValueType::Whole, ParameterMode::Own))
    {
        return Err(refusal(
            "callee and authored arguments must match a total Whole signature",
        ));
    }
    let mut position = 0;
    let mut count = 0usize;
    while position < caller.code.len() {
        let decoded = decode_instruction(&caller.code, &mut position, artifact.version)
            .map_err(|error| refusal(error.to_string()))?;
        if matches!(decoded.instruction, Instruction::Call { function, .. } if function == target_id)
        {
            count += 1;
        }
    }
    if count != 1 {
        return Err(refusal(
            "callee must have exactly one verified static call from main",
        ));
    }
    snapshot
        .recheck(project)
        .map_err(|error| refusal(error.to_string()))?;
    let positions: Vec<_> = arguments
        .iter()
        .zip(&exported)
        .enumerate()
        .map(|(i, (argument, parameter))| {
            json!({
                "position": i+1, "argument": argument, "parameter": parameter, "type": "Whole",
            })
        })
        .collect();
    // The report binds all loaded sources without exposing unrelated unit paths.
    let snapshot_pins: Vec<_> = snapshot
        .units
        .iter()
        .map(|unit| json!([unit.key, sha256_hex(unit.source.as_bytes())]))
        .collect();
    let manifest_sha256 = sha256_hex(&snapshot.manifest);
    let snapshot_sha256 = sha256_hex(
        json!([manifest_sha256, snapshot_pins])
            .to_string()
            .as_bytes(),
    );
    let report = json!({
        "schema": "aether.project-call-inspection/v1",
        "manifestSha256": manifest_sha256, "snapshotSha256": snapshot_sha256,
        "caller": {"unit": entry, "weave": "main", "line": selected_line, "sourceSha256": sha256_hex(unit.source.as_bytes())},
        "callee": {"unit": resolved.path, "export": member, "alias": alias, "sourceSha256": sha256_hex(target.source.as_bytes()), "returnType": "Whole"},
        "artifactSha256": sha256_hex(&bytes), "verifiedStaticCallsFromMain": count,
        "arguments": positions,
    }).to_string();
    if report.len() > 4096 {
        return Err(refusal("report exceeds inspection byte limit"));
    }
    Ok(report)
}
