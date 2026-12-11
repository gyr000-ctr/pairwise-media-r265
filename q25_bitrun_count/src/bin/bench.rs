//! 位流游程计数的吞吐对照：本实现 vs 逐位扫描。

use std::time::Instant;

use q25_bitrun_count::{bit_words, run_stats};

fn fill(nbits: usize, seed: u64) -> Vec<u64> {
    let need = bit_words(nbits);
    let mut st = seed;
    let mut out = Vec::with_capacity(need);
    for _ in 0..need {
        st = st
            .wrapping_mul(6364136223846793005)
            .wrapping_add(1442695040888963407);
        out.push(st);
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

fn main() {
    for &nbits in &[1usize << 20, 1 << 23, 1 << 25] {
        let words = fill(nbits, 7);
        let want = naive(&words, nbits);
        let got = run_stats(&words, nbits).unwrap();
        assert_eq!(got, want, "{} 位与逐位结果不一致", nbits);

        let mut best_fast = f64::MAX;
        let mut best_slow = f64::MAX;
        for _ in 0..3 {
            let t0 = Instant::now();
            let r = run_stats(&words, nbits).unwrap();
            let dt = t0.elapsed().as_secs_f64();
            std::hint::black_box(r);
            if dt < best_fast {
                best_fast = dt;
            }
            let t1 = Instant::now();
            let s = naive(&words, nbits);
            let dt = t1.elapsed().as_secs_f64();
            std::hint::black_box(s);
            if dt < best_slow {
                best_slow = dt;
            }
        }
        let gbit = nbits as f64 / 1e9;
        println!("位数 {} 游程 {} 置位 {} 最长 {}", nbits, got.0, got.1, got.2);
        println!("  本实现 {:.3} 毫秒  {:.2} Gbit/s", best_fast * 1e3, gbit / best_fast);
        println!("  逐位   {:.3} 毫秒  {:.2} Gbit/s", best_slow * 1e3, gbit / best_slow);
        println!("  加速 {:.1} 倍  额外暂存 0 字节", best_slow / best_fast);
    }
}
