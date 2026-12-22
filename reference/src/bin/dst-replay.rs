use prooflab::dst::{run_seed, run_sweep};

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut seed: u64 = 42;
    let mut steps: u64 = 100;
    let mut sweep: Option<(u64, u64)> = None;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--seed" => {
                seed = args[i + 1].parse().expect("--seed expects u64");
                i += 2;
            }
            "--steps" => {
                steps = args[i + 1].parse().expect("--steps expects u64");
                i += 2;
            }
            "--sweep" => {
                let start: u64 = args[i + 1].parse().expect("--sweep start u64");
                let count: u64 = args[i + 2].parse().expect("--sweep count u64");
                sweep = Some((start, count));
                i += 3;
            }
            other => panic!("unknown argument: {other}"),
        }
    }

    if let Some((start, count)) = sweep {
        let r = run_sweep(start, count, steps);
        println!(
            "dst-sweep seeds={} steps={} write_failures={} reloads={} violations={}",
            r.seeds,
            r.steps_per_seed,
            r.write_failures,
            r.reloads,
            r.violations.len()
        );
        for (s, v) in &r.violations {
            eprintln!("violation seed={s}: {v}");
        }
        if !r.violations.is_empty() {
            std::process::exit(1);
        }
    } else {
        let r = run_seed(seed, steps);
        println!(
            "dst-replay seed={} steps={} trace_hash={:016x} final_digest={:016x} write_failures={} reloads={} violations={}",
            r.seed,
            r.steps,
            r.trace_hash,
            r.final_digest,
            r.write_failures,
            r.reloads,
            r.violations.len()
        );
        for v in &r.violations {
            eprintln!("violation seed={seed}: {v}");
        }
        if !r.violations.is_empty() {
            std::process::exit(1);
        }
    }
}
