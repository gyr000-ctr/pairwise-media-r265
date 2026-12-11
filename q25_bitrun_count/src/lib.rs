//! 位流游程计数。
//!
//! 位流按 64 位字小端存放：第 `i` 位位于第 `i / 64` 个字的第 `i % 64` 位（低位在前）。
//! 只处理前 `nbits` 位，最后一个字里超出的高位属于填充，不参与任何统计。
//!
//! 实现按整字并行统计，不逐位扫描：
//!
//! * 置位总数 = 各字 `count_ones()` 之和。
//! * 游程段数 = 1 + 「相邻两位不同」的次数（`nbits > 0` 时）。
//!   字内相邻比较为 `w ^ (w >> 1)`，只取有效比较位（第 63 位是 `w_63 ^ 0` 的伪项，
//!   需用掩码剔除）；跨字只多比较上字第 63 位与本字第 0 位。
//! * 最长连续置位段：先求每字内部最长游程（SWAR 分层归约，无数据相关分支），
//!   再在字边界处把「上字结尾置位游程 + 本字开头置位游程」拼接比较。
//!
//! 全程只读输入、只用栈上标量，不申请堆内存，也没有任何全局可变状态，
//! 因此可安全地在任意多线程中并发调用。

/// 前 `nbits` 位需要多少个 64 位字。
pub fn bit_words(nbits: usize) -> usize {
    // 向上取整；写成除法形式以免 `nbits + 63` 在 `usize::MAX` 附近溢出。
    (nbits / 64) + usize::from(!nbits.is_multiple_of(64))
}

/// 单字内部最长连续置位段长度（0..=64）。
///
/// 用 SWAR 分层归约求「连续 k 个 1」的存在性：`a1 = x & (x>>1)` 的第 i 位为 1
/// 表示从第 i 位起至少有 2 个连续置位；依次 `a2 = a1 & (a1>>2)`、`a4`、`a8`、
/// `a16`、`a32` 分别对应 4、8、16、32、64 个连续置位。取最大的非零层得到
/// 一段 2 的幂下界，再用「半程试探」逐级把长度细化到精确值。
///
/// 全程无数据相关分支（只有 `a32 == 0` 这一处，且它对应 64 个连续置位这种极罕见情形），
/// 因此每次调用的延迟稳定、分支易预测。
#[inline]
fn longest_ones_in_word(x: u64) -> u32 {
    if x == 0 {
        return 0;
    }
    let a1 = x & (x >> 1);
    let a2 = a1 & (a1 >> 2);
    let a4 = a2 & (a2 >> 4);
    let a8 = a4 & (a4 >> 8);
    let a16 = a8 & (a8 >> 16);
    let a32 = a16 & (a16 >> 32);
    if a32 != 0 {
        return 64;
    }
    // 选最高的非零层作为下界 n（2 的幂），`y` 是这一层的结果掩码。
    let mut y = a16;
    let mut n = 32u32;
    let c = y == 0;
    y = if c { a8 } else { y };
    n = if c { 16 } else { n };
    let c = y == 0;
    y = if c { a4 } else { y };
    n = if c { 8 } else { n };
    let c = y == 0;
    y = if c { a2 } else { y };
    n = if c { 4 } else { n };
    let c = y == 0;
    y = if c { a1 } else { y };
    n = if c { 2 } else { n };
    let c = y == 0;
    y = if c { x } else { y };
    n = if c { 1 } else { n };

    // 细化：每步试探 `d` 位，若仍存在连续段则累加；`d < n` 保证不会越过上界。
    // 最后一档只更新 `n`，不再需要写回 `y`。
    macro_rules! refine {
        ($d:expr) => {{
            let d: u32 = $d;
            let t = y & (y >> d);
            let hit = (d < n) && (t != 0);
            n += if hit { d } else { 0 };
            y = if hit { t } else { y };
        }};
    }
    refine!(16);
    refine!(8);
    refine!(4);
    refine!(2);
    {
        let t = y & (y >> 1);
        let hit = (1 < n) && (t != 0);
        n += hit as u32;
    }
    n
}

/// 返回 (游程段数, 置位总数, 最长连续置位段长度)。
///
/// 游程段数指把位流切成「连续相同位」的极大段之后的段数，`nbits` 为 0 时取 0。
/// 字长不足以覆盖 `nbits` 时返回 `Err`。
pub fn run_stats(words: &[u64], nbits: usize) -> Result<(u64, u64, u32), ()> {
    if words.len() < bit_words(nbits) {
        return Err(());
    }
    if nbits == 0 {
        return Ok((0, 0, 0));
    }

    let full = nbits / 64;
    let spare = nbits % 64;

    let mut ones = 0u64;
    let mut diffs = 0u64;
    let mut best = 0u32;

    // ---- 满字主循环 ----------------------------------------------------
    // `carry` 是「截至上一个有效位、以 1 结尾的游程长度」，用于跨字拼接。
    // 写成无分支更新：`leading_ones + 64·(整字全 1)`，避免数据相关跳转。
    let mut carry = 0u32;
    let mut prev = 0u64;
    for (idx, &w) in words[..full].iter().enumerate() {
        ones += w.count_ones() as u64;
        // 字内相邻比较只用位 0..62（位 63 是伪项）。
        diffs += ((w ^ (w >> 1)) & (u64::MAX >> 1)).count_ones() as u64;
        if idx > 0 {
            // 跨字比较：本字第 0 位与上一字第 63 位。
            diffs += (w & 1) ^ (prev >> 63);
        }
        let inner = longest_ones_in_word(w);
        if inner > best {
            best = inner;
        }
        // 上字结尾游程 + 本字开头游程（`carry == 0` 时加 0 无影响）。
        let joined = carry + w.trailing_ones();
        if joined > best {
            best = joined;
        }
        carry = w.leading_ones() + carry * (w == u64::MAX) as u32;
        prev = w;
    }
    // 以置位结尾的最长游程可能正好落到最后一个满字末尾。
    if carry > best {
        best = carry;
    }

    // ---- 残位字（有效位 spare 个）-------------------------------------
    if spare != 0 {
        let mask = (1u64 << spare) - 1;
        let w = words[full] & mask;
        ones += w.count_ones() as u64;
        diffs += ((w ^ (w >> 1)) & (mask >> 1)).count_ones() as u64;
        if full != 0 {
            diffs += (w & 1) ^ (words[full - 1] >> 63);
        }
        let inner = longest_ones_in_word(w);
        if inner > best {
            best = inner;
        }
        // `w` 的高位已被 mask 清零，故 `trailing_ones` 只在有效位内计数。
        let joined = carry + w.trailing_ones();
        if joined > best {
            best = joined;
        }
    }

    // 游程段数 = 1 + 相邻不同次数。
    Ok((diffs + 1, ones, best))
}
