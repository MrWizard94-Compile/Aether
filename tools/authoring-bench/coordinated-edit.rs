fn offset_value(value: i32) -> i32 {
    value + 3
}

fn select(mode: i32) -> i32 {
    let shifted = offset_value(mode);
    shifted
}

fn main() {
    let mode: i32 = std::env::args()
        .nth(1)
        .expect("mode")
        .parse()
        .expect("numeric mode");
    println!("{}", select(mode));
}
