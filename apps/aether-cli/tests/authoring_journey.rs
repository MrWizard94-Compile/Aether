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

#[test]
fn project_call_inspection_resolves_real_arguments_and_refuses_ambiguity() {
    const MANIFEST: &str = include_str!("../../../arena-inventory.project.json");
    const MAIN: &str = include_str!("../../../showcases/arena_inventory/main.ae");
    const STOCK: &str = include_str!("../../../showcases/arena_inventory/stock.ae");
    let scratch = Scratch::create();
    let dir = &scratch.0;
    let main = dir.join("showcases/arena_inventory/main.ae");
    let stock = dir.join("showcases/arena_inventory/stock.ae");
    fs::create_dir_all(main.parent().unwrap()).unwrap();
    fs::write(dir.join("project.json"), MANIFEST).unwrap();
    fs::write(&main, MAIN).unwrap();
    fs::write(&stock, STOCK).unwrap();
    let source_line = MAIN
        .lines()
        .position(|line| line.trim() == "yield call stock.total left right")
        .unwrap()
        + 1;
    let line = source_line.to_string();
    let inspect = |line| {
        cli(
            dir,
            &["project", "inspect-call", "project.json", "--line", line],
        )
    };
    let info: Value = serde_json::from_str(&success(inspect(&line))).unwrap();
    assert_eq!(info["schema"], "aether.project-call-inspection/v1");
    assert_eq!(info["callee"]["alias"], "stock");
    assert_eq!(info["callee"]["unit"], "showcases/arena_inventory/stock.ae");
    assert_eq!(info["callee"]["export"], "total");
    assert_eq!(info["caller"]["line"], source_line);
    assert_eq!(info["verifiedStaticCallsFromMain"], 1);
    assert_eq!(
        info["arguments"],
        json!([
            {"position":1,"argument":"left","parameter":"left","type":"Whole"},
            {"position":2,"argument":"right","parameter":"right","type":"Whole"}
        ])
    );
    success(cli(
        dir,
        &[
            "project",
            "build",
            "project.json",
            "--output",
            "normal.aeth",
        ],
    ));
    assert_eq!(
        info["artifactSha256"],
        aether_core::sha256_hex(&fs::read(dir.join("normal.aeth")).unwrap())
    );
    assert_eq!(fs::read_to_string(&main).unwrap(), MAIN);
    assert_eq!(fs::read_to_string(&stock).unwrap(), STOCK);
    for invalid in ["0", "1", "3", "999"] {
        let failure = inspect(invalid);
        assert!(!failure.status.success());
        assert!(failure.stdout.is_empty());
        assert!(String::from_utf8_lossy(&failure.stderr).contains("AE-PROJ-INSPECT-001"));
    }
    let swapped = MAIN
        .replace(
            "yield call stock.total left right",
            "yield call stock.total right left",
        )
        .replace('\n', "\r\n");
    fs::write(&main, &swapped).unwrap();
    let reversal: Value = serde_json::from_str(&success(inspect(&line))).unwrap();
    assert_eq!(reversal["arguments"][0]["argument"], "right");
    assert_eq!(reversal["arguments"][0]["parameter"], "left");
    assert_eq!(reversal["arguments"][1]["argument"], "left");
    assert_eq!(reversal["arguments"][1]["parameter"], "right");
    assert_eq!(
        reversal["caller"]["sourceSha256"],
        aether_core::sha256_hex(swapped.as_bytes())
    );
    assert_ne!(info["artifactSha256"], reversal["artifactSha256"]);
    assert_ne!(info["snapshotSha256"], reversal["snapshotSha256"]);

    let twice = concat!(
        "world app\n\n",
        "import unit \"showcases/arena_inventory/stock.ae\" as stock\n\n",
        "weave main [] -> Whole:\n  bind left <- 4\n  bind right <- 8\n",
        "  bind saved <- call stock.total left right\n  yield call stock.total saved right\n"
    );
    fs::write(&main, twice).unwrap();
    let failure = inspect("9");
    assert!(!failure.status.success());
    assert!(failure.stdout.is_empty());
    assert!(String::from_utf8_lossy(&failure.stderr).contains("exactly one verified static call"));

    fs::write(&main, MAIN).unwrap();
    success(cli(dir, &["project", "lock", "project.json", "--write"]));
    fs::write(&stock, format!("{STOCK}\n")).unwrap();
    let failure = inspect(&line);
    assert!(!failure.status.success());
    assert!(failure.stdout.is_empty());
    assert!(String::from_utf8_lossy(&failure.stderr).contains("stale project lock"));
}

#[test]
fn project_call_inspection_reports_bound_borrow_and_literal_without_execution() {
    const MANIFEST: &str = include_str!("../../../stdlib/level-adjustment.project.json");
    const MAIN: &str = include_str!("../../../stdlib/level-adjustment.ae");
    const TEXT: &str = include_str!("../../../stdlib/text.ae");
    const WHOLE: &str = include_str!("../../../stdlib/whole.ae");
    let scratch = Scratch::create();
    let dir = &scratch.0;
    let main = dir.join("level-adjustment.ae");
    fs::write(dir.join("project.json"), MANIFEST).unwrap();
    fs::write(&main, MAIN).unwrap();
    fs::write(dir.join("text.ae"), TEXT).unwrap();
    fs::write(dir.join("whole.ae"), WHOLE).unwrap();
    let statement = "bind adjustment <- call tx.parse_ascii_integer_or borrow value 99";
    let line = (MAIN.lines().position(|s| s.trim() == statement).unwrap() + 1).to_string();
    let inspect = || {
        cli(
            dir,
            &["project", "inspect-call", "project.json", "--line", &line],
        )
    };
    // No adjustment.txt is created. A host input read would not have succeeded.
    let info: Value = serde_json::from_str(&success(inspect())).unwrap();
    assert_eq!(info["schema"], "aether.project-call-inspection/v2");
    assert_eq!(info["caller"]["statementKind"], "bind");
    assert_eq!(info["caller"]["binding"], "adjustment");
    assert_eq!(info["callee"]["export"], "parse_ascii_integer_or");
    assert_eq!(
        info["arguments"],
        json!([
            {"position":1,"argument":"value","argumentKind":"name","parameter":"value","type":"Text","mode":"borrow"},
            {"position":2,"argument":"99","argumentKind":"literal","parameter":"fallback","type":"Whole","mode":"own"}
        ])
    );
    assert_eq!(info["verifiedStaticCallsFromMain"], 1);
    success(cli(
        dir,
        &[
            "project",
            "build",
            "project.json",
            "--output",
            "normal.aeth",
        ],
    ));
    assert_eq!(
        info["artifactSha256"],
        aether_core::sha256_hex(&fs::read(dir.join("normal.aeth")).unwrap())
    );
    assert!(!dir.join("adjustment.txt").exists());
    assert_eq!(fs::read_to_string(&main).unwrap(), MAIN);
    let changed = MAIN
        .replace(statement, &statement.replace("99", "-99"))
        .replace('\n', "\r\n");
    fs::write(&main, &changed).unwrap();
    let signed: Value = serde_json::from_str(&success(inspect())).unwrap();
    assert_eq!(signed["arguments"][1]["argument"], "-99");
    assert_ne!(info["snapshotSha256"], signed["snapshotSha256"]);
    assert_ne!(info["artifactSha256"], signed["artifactSha256"]);
    for malformed in [
        statement.replace("borrow value", "value"),
        statement.replace("borrow value", "borrow value borrow value"),
        statement.replace("99", "99 100"),
        statement.replace("bind adjustment", "bind mutable adjustment"),
    ] {
        fs::write(&main, MAIN.replace(statement, &malformed)).unwrap();
        let failure = inspect();
        assert!(!failure.status.success(), "{malformed}");
        assert!(failure.stdout.is_empty(), "{malformed}");
        assert!(String::from_utf8_lossy(&failure.stderr).contains("AE-PROJ-INSPECT-001"));
    }
}
