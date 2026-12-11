//! 位流游程计数。
//!
//! 位流按 64 位字小端存放：第 `i` 位位于第 `i / 64` 个字的第 `i % 64` 位（低位在前）。
//! 只处理前 `nbits` 位，最后一个字里超出的高位属于填充，不参与任何统计。

/// 前 `nbits` 位需要多少个 64 位字。
pub fn bit_words(nbits: usize) -> usize {
    let _ = nbits;
    todo!()
}

/// 返回 (游程段数, 置位总数, 最长连续置位段长度)。
///
/// 游程段数指把位流切成「连续相同位」的极大段之后的段数，`nbits` 为 0 时取 0。
/// 字长不足以覆盖 `nbits` 时返回 `Err`。
pub fn run_stats(words: &[u64], nbits: usize) -> Result<(u64, u64, u32), ()> {
    let _ = (words, nbits);
    todo!()
}
