use serde_json::{json, Value};
use std::{
    fs,
    path::{Path, PathBuf},
    process::{Command, Output},
    sync::atomic::{AtomicU64, Ordering},
};

static NEXT: AtomicU64 = AtomicU64::new(0);

struct Scratch(PathBuf);

impl Scratch {
    fn create() -> Self {
        loop {
            let name = format!(
                "aether-authoring-{}-{}",
                std::process::id(),
                NEXT.fetch_add(1, Ordering::Relaxed)
            );
            let path = std::env::temp_dir().join(name);
            match fs::create_dir(&path) {
                Ok(()) => return Self(path),
                Err(error) if error.kind() == std::io::ErrorKind::AlreadyExists => continue,
                Err(error) => panic!("authoring fixture directory: {error}"),
            }
        }
    }
}

impl Drop for Scratch {
    fn drop(&mut self) {
        let _ = fs::remove_dir_all(&self.0);
    }
}

fn cli(cwd: &Path, args: &[&str]) -> Output {
    Command::new(env!("CARGO_BIN_EXE_aether"))
        .current_dir(cwd)
        .args(args)
        .output()
        .expect("run the built Aether CLI")
}

fn success(result: Output) -> String {
    assert!(
        result.status.success(),
        "stdout: {}\nstderr: {}",
        String::from_utf8_lossy(&result.stdout),
        String::from_utf8_lossy(&result.stderr)
    );
    String::from_utf8(result.stdout).expect("CLI output is UTF-8")
}

#[test]
fn agent_inspects_edits_checks_and_runs_without_rewriting_unrelated_code() {
    let owner = Scratch::create();
    let dir = &owner.0;
    let original = concat!(
        "world binary\n\n",
        "weave untouched [] -> Whole:\n  yield 2\n\n",
        "weave main [] -> Whole:\n  bind n <- call untouched\n  yield n\n"
    );
    fs::write(dir.join("input.ae"), original).expect("source fixture");
    let structure: Value = serde_json::from_str(&success(cli(
        dir,
        &["structure", "--bootstrap", "input.ae"],
    )))
    .expect("typed source representation");
    assert_eq!(structure["schema"], "aether.ast/v8");
    let base = structure["canonicalSource"]
        .as_str()
        .expect("canonical source");
    let weaves = structure["program"]["weaves"].as_array().expect("weaves");
    let main = weaves
        .iter()
        .find(|node| node["name"] == "main")
        .expect("main");
    let body = main["body"].as_array().expect("body");
    let statement = body
        .iter()
        .find(|node| node["kind"] == "Yield")
        .expect("yield");
    let edit = json!({
        "protocol": "aether.edit/v8",
        "schema": structure["schema"],
        "baseSource": base,
        "operations": [{
            "op": "replaceStatement",
            "path": statement["id"],
            "statement": {"kind":"Yield","value":{"kind":"Atom","atom":{"kind":"Whole","value":9}}}
        }]
    });
    fs::write(dir.join("edit.json"), edit.to_string()).expect("typed edit");
    success(cli(
        dir,
        &[
            "apply-edit",
            "input.ae",
            "edit.json",
            "--output",
            "edited.ae",
        ],
    ));
    assert_eq!(
        fs::read_to_string(dir.join("edited.ae")).expect("edited source"),
        original.replace("  yield n\n", "  yield 9\n")
    );
    assert_eq!(
        fs::read_to_string(dir.join("input.ae")).expect("original"),
        original
    );
    success(cli(dir, &["check", "edited.ae"]));
    for artifact in ["one.aeth", "two.aeth"] {
        success(cli(dir, &["compile", "edited.ae", "--output", artifact]));
    }
    assert_eq!(
        fs::read(dir.join("one.aeth")).expect("first artifact"),
        fs::read(dir.join("two.aeth")).expect("repeat artifact")
    );
    let runs = success(cli(dir, &["run", "one.aeth"]));
    assert!(runs.contains("exited with 9"), "{runs}");

    fs::write(dir.join("accepted.ae"), "already accepted\n").expect("retained destination");
    let refused = cli(
        dir,
        &[
            "apply-edit",
            "edited.ae",
            "edit.json",
            "--output",
            "accepted.ae",
        ],
    );
    assert!(!refused.status.success(), "a stale edit must be refused");
    let diagnostic = String::from_utf8_lossy(&refused.stderr);
    assert!(diagnostic.contains("AE-EDIT-003"), "{diagnostic}");
    assert_eq!(
        fs::read_to_string(dir.join("accepted.ae")).expect("retained destination"),
        "already accepted\n"
    );
}
