//! A catalog build must reject atom expressions with unconsumed terms
//! instead of emitting bytecode for a different program.

use aether_core::{compile_product_multi_unit, run_bytecode, ProjectUnitRole};

fn catalog(expression: &str) -> Result<Vec<u8>, aether_core::ProjectError> {
    let main = format!(
        "world app\n\nimport unit \"lib/math.ae\" as math\n\nweave main [] -> Whole:\n  bind mutable used <- call math.six\n  revise used <- {expression}\n  yield used\n"
    );
    let helper = "world math\n\nexport weave six [] -> Whole:\n  yield 6\n";
    compile_product_multi_unit(
        &[
            ("main.ae".into(), main, ProjectUnitRole::Main),
            ("lib/math.ae".into(), helper.into(), ProjectUnitRole::Lib),
        ],
        "main.ae",
    )
}

#[test]
fn catalog_refuses_unconsumed_atom_terms() {
    for expression in ["used - 2", "used nonsense 2", "4 extra"] {
        let result = catalog(expression);
        let error = result.expect_err("malformed source must not produce an artifact");
        let text = error.to_string();
        assert!(text.contains("AE-SEED-019"), "{expression}: {text}");
        assert!(text.contains("unexpected trailing terms"), "{text}");
    }
}

#[test]
fn catalog_keeps_valid_atom_and_prefix_behavior() {
    for (expression, expected) in [("used", 6), ("4", 4), ("difference used 2", 4)] {
        let code = catalog(expression).expect("valid catalog");
        assert_eq!(
            run_bytecode(&code).expect("valid artifact").exit_code,
            expected
        );
    }
}
