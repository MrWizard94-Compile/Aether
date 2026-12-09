//! Bounded inspection of one authored, project-resolved call.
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

struct SignatureParameter {
    name: String,
    kind: ValueType,
    mode: ParameterMode,
}

fn exported_whole_parameters(
    source: &str,
    target: &str,
) -> Result<Vec<SignatureParameter>, ProjectError> {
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
            let (name, kind, mode) = match (name.strip_prefix("borrow "), kind) {
                (None, "Whole") => (name, ValueType::Whole, ParameterMode::Own),
                (Some(name), "Text") => (name, ValueType::Text, ParameterMode::Borrow),
                _ => return Err(refusal("unsupported parameter type or mode")),
            };
            restricted_name(name, "parameter name")?;
            Ok(SignatureParameter {
                name: name.to_owned(),
                kind,
                mode,
            })
        })
        .collect()
}

fn argument_positions(
    arguments: &[String],
    exported: &[SignatureParameter],
    bound: bool,
) -> Result<Vec<serde_json::Value>, ProjectError> {
    let mut tokens = arguments.iter().map(String::as_str);
    let mut positions = Vec::with_capacity(exported.len());
    for (i, parameter) in exported.iter().enumerate() {
        let token = tokens.next().ok_or_else(|| refusal("missing argument"))?;
        let (argument, spelling, value_type, mode) = match (parameter.kind, parameter.mode) {
            (ValueType::Whole, ParameterMode::Own) => {
                let spelling = if bound && token.parse::<i64>().is_ok() {
                    "literal"
                } else {
                    restricted_name(token, "named argument")?;
                    "name"
                };
                (token, spelling, "Whole", "own")
            }
            (ValueType::Text, ParameterMode::Borrow) if bound && token == "borrow" => {
                let name = tokens
                    .next()
                    .ok_or_else(|| refusal("missing borrowed argument"))?;
                restricted_name(name, "borrowed argument")?;
                (name, "name", "Text", "borrow")
            }
            _ => return Err(refusal("unsupported authored argument form")),
        };
        let mut row = json!({
            "position": i+1, "argument": argument, "parameter": parameter.name,
            "type": value_type,
        });
        if bound {
            row["argumentKind"] = json!(spelling);
            row["mode"] = json!(mode);
        }
        positions.push(row);
    }
    if tokens.next().is_some() {
        return Err(refusal("unexpected argument tokens"));
    }
    Ok(positions)
}

/// Resolve one direct imported Whole-returning call in a closed project's main.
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
    let (binding, qualified, arguments) = match parts.as_slice() {
        [verb, call, qualified, arguments @ ..] if verb == "yield" && call == "call" => {
            (None, qualified, arguments)
        }
        [verb, binding, arrow, call, qualified, arguments @ ..]
            if verb == "bind" && arrow == "<-" && call == "call" =>
        {
            restricted_name(binding, "destination binding")?;
            (Some(binding), qualified, arguments)
        }
        _ => return Err(refusal("expected a direct yield or bind call alias.member")),
    };
    if arguments.len() > 32 {
        return Err(refusal("call exceeds inspection argument token limit"));
    }
    let (alias, member) = qualified
        .split_once('.')
        .ok_or_else(|| refusal("expected a qualified imported callee"))?;
    restricted_name(alias, "import alias")?;
    restricted_name(member, "callee")?;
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
    if exported.len() > 16 {
        return Err(refusal("callee exceeds inspection parameter limit"));
    }
    let positions = argument_positions(arguments, &exported, binding.is_some())?;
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
        || compiled.parameters.len() != exported.len()
        || !compiled
            .parameters
            .iter()
            .zip(&exported)
            .all(|(compiled, authored)| *compiled == (authored.kind, authored.mode))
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
    let mut report = json!({
        "schema": "aether.project-call-inspection/v1",
        "manifestSha256": manifest_sha256, "snapshotSha256": snapshot_sha256,
        "caller": {"unit": entry, "weave": "main", "line": selected_line, "sourceSha256": sha256_hex(unit.source.as_bytes())},
        "callee": {"unit": resolved.path, "export": member, "alias": alias, "sourceSha256": sha256_hex(target.source.as_bytes()), "returnType": "Whole"},
        "artifactSha256": sha256_hex(&bytes), "verifiedStaticCallsFromMain": count,
        "arguments": positions,
    });
    if let Some(binding) = binding {
        report["schema"] = json!("aether.project-call-inspection/v2");
        report["caller"]["statementKind"] = json!("bind");
        report["caller"]["binding"] = json!(binding);
    }
    let report = report.to_string();
    if report.len() > 4096 {
        return Err(refusal("report exceeds inspection byte limit"));
    }
    Ok(report)
}
