use _quorune_rules_native::projection_delta::{self, Operation, PatchTree, Shape, Slot, Tree};
use js_sys::{Array, Function, Object, Reflect};
use wasm_bindgen::prelude::*;

struct BrowserTree {
    clone: Function,
}

impl Tree for BrowserTree {
    type Value = JsValue;

    fn shape(&self, value: &JsValue) -> Option<Shape> {
        if let Some(array) = value.dyn_ref::<Array>() {
            Some(Shape::Array(array.length() as usize))
        } else if value.is_object() {
            Some(Shape::Object)
        } else {
            Some(Shape::Scalar)
        }
    }

    fn child(&self, value: &JsValue, slot: Slot<'_>) -> Option<JsValue> {
        match slot {
            Slot::Index(index) => Some(value.dyn_ref::<Array>()?.get(index as u32)),
            Slot::Key(key) => {
                let key = JsValue::from_str(key);
                if !Object::has_own(value.dyn_ref::<Object>()?, &key) {
                    return None;
                }
                Reflect::get(value, &key).ok()
            }
        }
    }
}

impl PatchTree for BrowserTree {
    fn null(&self) -> JsValue {
        JsValue::NULL
    }

    fn detach(&self, value: &JsValue) -> Option<JsValue> {
        self.clone.call1(&JsValue::UNDEFINED, value).ok()
    }

    fn edit(
        &self,
        parent: &mut JsValue,
        slot: Slot<'_>,
        operation: Operation,
        value: Option<JsValue>,
    ) -> Option<()> {
        let value = value.unwrap_or(JsValue::NULL);
        *parent = match slot {
            Slot::Index(index) => {
                let array = parent.dyn_ref::<Array>()?.slice_from(0);
                match operation {
                    Operation::Add => {
                        array.splice(index as u32, 0, &value);
                    }
                    Operation::Remove => {
                        array.splice_many(index as u32, 1, &[]);
                    }
                    Operation::Replace => array.set(index as u32, value),
                }
                array.into()
            }
            Slot::Key(key) => {
                let source = parent.dyn_ref::<Object>()?;
                let prototype_key = JsValue::from_str("__proto__");
                let copy = if Object::has_own(source, &prototype_key) || key == "__proto__" {
                    Object::from_entries(&Object::entries(source)).ok()?
                } else {
                    Object::assign(&Object::new(), source)
                };
                let literal_prototype = key == "__proto__";
                let key = JsValue::from_str(key);
                if operation == Operation::Remove {
                    if !Reflect::delete_property(&copy, &key).ok()? {
                        return None;
                    }
                } else if literal_prototype {
                    let descriptor = Object::new();
                    for attribute in ["writable", "enumerable", "configurable"] {
                        Reflect::set(&descriptor, &JsValue::from_str(attribute), &JsValue::TRUE)
                            .ok()?;
                    }
                    Reflect::set(&descriptor, &JsValue::from_str("value"), &value).ok()?;
                    if !Reflect::define_property(&copy, &key, &descriptor).ok()? {
                        return None;
                    }
                } else if !Reflect::set(&copy, &key, &value).ok()? {
                    return None;
                }
                copy.into()
            }
        };
        Some(())
    }
}

#[wasm_bindgen(js_name = patchProjection)]
pub fn patch_projection(mut root: JsValue, rows: &Array) -> Option<JsValue> {
    let clone = Reflect::get(&js_sys::global(), &JsValue::from_str("structuredClone"))
        .ok()?
        .dyn_into()
        .ok()?;
    let tree = BrowserTree { clone };
    let op_key = JsValue::from_str("op");
    let path_key = JsValue::from_str("path");
    let value_key = JsValue::from_str("value");
    for row in rows.iter() {
        let operation = Operation::parse(&Reflect::get(&row, &op_key).ok()?.as_string()?)?;
        let path = Reflect::get(&row, &path_key).ok()?.as_string()?;
        let value = if operation == Operation::Remove {
            None
        } else {
            let value = Reflect::get(&row, &value_key).ok()?;
            (!value.is_undefined() && !value.is_null()).then_some(value)
        };
        projection_delta::apply(&tree, &mut root, operation, &path, value.as_ref())?;
    }
    Some(root)
}
