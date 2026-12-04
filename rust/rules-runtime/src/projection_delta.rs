//! Deterministic deltas for already-authorized projection trees.

use std::borrow::Cow;

pub(crate) const MAX_DEPTH: usize = 96;

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Shape {
    Scalar,
    Array(usize),
    Tuple(usize),
    Object,
}

#[derive(Clone, Copy)]
pub enum Slot<'a> {
    Index(usize),
    Key(&'a str),
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Operation {
    Add,
    Remove,
    Replace,
}

impl Operation {
    pub fn parse(value: &str) -> Option<Self> {
        match value {
            "add" => Some(Self::Add),
            "remove" => Some(Self::Remove),
            "replace" => Some(Self::Replace),
            _ => None,
        }
    }

    pub fn name(self) -> &'static str {
        match self {
            Self::Add => "add",
            Self::Remove => "remove",
            Self::Replace => "replace",
        }
    }
}

#[derive(Debug, PartialEq, Eq)]
pub struct Edit<T> {
    pub operation: Operation,
    pub path: String,
    pub value: Option<T>,
}

pub trait Tree {
    type Value;

    fn shape(&self, value: &Self::Value) -> Option<Shape>;
    fn child(&self, value: &Self::Value, slot: Slot<'_>) -> Option<Self::Value>;
}

pub trait DiffTree: Tree {
    fn keys(&self, value: &Self::Value) -> Option<Vec<String>>;
    fn identical(&self, old: &Self::Value, new: &Self::Value) -> bool;
    fn scalar_equal(&self, old: &Self::Value, new: &Self::Value) -> Option<bool>;
    fn identity(&self, value: &Self::Value) -> Option<Option<String>>;
    fn container_equal(&self, old: &Self::Value, new: &Self::Value) -> Option<bool>;
}

pub trait PatchTree: Tree {
    fn null(&self) -> Self::Value;
    fn detach(&self, value: &Self::Value) -> Option<Self::Value>;
    fn edit(
        &self,
        parent: &mut Self::Value,
        slot: Slot<'_>,
        operation: Operation,
        value: Option<Self::Value>,
    ) -> Option<()>;
}

fn append_key(path: &mut String, key: &str) {
    path.push('/');
    for ch in key.chars() {
        match ch {
            '~' => path.push_str("~0"),
            '/' => path.push_str("~1"),
            other => path.push(other),
        }
    }
}

fn equal<T: DiffTree>(tree: &T, old: &T::Value, new: &T::Value, depth: usize) -> Option<bool> {
    let left = tree.shape(old)?;
    let right = tree.shape(new)?;
    if tree.identical(old, new) {
        return Some(true);
    }
    if depth >= MAX_DEPTH {
        return None;
    }
    if left == right && left != Shape::Scalar {
        if let Some(equal) = tree.container_equal(old, new) {
            return Some(equal);
        }
    }
    match (left, right) {
        (Shape::Scalar, Shape::Scalar) => tree.scalar_equal(old, new),
        (Shape::Array(len), Shape::Array(other)) | (Shape::Tuple(len), Shape::Tuple(other))
            if len == other =>
        {
            for index in 0..len {
                let slot = Slot::Index(index);
                if !equal(
                    tree,
                    &tree.child(old, slot)?,
                    &tree.child(new, slot)?,
                    depth + 1,
                )? {
                    return Some(false);
                }
            }
            Some(true)
        }
        (Shape::Object, Shape::Object) => {
            let keys = tree.keys(old)?;
            if keys.len() != tree.keys(new)?.len() {
                return Some(false);
            }
            for key in keys {
                let slot = Slot::Key(&key);
                let Some(next) = tree.child(new, slot) else {
                    return Some(false);
                };
                if !equal(tree, &tree.child(old, slot)?, &next, depth + 1)? {
                    return Some(false);
                }
            }
            Some(true)
        }
        _ => Some(false),
    }
}

fn record<T>(edits: &mut Vec<Edit<T>>, path: &str, operation: Operation, value: Option<T>) {
    edits.push(Edit {
        operation,
        path: path.to_owned(),
        value,
    });
}

fn at_key<R>(path: &mut String, key: &str, visit: impl FnOnce(&mut String) -> R) -> R {
    let end = path.len();
    append_key(path, key);
    let result = visit(path);
    path.truncate(end);
    result
}

fn card_id<T: DiffTree>(tree: &T, list: &T::Value, index: usize) -> Option<Option<String>> {
    let card = tree.child(list, Slot::Index(index))?;
    if tree.shape(&card)? != Shape::Object {
        return Some(None);
    }
    if !tree.keys(&card)?.iter().any(|key| key == "id") {
        return Some(None);
    }
    let id = tree.child(&card, Slot::Key("id"))?;
    tree.shape(&id)?;
    Some(tree.identity(&id)?.filter(|key| !key.is_empty()))
}

fn compare<T: DiffTree>(
    tree: &T,
    old: &T::Value,
    new: T::Value,
    path: &mut String,
    edits: &mut Vec<Edit<T::Value>>,
    depth: usize,
) -> Option<()> {
    if equal(tree, old, &new, depth)? {
        return Some(());
    }
    match (tree.shape(old)?, tree.shape(&new)?) {
        (Shape::Object, Shape::Object) => {
            let mut before = tree.keys(old)?;
            let mut after = tree.keys(&new)?;
            before.sort_unstable();
            after.sort_unstable();
            for key in &before {
                if after.binary_search(key).is_err() {
                    at_key(path, key, |path| {
                        record(edits, path, Operation::Remove, None)
                    });
                }
            }
            for key in &after {
                if before.binary_search(key).is_err() {
                    let child = tree.child(&new, Slot::Key(key))?;
                    at_key(path, key, |path| {
                        record(edits, path, Operation::Add, Some(child))
                    });
                }
            }
            for key in &before {
                if after.binary_search(key).is_ok() {
                    let slot = Slot::Key(key);
                    at_key(path, key, |path| {
                        compare(
                            tree,
                            &tree.child(old, slot)?,
                            tree.child(&new, slot)?,
                            path,
                            edits,
                            depth + 1,
                        )
                    })?;
                }
            }
        }
        (Shape::Array(before), Shape::Array(after)) => {
            let mut prefix = 0;
            while prefix < before.min(after) {
                let slot = Slot::Index(prefix);
                if !equal(
                    tree,
                    &tree.child(old, slot)?,
                    &tree.child(&new, slot)?,
                    depth + 1,
                )? {
                    break;
                }
                prefix += 1;
            }
            let mut suffix = 0;
            while prefix + suffix < before.min(after) {
                if !equal(
                    tree,
                    &tree.child(old, Slot::Index(before - suffix - 1))?,
                    &tree.child(&new, Slot::Index(after - suffix - 1))?,
                    depth + 1,
                )? {
                    break;
                }
                suffix += 1;
            }
            let mut same_cards = before == after;
            if same_cards {
                for index in prefix..before - suffix {
                    let old_id = card_id(tree, old, index)?;
                    if old_id.is_none() || old_id != card_id(tree, &new, index)? {
                        same_cards = false;
                        break;
                    }
                }
            }
            if same_cards {
                for index in prefix..before - suffix {
                    let slot = Slot::Index(index);
                    at_key(path, &index.to_string(), |path| {
                        let start = edits.len();
                        let card = tree.child(&new, slot)?;
                        compare(tree, &tree.child(old, slot)?, card, path, edits, depth + 1)?;
                        if edits.len() - start > 2 {
                            edits.truncate(start);
                            record(
                                edits,
                                path,
                                Operation::Replace,
                                Some(tree.child(&new, slot)?),
                            );
                        }
                        Some(())
                    })?;
                }
            } else {
                for index in (prefix..before - suffix).rev() {
                    at_key(path, &index.to_string(), |path| {
                        record(edits, path, Operation::Remove, None)
                    });
                }
                for index in prefix..after - suffix {
                    let item = tree.child(&new, Slot::Index(index))?;
                    at_key(path, &index.to_string(), |path| {
                        record(edits, path, Operation::Add, Some(item))
                    });
                }
            }
        }
        _ => record(edits, path, Operation::Replace, Some(new)),
    }
    Some(())
}

pub fn diff<T: DiffTree>(
    tree: &T,
    old: &T::Value,
    new: T::Value,
    path: &str,
) -> Option<Vec<Edit<T::Value>>> {
    let mut edits = Vec::new();
    compare(tree, old, new, &mut path.to_owned(), &mut edits, 0)?;
    Some(edits)
}

pub fn apply<T: PatchTree>(
    tree: &T,
    root: &mut T::Value,
    operation: Operation,
    path: &str,
    value: Option<&T::Value>,
) -> Option<()> {
    let value = if let Some(data) = value.filter(|_| operation != Operation::Remove) {
        Some(tree.detach(data)?)
    } else {
        None
    };
    if path.is_empty() {
        *root = value.unwrap_or_else(|| tree.null());
        return Some(());
    }
    let parts = path.strip_prefix('/')?.split('/');
    if parts.clone().count() > MAX_DEPTH {
        return None;
    }
    let tokens: Vec<_> = parts
        .map(|part| {
            if part.contains('~') {
                Cow::Owned(part.replace("~1", "/").replace("~0", "~"))
            } else {
                Cow::Borrowed(part)
            }
        })
        .collect();
    apply_at(tree, root, operation, &tokens, value)
}

fn apply_at<T: PatchTree>(
    tree: &T,
    parent: &mut T::Value,
    operation: Operation,
    tokens: &[Cow<'_, str>],
    value: Option<T::Value>,
) -> Option<()> {
    let (token, remainder) = tokens.split_first()?;
    let slot = match tree.shape(parent)? {
        Shape::Object => Slot::Key(token),
        Shape::Array(len) => {
            let index = if token == "-" && remainder.is_empty() && operation == Operation::Add {
                len
            } else if !token.is_empty() && token.bytes().all(|byte| byte.is_ascii_digit()) {
                token.parse().ok()?
            } else {
                return None;
            };
            if index > len
                || (index == len && !(remainder.is_empty() && operation == Operation::Add))
            {
                return None;
            }
            Slot::Index(index)
        }
        Shape::Scalar | Shape::Tuple(_) => return None,
    };
    if remainder.is_empty() {
        tree.edit(parent, slot, operation, value)
    } else {
        let mut child = tree.child(parent, slot)?;
        apply_at(tree, &mut child, operation, remainder, value)?;
        tree.edit(parent, slot, Operation::Replace, Some(child))
    }
}
