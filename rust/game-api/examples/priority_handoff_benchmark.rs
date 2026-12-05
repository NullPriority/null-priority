//! Run the shared resident handoff workload directly from Rust.
mod support {
    pub mod priority_fixture;
}

use serde_json::json;
use std::{
    env, fs,
    hint::black_box,
    path::PathBuf,
    thread,
    time::{Duration, Instant},
};
use support::priority_fixture::PriorityWorkload;

fn main() {
    let mut args = env::args_os().skip(1);
    let submissions = PathBuf::from(args.next().expect("manual pass fixture"));
    let windows = PathBuf::from(args.next().expect("priority window fixture"));
    let repeats: usize = args
        .next()
        .expect("repeat count")
        .to_str()
        .unwrap()
        .parse()
        .unwrap();
    let only_revision: Option<u64> = args
        .next()
        .map(|arg| arg.to_str().unwrap().parse().unwrap());
    let ready = args.next().map(PathBuf::from);
    let start_work = args.next().map(PathBuf::from);
    assert_eq!(ready.is_some(), start_work.is_some());
    assert!(ready.is_none() || only_revision.is_some());
    let workload = PriorityWorkload::load(&submissions, &windows, only_revision).unwrap();
    let mut samples = Vec::new();
    for revision in workload.revisions() {
        let warm = workload.execute(revision).unwrap();
        if let (Some(ready), Some(start_work)) = (&ready, &start_work) {
            fs::write(ready, b"").unwrap();
            let deadline = Instant::now() + Duration::from_secs(120);
            while !start_work.exists() {
                assert!(
                    Instant::now() < deadline,
                    "The synchronized workload did not start"
                );
                thread::sleep(Duration::from_millis(2));
            }
        }
        let mut durations = Vec::with_capacity(repeats);
        for _ in 0..repeats {
            let start = Instant::now();
            let actual = black_box(workload.execute(revision).unwrap());
            durations.push(start.elapsed().as_nanos());
            assert_eq!(actual, warm);
        }
        samples.push(json!({"revision":revision,"samples_ns":durations}));
    }
    println!("{}", json!({"runtime":"rust","samples":samples}));
}
