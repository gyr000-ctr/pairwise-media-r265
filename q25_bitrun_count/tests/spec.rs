//! 位流游程计数的性质测试：与只读参照的摘要逐位比对。

use q25_bitrun_count::{bit_words, run_stats};

use std::alloc::{GlobalAlloc, Layout, System};
use std::cell::Cell;

thread_local! {
    static ALLOC_COUNT: Cell<u64> = const { Cell::new(0) };
    static TRACKING: Cell<bool> = const { Cell::new(false) };
}

struct Counting;

fn note_alloc() {
    if TRACKING.try_with(|c| c.get()).unwrap_or(false) {
        let _ = ALLOC_COUNT.try_with(|c| c.set(c.get() + 1));
    }
}

unsafe impl GlobalAlloc for Counting {
    unsafe fn alloc(&self, layout: Layout) -> *mut u8 {
        note_alloc();
        System.alloc(layout)
    }

    unsafe fn dealloc(&self, ptr: *mut u8, layout: Layout) {
        System.dealloc(ptr, layout)
    }

    unsafe fn realloc(&self, ptr: *mut u8, layout: Layout, new_size: usize) -> *mut u8 {
        note_alloc();
        System.realloc(ptr, layout, new_size)
    }
}

#[global_allocator]
static GLOBAL: Counting = Counting;

fn fill(nbits: usize, kind: u32, seed: u64) -> Vec<u64> {
    let need = bit_words(nbits);
    let mut st = seed;
    let mut out = Vec::with_capacity(need);
    for _ in 0..need {
        st = st
            .wrapping_mul(6364136223846793005)
            .wrapping_add(1442695040888963407);
        let w = match kind {
            0 => st,
            1 => {
                if (st >> 60) & 1 == 0 {
                    0
                } else {
                    1u64 << ((st >> 32) % 64)
                }
            }
            2 => {
                if (st >> 63) == 1 {
                    u64::MAX
                } else {
                    0
                }
            }
            _ => {
                if st & 1 == 1 {
                    0x5555_5555_5555_5555
                } else {
                    0xAAAA_AAAA_AAAA_AAAA
                }
            }
        };
        out.push(w);
    }
    let spare = nbits % 64;
    if spare != 0 {
        let last = out.len() - 1;
        out[last] &= (1u64 << spare) - 1;
    }
    out
}

fn naive(words: &[u64], nbits: usize) -> (u64, u64, u32) {
    let mut runs = 0u64;
    let mut ones = 0u64;
    let mut best = 0u32;
    let mut cur = 0u32;
    let mut prev = 2u64;
    for i in 0..nbits {
        let b = (words[i / 64] >> (i % 64)) & 1;
        if b != prev {
            runs += 1;
            prev = b;
        }
        if b == 1 {
            ones += 1;
            cur += 1;
            if cur > best {
                best = cur;
            }
        } else {
            cur = 0;
        }
    }
    (runs, ones, best)
}

const CASES: [(usize, u32, u64, u64, u64, u32); 14] = [
    (1, 0, 1, 1, 0, 0),
    (2, 3, 2, 2, 1, 1),
    (3, 1, 3, 1, 0, 0),
    (63, 0, 4, 33, 32, 6),
    (64, 2, 5, 1, 64, 64),
    (65, 2, 6, 2, 1, 1),
    (127, 3, 7, 126, 64, 2),
    (128, 1, 8, 5, 2, 1),
    (129, 0, 9, 71, 62, 5),
    (1000, 2, 10, 7, 424, 192),
    (4093, 3, 11, 4030, 2047, 2),
    (12345, 1, 12, 197, 98, 1),
    (65535, 2, 13, 526, 31360, 512),
    (65536, 0, 14, 32893, 32919, 17),
];

#[test]
fn stats_match_reference() {
    for &(nbits, kind, seed, runs, ones, best) in CASES.iter() {
        let words = fill(nbits, kind, seed);
        let got = run_stats(&words, nbits).unwrap();
        assert_eq!(got, (runs, ones, best), "{} 位 kind {} 统计不符", nbits, kind);
    }
}

#[test]
fn agrees_with_per_bit_scan() {
    for nbits in [0usize, 1, 2, 5, 31, 63, 64, 65, 66, 127, 128, 191, 320, 999] {
        for kind in 0..4u32 {
            for seed in 1..4u64 {
                let words = fill(nbits, kind, seed);
                assert_eq!(run_stats(&words, nbits).unwrap(), naive(&words, nbits),
                           "{} 位 kind {} seed {} 与逐位结果不一致", nbits, kind, seed);
            }
        }
    }
}

#[test]
fn padding_bits_are_ignored() {
    for nbits in [1usize, 7, 63, 65, 130, 1000] {
        let clean = fill(nbits, 0, 21);
        let mut noisy = clean.clone();
        let spare = nbits % 64;
        if spare != 0 {
            let last = noisy.len() - 1;
            noisy[last] |= !((1u64 << spare) - 1);
        }
        assert_eq!(run_stats(&clean, nbits).unwrap(), run_stats(&noisy, nbits).unwrap(),
                   "{} 位：填充位参与了统计", nbits);
    }
}

#[test]
fn handles_empty_and_short_inputs() {
    assert_eq!(run_stats(&[], 0).unwrap(), (0, 0, 0));
    assert_eq!(run_stats(&[u64::MAX], 0).unwrap(), (0, 0, 0));
    assert!(run_stats(&[], 1).is_err());
    assert!(run_stats(&[1u64, 2, 3], 193).is_err());
    assert!(run_stats(&[1u64, 2], 129).is_err());
    assert!(run_stats(&[1u64, 2], 128).is_ok());
}

#[test]
fn full_runs_and_zero_words() {
    let all = vec![u64::MAX; 4];
    assert_eq!(run_stats(&all, 256).unwrap(), (1, 256, 256));
    let zero = vec![0u64; 4];
    assert_eq!(run_stats(&zero, 256).unwrap(), (1, 0, 0));
    assert_eq!(run_stats(&all, 200).unwrap(), (1, 200, 200));
    let split = vec![u64::MAX, 0, u64::MAX];
    assert_eq!(run_stats(&split, 192).unwrap(), (3, 128, 64));
}

#[test]
fn does_not_allocate() {
    let nbits = 1usize << 20;
    let words = fill(nbits, 0, 31);
    ALLOC_COUNT.with(|c| c.set(0));
    TRACKING.with(|c| c.set(true));
    let res = run_stats(&words, nbits);
    TRACKING.with(|c| c.set(false));
    let allocs = ALLOC_COUNT.with(|c| c.get());
    assert!(res.is_ok(), "统计失败");
    assert_eq!(allocs, 0, "统计过程中申请了堆内存");
}

#[test]
fn bit_words_rounds_up() {
    assert_eq!(bit_words(0), 0);
    assert_eq!(bit_words(1), 1);
    assert_eq!(bit_words(64), 1);
    assert_eq!(bit_words(65), 2);
    assert_eq!(bit_words(4096), 64);
}

#[test]
fn beats_per_bit_scan_by_a_wide_margin() {
    let nbits = 1usize << 21;
    let words = fill(nbits, 0, 41);
    let want = naive(&words, nbits);
    assert_eq!(run_stats(&words, nbits).unwrap(), want, "与逐位结果不一致");
    let mut best_fast = f64::MAX;
    let mut best_slow = f64::MAX;
    for _ in 0..3 {
        let t0 = std::time::Instant::now();
        let got = run_stats(&words, nbits).unwrap();
        let dt = t0.elapsed().as_secs_f64();
        std::hint::black_box(got);
        if dt < best_fast {
            best_fast = dt;
        }
        let t1 = std::time::Instant::now();
        let slow = naive(&words, nbits);
        let dt = t1.elapsed().as_secs_f64();
        std::hint::black_box(slow);
        if dt < best_slow {
            best_slow = dt;
        }
    }
    assert!(
        best_slow >= best_fast * 4.0,
        "加速只有 {:.1} 倍",
        best_slow / best_fast
    );
}
