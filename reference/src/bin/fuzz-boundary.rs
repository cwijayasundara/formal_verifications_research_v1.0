use prooflab::fuzz::run_boundary_fuzz;

fn main() {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let mut seed: u64 = 1;
    let mut iterations: u64 = 10_000;
    let mut i = 0;
    while i < args.len() {
        match args[i].as_str() {
            "--seed" => {
                seed = args[i + 1].parse().expect("--seed expects u64");
                i += 2;
            }
            "--iterations" => {
                iterations = args[i + 1].parse().expect("--iterations expects u64");
                i += 2;
            }
            other => panic!("unknown argument: {other}"),
        }
    }

    let report = run_boundary_fuzz(seed, iterations);
    println!(
        "fuzz-boundary seed={} iterations={} failures={}",
        report.seed,
        report.iterations,
        report.failures.len()
    );
    for failure in &report.failures {
        println!(
            "failure iteration={} invariant=\"{}\" input={:?}",
            failure.iteration, failure.invariant, failure.input
        );
    }
    if !report.failures.is_empty() {
        std::process::exit(1);
    }
}
