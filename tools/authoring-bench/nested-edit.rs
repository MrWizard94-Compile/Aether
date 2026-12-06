fn select(mode: i32) -> i32 {
    let mut value = 3;
    if mode == 0 {
        value = 1;
    } else if mode == 1 {
        value = 1;
    }
    value
}

fn main() {
    let mode: i32 = std::env::args()
        .nth(1)
        .expect("mode")
        .parse()
        .expect("numeric mode");
    println!("{}", select(mode));
}
