//! Opt-in in-process timing. Only static scope names leave the runtime.

use std::cell::{Cell, RefCell};
use std::collections::BTreeMap;
use std::fmt;
use std::marker::PhantomData;
use std::rc::Rc;
use std::time::Instant;

use serde::Serialize;

const MAX_PATHS: usize = 2_048;
const MAX_DEPTH: usize = 64;

thread_local! {
    static CAPTURE: RefCell<Option<Collector>> = const { RefCell::new(None) };
    static CAPTURE_ID: Cell<u64> = const { Cell::new(0) };
}

#[derive(Debug)]
pub struct AlreadyCapturing;

impl fmt::Display for AlreadyCapturing {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str("a native timing capture is already active on this thread")
    }
}

impl std::error::Error for AlreadyCapturing {}

#[derive(Debug, Eq, PartialEq, Serialize)]
pub struct Profile {
    pub omitted_spans: u64,
    pub paths: Vec<PathTiming>,
}

#[derive(Debug, Eq, PartialEq, Serialize)]
pub struct PathTiming {
    pub scopes: Vec<&'static str>,
    pub calls: u64,
    pub inclusive_ns: u64,
    pub self_ns: u64,
}

impl Profile {
    pub fn merge(profiles: impl IntoIterator<Item = Self>) -> Self {
        let mut totals = BTreeMap::new();
        let mut omitted_spans = 0u64;
        for profile in profiles {
            omitted_spans = omitted_spans.saturating_add(profile.omitted_spans);
            for path in profile.paths {
                if totals.len() >= MAX_PATHS && !totals.contains_key(&path.scopes) {
                    omitted_spans = omitted_spans.saturating_add(path.calls);
                    continue;
                }
                totals
                    .entry(path.scopes)
                    .or_insert_with(Timing::default)
                    .add(path.calls, path.inclusive_ns, path.self_ns);
            }
        }
        Self {
            omitted_spans,
            paths: totals
                .into_iter()
                .map(|(scopes, timing)| timing.row(scopes))
                .collect(),
        }
    }
}

#[derive(Default)]
struct Timing {
    calls: u64,
    inclusive_ns: u64,
    self_ns: u64,
}

impl Timing {
    fn add(&mut self, calls: u64, inclusive_ns: u64, self_ns: u64) {
        self.calls = self.calls.saturating_add(calls);
        self.inclusive_ns = self.inclusive_ns.saturating_add(inclusive_ns);
        self.self_ns = self.self_ns.saturating_add(self_ns);
    }

    fn row(self, scopes: Vec<&'static str>) -> PathTiming {
        PathTiming {
            scopes,
            calls: self.calls,
            inclusive_ns: self.inclusive_ns,
            self_ns: self.self_ns,
        }
    }
}

#[derive(Default)]
struct Collector {
    id: u64,
    index: BTreeMap<(Option<usize>, &'static str), usize>,
    labels: Vec<(Option<usize>, &'static str)>,
    timings: Vec<Timing>,
    stack: Vec<Frame>,
    omitted_spans: u64,
    omitted_depth: usize,
}

struct Frame {
    path: usize,
    children_ns: u64,
}

impl Collector {
    fn enter(&mut self, name: &'static str) -> Option<usize> {
        let parent = self.stack.last().map(|frame| frame.path);
        let key = (parent, name);
        if self.omitted_depth != 0
            || self.stack.len() >= MAX_DEPTH
            || (self.labels.len() >= MAX_PATHS && !self.index.contains_key(&key))
        {
            self.omitted_spans = self.omitted_spans.saturating_add(1);
            self.omitted_depth += 1;
            return None;
        }
        let path = *self.index.entry(key).or_insert_with(|| {
            let next = self.labels.len();
            self.labels.push(key);
            self.timings.push(Timing::default());
            next
        });
        self.stack.push(Frame {
            path,
            children_ns: 0,
        });
        Some(self.stack.len())
    }

    fn exit(&mut self, depth: usize, elapsed_ns: u64) {
        if self.stack.len() != depth {
            self.omitted_spans = self.omitted_spans.saturating_add(self.stack.len() as u64);
            self.stack.clear();
            return;
        }
        let frame = self.stack.pop().expect("entered timing scope");
        self.timings[frame.path].add(1, elapsed_ns, elapsed_ns.saturating_sub(frame.children_ns));
        if let Some(parent) = self.stack.last_mut() {
            parent.children_ns = parent.children_ns.saturating_add(elapsed_ns);
        }
    }

    fn finish(self) -> Profile {
        let mut paths: Vec<_> = self
            .timings
            .into_iter()
            .enumerate()
            .filter_map(|(id, timing)| {
                if timing.calls == 0 {
                    return None;
                }
                let mut scopes = Vec::new();
                let mut current = Some(id);
                while let Some(index) = current {
                    let (parent, name) = self.labels[index];
                    scopes.push(name);
                    current = parent;
                }
                scopes.reverse();
                Some(timing.row(scopes))
            })
            .collect();
        paths.sort_unstable_by(|first, second| first.scopes.cmp(&second.scopes));
        Profile {
            omitted_spans: self.omitted_spans.saturating_add(self.stack.len() as u64),
            paths,
        }
    }
}

struct ResetCapture;

impl Drop for ResetCapture {
    fn drop(&mut self) {
        CAPTURE.with(|slot| slot.borrow_mut().take());
    }
}

pub fn capture<T>(work: impl FnOnce() -> T) -> Result<(T, Profile), AlreadyCapturing> {
    CAPTURE.with(|slot| {
        let mut slot = slot.borrow_mut();
        if slot.is_some() {
            return Err(AlreadyCapturing);
        }
        let id = CAPTURE_ID.with(|next| {
            let id = next.get().wrapping_add(1);
            next.set(id);
            id
        });
        *slot = Some(Collector {
            id,
            ..Collector::default()
        });
        Ok(())
    })?;
    let _reset = ResetCapture;
    let value = work();
    let collector = CAPTURE.with(|slot| {
        slot.borrow_mut()
            .take()
            .expect("initialized timing capture")
    });
    Ok((value, collector.finish()))
}

#[must_use]
pub struct Scope {
    entered: Option<(u64, Option<(usize, Instant)>)>,
    thread: PhantomData<Rc<()>>,
}

pub fn scope(name: &'static str) -> Scope {
    let entered = CAPTURE.with(|slot| {
        let mut slot = slot.borrow_mut();
        let active = slot.as_mut()?;
        let timing = active.enter(name).map(|depth| (depth, Instant::now()));
        Some((active.id, timing))
    });
    Scope {
        entered,
        thread: PhantomData,
    }
}

impl Drop for Scope {
    fn drop(&mut self) {
        if let Some((id, timing)) = self.entered {
            let elapsed = timing.map(|(depth, start)| {
                (
                    depth,
                    u64::try_from(start.elapsed().as_nanos()).unwrap_or(u64::MAX),
                )
            });
            CAPTURE.with(|slot| {
                if let Some(collector) = slot.borrow_mut().as_mut().filter(|active| active.id == id)
                {
                    if let Some((depth, elapsed_ns)) = elapsed {
                        collector.exit(depth, elapsed_ns);
                    } else {
                        collector.omitted_depth = collector.omitted_depth.saturating_sub(1);
                    }
                }
            });
        }
    }
}

#[cfg(test)]
mod tests {
    #[allow(unused_imports)] use crate::game::ext_prelude::*;
    use super::*;

    #[test]
    fn nested_scopes_conserve_recorded_self_time_and_can_merge() {
        let run = || {
            capture(|| {
                let _outer = scope("test.outer");
                assert!(capture(|| ()).is_err());
                for _ in 0..2 {
                    let _inner = scope("test.inner");
                    std::hint::black_box(1);
                }
            })
            .unwrap()
            .1
        };
        let merged = Profile::merge([run(), run()]);
        assert_eq!(merged.omitted_spans, 0);
        let [outer, inner] = merged.paths.as_slice() else {
            panic!("expected two nested scope paths");
        };
        assert_eq!(outer.calls, 2);
        assert_eq!(inner.calls, 4);
        assert_eq!(inner.scopes, ["test.outer", "test.inner"]);
        assert_eq!(inner.inclusive_ns, inner.self_ns);
        assert_eq!(outer.inclusive_ns, outer.self_ns + inner.inclusive_ns);
    }
}
