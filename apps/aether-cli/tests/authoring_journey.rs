use serde_json::{json, Value};
use std::{
    fs,
    io::{BufRead, BufReader, Write},
    path::{Path, PathBuf},
    process::{Child, ChildStdout, Command, Output, Stdio},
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

fn begin_rename_review(dir: &Path, output: &str) -> (Child, BufReader<ChildStdout>, Value) {
    let mut child = Command::new(env!("CARGO_BIN_EXE_aether"))
        .current_dir(dir)
        .args([
            "project",
            "rename-review",
            "project.json",
            "library.ae",
            "score",
            "total",
            "--output-new",
            output,
        ])
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .unwrap();
    let mut reader = BufReader::new(child.stdout.take().unwrap());
    let mut line = String::new();
    assert_ne!(reader.read_line(&mut line).unwrap(), 0);
    (child, reader, serde_json::from_str(&line).unwrap())
}

fn finish_rename_review(
    mut child: Child,
    reader: BufReader<ChildStdout>,
    approval: &[u8],
) -> Output {
    let mut input = child.stdin.take().unwrap();
    input.write_all(approval).unwrap();
    drop(input);
    drop(reader);
    child.wait_with_output().unwrap()
}

#[test]
fn reviewed_rename_reuses_the_plan_and_fails_closed() {
    let scratch = Scratch::create();
    let dir = &scratch.0;
    let manifest = json!({
        "schema": "aether.project/v1", "name": "review", "version": "0.1.0",
        "units": [
            {"path":"main.ae","role":"main"},
            {"path":"library.ae","role":"lib"},
            {"path":"test.ae","role":"test"}
        ]
    })
    .to_string();
    let library = "world score_lib\n\nexport weave score [] -> Whole:\n  yield 0\n";
    let caller = "world caller\n\nimport unit \"library.ae\" as library\n\nweave main [] -> Whole:\n  yield call library.score\n";
    fs::write(dir.join("project.json"), &manifest).unwrap();
    fs::write(dir.join("main.ae"), caller).unwrap();
    fs::write(dir.join("test.ae"), caller).unwrap();
    fs::write(dir.join("library.ae"), library).unwrap();

    let (child, reader, plan) = begin_rename_review(dir, "reviewed.json");
    assert!(!dir.join("reviewed.json").exists());
    let digest = plan["plan_sha256"].as_str().unwrap();
    let approval = format!("{digest}\r\n");
    success(finish_rename_review(child, reader, approval.as_bytes()));
    success(cli(
        dir,
        &[
            "project",
            "rename-candidate",
            "project.json",
            "library.ae",
            "score",
            "total",
            "--expect-plan-sha256",
            digest,
            "--output-new",
            "legacy.json",
        ],
    ));
    assert_eq!(
        fs::read(dir.join("reviewed.json")).unwrap(),
        fs::read(dir.join("legacy.json")).unwrap()
    );
    let bundle: Value =
        serde_json::from_slice(&fs::read(dir.join("reviewed.json")).unwrap()).unwrap();
    assert_eq!(bundle["test_entries"][0]["unit"], "test.ae");
    assert!(bundle["files"]
        .as_array()
        .unwrap()
        .iter()
        .any(|file| file["unit"] == "test.ae"
            && file["source"]
                .as_str()
                .unwrap()
                .contains("call library.total")));

    let refused = [
        (
            "wrong",
            format!("{}\n", "0".repeat(64)),
            "stale rename plan",
        ),
        ("eof", digest.to_owned(), "digest line terminated by LF"),
        (
            "wide",
            format!("{}\n", "a".repeat(67)),
            "digest line terminated by LF",
        ),
    ];
    for (label, line, message) in refused {
        let file = format!("{label}.json");
        let (child, reader, _) = begin_rename_review(dir, &file);
        let result = finish_rename_review(child, reader, line.as_bytes());
        assert!(!result.status.success());
        assert!(String::from_utf8_lossy(&result.stderr).contains(message));
        assert!(!dir.join(file).exists());
    }

    let (child, reader, plan) = begin_rename_review(dir, "stale.json");
    let changed = format!("{caller}\n");
    fs::write(dir.join("test.ae"), &changed).unwrap();
    let approval = format!("{}\n", plan["plan_sha256"].as_str().unwrap());
    let result = finish_rename_review(child, reader, approval.as_bytes());
    assert!(!result.status.success());
    assert!(String::from_utf8_lossy(&result.stderr).contains("stale unit test.ae"));
    assert!(!dir.join("stale.json").exists());
    assert_eq!(fs::read_to_string(dir.join("test.ae")).unwrap(), changed);
    fs::write(dir.join("test.ae"), caller).unwrap();

    let (child, reader, plan) = begin_rename_review(dir, "occupied.json");
    fs::write(dir.join("occupied.json"), "sentinel").unwrap();
    let approval = format!("{}\n", plan["plan_sha256"].as_str().unwrap());
    let result = finish_rename_review(child, reader, approval.as_bytes());
    assert!(!result.status.success());
    assert_eq!(
        fs::read_to_string(dir.join("occupied.json")).unwrap(),
        "sentinel"
    );
    assert_eq!(fs::read_to_string(dir.join("library.ae")).unwrap(), library);
    assert_eq!(fs::read_to_string(dir.join("main.ae")).unwrap(), caller);
    assert_eq!(
        fs::read_to_string(dir.join("project.json")).unwrap(),
        manifest
    );
}
