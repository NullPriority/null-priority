use js_sys::{Array, Function, Object, Promise};
use std::{cell::RefCell, future::Future, pin::Pin, rc::Rc, task::{Context, Poll, Waker}};
use wasm_bindgen::closure::Closure;
use wasm_bindgen::prelude::*;

enum IterationFlow {
    Next,
    Break,
    Continue,
    Return(JsValue),
}

#[derive(Clone)]
struct LocalBinding {
    storage: JsValue,
}

impl LocalBinding {
    fn new(name: &'static str, writable: bool) -> Self {
        Self::restore(host_new_local(name, writable))
    }

    fn restore(storage: JsValue) -> Self {
        Self { storage }
    }

    fn next_iteration(&self) -> Self {
        Self::restore(host_copy_local(&self.storage))
    }

    fn initialize(&self, value: JsValue) {
        host_initialize_local(&self.storage, &value);
    }

    fn read(&self) -> Result<JsValue, JsValue> {
        host_read_local(&self.storage)
    }

    fn assign(&self, assigned: JsValue) -> Result<JsValue, JsValue> {
        host_write_local(&self.storage, &assigned)
    }
}

fn generated_function(
    name: &str,
    length: u32,
    ordinary: bool,
    asynchronous: bool,
    method: bool,
    lexical: &Array,
    callback: impl Fn(Array, Array, JsValue) -> Result<JsValue, JsValue> + 'static,
) -> Result<JsValue, JsValue> {
    // JavaScript owns the lexical array, so the host can collect cycles through
    // a self-referencing function. The native closure holds only executable code.
    let closure = Closure::<dyn Fn(Array, Array, JsValue) -> Result<JsValue, JsValue>>::own_assert_unwind_safe(callback);
    host_make_function(&closure.into_js_value(), lexical, name, length, ordinary, asynchronous, method)
}

type HostedFuture = Pin<Box<dyn Future<Output = Result<JsValue, JsValue>>>>;

struct HostedTask {
    future: RefCell<Option<HostedFuture>>,
    resolve: Function,
    reject: Function,
}

thread_local! {
    static ACTIVE_TASK: RefCell<Option<Rc<HostedTask>>> = const { RefCell::new(None) };
}

impl HostedTask {
    fn run(self: &Rc<Self>) {
        let Some(mut future) = self.future.borrow_mut().take() else { return; };
        let previous = ACTIVE_TASK.with(|active| active.replace(Some(self.clone())));
        let outcome = future.as_mut().poll(&mut Context::from_waker(Waker::noop()));
        ACTIVE_TASK.with(|active| active.replace(previous));
        match outcome {
            Poll::Pending => self.future.replace(Some(future)),
            Poll::Ready(Ok(value)) => {
                let _ = self.resolve.call1(&JsValue::UNDEFINED, &value);
                None
            }
            Poll::Ready(Err(error)) => {
                let _ = self.reject.call1(&JsValue::UNDEFINED, &error);
                None
            }
        };
    }
}

fn hosted_async(future: impl Future<Output = Result<JsValue, JsValue>> + 'static) -> JsValue {
    let mut functions = None;
    let promise = Promise::new(&mut |resolve, reject| functions = Some((resolve, reject)));
    let (resolve, reject) = functions.expect("the Promise executor is synchronous");
    let task = Rc::new(HostedTask { future: RefCell::new(Some(Box::pin(future))), resolve, reject });
    // Start before returning the promise. JavaScript async functions run
    // synchronously to their first suspension point.
    task.run();
    promise.into()
}

struct HostedAwait {
    value: Option<JsValue>,
    result: Rc<RefCell<Option<Result<JsValue, JsValue>>>>,
}

impl Future for HostedAwait {
    type Output = Result<JsValue, JsValue>;

    fn poll(mut self: Pin<&mut Self>, _context: &mut Context<'_>) -> Poll<Self::Output> {
        if let Some(result) = self.result.borrow_mut().take() {
            return Poll::Ready(result);
        }
        let Some(value) = self.value.take() else { return Poll::Pending; };
        let Some(task) = ACTIVE_TASK.with(|active| active.borrow().clone()) else {
            return Poll::Ready(Err(js_sys::TypeError::new("await outside a generated async function").into()));
        };
        let ok = {
            let task = task.clone();
            let slot = self.result.clone();
            Closure::<dyn Fn(JsValue)>::own_assert_unwind_safe(move |value| {
                slot.replace(Some(Ok(value)));
                task.run();
            })
        };
        let bad = {
            let slot = self.result.clone();
            Closure::<dyn Fn(JsValue)>::own_assert_unwind_safe(move |error| {
                slot.replace(Some(Err(error)));
                task.run();
            })
        };
        match host_suspend(&value, &ok.into_js_value(), &bad.into_js_value()) {
            Ok(()) => Poll::Pending,
            Err(error) => Poll::Ready(Err(error)),
        }
    }
}

fn hosted_await(value: JsValue) -> HostedAwait {
    HostedAwait { value: Some(value), result: Rc::new(RefCell::new(None)) }
}

// These helpers implement language operations on browser values. Rust owns
// evaluation order, branching, bindings, argument assembly, and returns.
#[wasm_bindgen(inline_js = r#"
export function host_binding(scope, name) {
    if (!Object.hasOwn(scope, name)) throw new ReferenceError(name + " is not defined");
    return scope[name];
}
export function host_set_binding(scope, name, value) {
    if (!Object.hasOwn(scope, name)) throw new ReferenceError(name + " is not defined");
    scope[name] = value;
    return value;
}
export function host_member(base, name) { return base[name]; }
export function host_set_member(base, name, value) { base[name] = value; return value; }
export function host_delete_member(base, name) { return delete base[name]; }
export function host_call(target, receiver, args) { return Reflect.apply(target, receiver, args); }
export function host_construct(target, args) { return Reflect.construct(target, args); }
const BrowserAsyncFunctionPrototype = Object.getPrototypeOf(async function () {});
export function host_make_function(callback, lexical, name, length, ordinary, asynchronous, method) {
    const result = ordinary && (asynchronous || method)
        ? ({invoke(...args) { return callback(lexical, args, this); }}).invoke
        : ordinary
        ? function (...args) { return callback(lexical, args, this); }
        : (...args) => callback(lexical, args, undefined);
    if (asynchronous) Object.setPrototypeOf(result, BrowserAsyncFunctionPrototype);
    Object.defineProperty(result, "name", { value: name, configurable: true });
    Object.defineProperty(result, "length", { value: length, configurable: true });
    return result;
}
export function host_suspend(value, completed, failure) {
    async function resume() {
        let result;
        try { result = await value; } catch (error) { failure(error); return; }
        completed(result);
    }
    void resume();
}
export function host_new_local(name, writable) { return { name, writable, initialized: false, value: undefined }; }
export function host_copy_local(cell) { return { ...cell }; }
const host_modules = new WeakMap();
const host_dependencies = new WeakMap();
export function host_register_dependencies(scope, dependencies) { host_dependencies.set(scope, dependencies); }
export function host_dependency(scope, specifier) {
    const dependencies = host_dependencies.get(scope);
    if (!dependencies || !Object.hasOwn(dependencies, specifier)) throw new ReferenceError("Missing module " + specifier);
    return dependencies[specifier];
}
export function host_import_local(scope, namespace, imported, local, whole) {
    Object.defineProperty(scope, local, {
        get() { return whole ? namespace : namespace[imported]; },
        set() { throw new TypeError("Assignment to import binding."); },
        enumerable: true,
        configurable: true,
    });
}
export function host_module_local(scope, name, writable) {
    let declarations = host_modules.get(scope);
    if (!declarations) {
        declarations = new Map();
        host_modules.set(scope, declarations);
    }
    if (declarations.has(name)) return declarations.get(name);
    const cell = host_new_local(name, writable);
    declarations.set(name, cell);
    Object.defineProperty(scope, name, {
        get() { return host_read_local(cell); },
        set(value) { host_write_local(cell, value); },
        enumerable: true,
        configurable: true,
    });
    return cell;
}
export function host_initialize_local(cell, value) {
    cell.value = value;
    cell.initialized = true;
}
export function host_read_local(cell) {
    if (!cell.initialized) throw new ReferenceError("Cannot access '" + cell.name + "' before initialization");
    return cell.value;
}
export function host_write_local(cell, value) {
    host_read_local(cell);
    if (!cell.writable) throw new TypeError("Assignment to constant variable.");
    cell.value = value;
    return value;
}
export function host_rest(args, index) { return args.slice(index); }
export function host_spread_array(array, value) {
    for (const item of value) array.push(item);
}
export function host_array_hole(array) { array.length++; }
export function host_key(value) { return Reflect.ownKeys({ [value]: undefined })[0]; }
export function host_spread_object(target, value) {
    if (value === null || value === undefined) return;
    const object = Object(value);
    for (const key of Reflect.ownKeys(object)) {
        if (Object.getOwnPropertyDescriptor(object, key)?.enumerable) host_own(target, key, object[key]);
    }
}
export function host_rest_object(value, excluded) {
    const result = {};
    const object = Object(value);
    for (const key of Reflect.ownKeys(object)) {
        if (!excluded.includes(key) && Object.getOwnPropertyDescriptor(object, key)?.enumerable) {
            host_own(result, key, object[key]);
        }
    }
    return result;
}
export function host_set_function_name(callable, key, accessor) {
    const name = typeof key === "symbol" ? (key.description === undefined ? "" : "[" + key.description + "]") : key;
    Object.defineProperty(callable, "name", { value: accessor ? accessor + " " + name : name, configurable: true });
}
export function host_accessors(object, key, accessor, callback) {
    Object.defineProperty(object, key, { [accessor]: callback, enumerable: true, configurable: true });
}
export function host_truth(value) { return Boolean(value); }
export function host_typeof_binding(scope, name) { return Object.hasOwn(scope, name) ? typeof scope[name] : "undefined"; }
export function host_template(value) {
    if (typeof value === "symbol") throw new TypeError("Cannot convert a Symbol value to a string");
    return String(value);
}
const BrowserRegExp = RegExp;
export function host_regexp(pattern, flags) { return new BrowserRegExp(pattern, flags); }
export function host_coercible(value) {
    if (value == null) throw new TypeError("Cannot destructure a null or undefined value");
}
export function host_iter(value) {
    const iterator = Reflect.apply(value[Symbol.iterator], value, []);
    if (Object(iterator) !== iterator) throw new TypeError("Expected an iterator object");
    return { iterator, next: iterator.next, done: false };
}
export function host_iter_step(state, read) {
    if (state.done) return undefined;
    try {
        const result = Reflect.apply(state.next, state.iterator, []);
        if (Object(result) !== result) throw new TypeError("Expected an iterator result object");
        if (result.done) {
            state.done = true;
            return undefined;
        }
        return read ? result.value : undefined;
    } catch (error) {
        state.done = true;
        throw error;
    }
}
export function host_iter_done(state) { return state.done; }
export function host_iter_close(state) {
    if (state.done) return;
    state.done = true;
    const finish = state.iterator.return;
    if (finish == null) return;
    const result = Reflect.apply(finish, state.iterator, []);
    if (Object(result) !== result) throw new TypeError("Expected an iterator return object");
}
export function host_own(object, name, value) {
    Object.defineProperty(object, name, { value, writable: true, enumerable: true, configurable: true });
}
export function host_binary(op, left, right) {
    switch (op) {
        case "+": return left + right;
        case "-": return left - right;
        case "*": return left * right;
        case "/": return left / right;
        case "%": return left % right;
        case "**": return left ** right;
        case "==": return left == right;
        case "!=": return left != right;
        case "===": return left === right;
        case "!==": return left !== right;
        case "<": return left < right;
        case "<=": return left <= right;
        case ">": return left > right;
        case ">=": return left >= right;
        case "|": return left | right;
        case "&": return left & right;
        case "^": return left ^ right;
        case "in": return left in right;
        case "instanceof": return left instanceof right;
        default: throw new TypeError("Unsupported generated binary operation");
    }
}
export function host_unary(op, value) {
    switch (op) {
        case "!": return !value;
        case "+": return +value;
        case "-": return -value;
        case "~": return ~value;
        case "typeof": return typeof value;
        default: throw new TypeError("Unsupported generated unary operation");
    }
}
export function host_update(op, value) {
    if (op === "++") {
        const old = value++;
        return [old, value];
    }
    const old = value--;
    return [old, value];
}
"#)]
extern "C" {
    #[wasm_bindgen(catch)]
    fn host_binding(scope: &Object, name: &str) -> Result<JsValue, JsValue>;
    #[wasm_bindgen(catch)]
    fn host_set_binding(scope: &Object, name: &str, value: &JsValue) -> Result<JsValue, JsValue>;
    #[wasm_bindgen(catch)]
    fn host_member(base: &JsValue, name: &JsValue) -> Result<JsValue, JsValue>;
    #[wasm_bindgen(catch)]
    fn host_set_member(base: &JsValue, name: &JsValue, value: &JsValue) -> Result<JsValue, JsValue>;
    #[wasm_bindgen(catch)]
    fn host_delete_member(base: &JsValue, name: &JsValue) -> Result<JsValue, JsValue>;
    #[wasm_bindgen(catch)]
    fn host_call(target: &JsValue, receiver: &JsValue, args: &Array) -> Result<JsValue, JsValue>;
    #[wasm_bindgen(catch)]
    fn host_construct(target: &JsValue, args: &Array) -> Result<JsValue, JsValue>;
    #[wasm_bindgen(catch)]
    fn host_make_function(callback: &JsValue, lexical: &Array, name: &str, length: u32, ordinary: bool, asynchronous: bool, method: bool) -> Result<JsValue, JsValue>;
    #[wasm_bindgen(catch)]
    fn host_suspend(value: &JsValue, completed: &JsValue, failure: &JsValue) -> Result<(), JsValue>;
    fn host_new_local(name: &str, writable: bool) -> JsValue;
    fn host_copy_local(cell: &JsValue) -> JsValue;
    #[wasm_bindgen(catch)]
    fn host_module_local(scope: &Object, name: &str, writable: bool) -> Result<JsValue, JsValue>;
    fn host_register_dependencies(scope: &Object, dependencies: &Object);
    #[wasm_bindgen(catch)]
    fn host_dependency(scope: &Object, specifier: &str) -> Result<JsValue, JsValue>;
    #[wasm_bindgen(catch)]
    fn host_import_local(scope: &Object, namespace: &JsValue, imported: &str, local: &str, whole: bool) -> Result<(), JsValue>;
    fn host_initialize_local(cell: &JsValue, value: &JsValue);
    #[wasm_bindgen(catch)]
    fn host_read_local(cell: &JsValue) -> Result<JsValue, JsValue>;
    #[wasm_bindgen(catch)]
    fn host_write_local(cell: &JsValue, value: &JsValue) -> Result<JsValue, JsValue>;
    fn host_rest(args: &Array, index: u32) -> Array;
    #[wasm_bindgen(catch)]
    fn host_spread_array(array: &Array, value: &JsValue) -> Result<(), JsValue>;
    fn host_array_hole(array: &Array);
    #[wasm_bindgen(catch)]
    fn host_key(value: &JsValue) -> Result<JsValue, JsValue>;
    #[wasm_bindgen(catch)]
    fn host_spread_object(target: &Object, value: &JsValue) -> Result<(), JsValue>;
    #[wasm_bindgen(catch)]
    fn host_rest_object(value: &JsValue, excluded: &Array) -> Result<JsValue, JsValue>;
    #[wasm_bindgen(catch)]
    fn host_set_function_name(callable: &JsValue, name: &JsValue, accessor: &str) -> Result<(), JsValue>;
    #[wasm_bindgen(catch)]
    fn host_accessors(object: &Object, key: &JsValue, accessor: &str, value: &JsValue) -> Result<(), JsValue>;
    fn host_truth(value: &JsValue) -> bool;
    #[wasm_bindgen(catch)]
    fn host_typeof_binding(scope: &Object, name: &str) -> Result<JsValue, JsValue>;
    #[wasm_bindgen(catch)]
    fn host_template(value: &JsValue) -> Result<JsValue, JsValue>;
    #[wasm_bindgen(catch)]
    fn host_regexp(pattern: &str, flags: &str) -> Result<JsValue, JsValue>;
    #[wasm_bindgen(catch)]
    fn host_coercible(value: &JsValue) -> Result<(), JsValue>;
    #[wasm_bindgen(catch)]
    fn host_iter(value: &JsValue) -> Result<JsValue, JsValue>;
    #[wasm_bindgen(catch)]
    fn host_iter_step(state: &JsValue, read: bool) -> Result<JsValue, JsValue>;
    fn host_iter_done(state: &JsValue) -> bool;
    #[wasm_bindgen(catch)]
    fn host_iter_close(state: &JsValue) -> Result<(), JsValue>;
    #[wasm_bindgen(catch)]
    fn host_own(object: &Object, name: &JsValue, value: &JsValue) -> Result<(), JsValue>;
    #[wasm_bindgen(catch)]
    fn host_binary(op: &str, left: &JsValue, right: &JsValue) -> Result<JsValue, JsValue>;
    #[wasm_bindgen(catch)]
    fn host_unary(op: &str, value: &JsValue) -> Result<JsValue, JsValue>;
    #[wasm_bindgen(catch)]
    fn host_update(op: &str, value: &JsValue) -> Result<Array, JsValue>;
}

#[wasm_bindgen]
pub fn configure_hosted_dependencies(scope: &Object, dependencies: &Object) {
    host_register_dependencies(scope, dependencies);
}
