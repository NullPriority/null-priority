const ALL: u8 = 0b1_1111;

pub fn is_missing_a_color<'a>(colors: impl IntoIterator<Item = &'a str>) -> bool {
    let present = colors.into_iter().fold(0u8, |mask, color| {
        mask | match color {
            "W" => 1,
            "U" => 2,
            "B" => 4,
            "R" => 8,
            "G" => 16,
            _ => 0,
        }
    });
    present != ALL
}
