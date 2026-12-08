import { createHash } from "node:crypto";

export class HostUnrepresented extends Error {}

const string = (value) => {
  let result = '"';
  for (const character of value) {
    const point = character.codePointAt(0);
    if (point >= 0xd800 && point <= 0xdfff) throw new HostUnrepresented("unpaired UTF-16 surrogate");
    if (character === '"' || character === "\\") result += "\\" + character;
    else if (point < 32 || point === 127) result += "\\u{" + point.toString(16) + "}";
    else result += character;
  }
  return result + '"';
};
const jsString = (value) => "JsValue::from_str(" + string(value) + ")";

export function hostedFunction(syntax, flags, node, path, source, name, moduleStatement = null) {
  let temporary = 0;
  let suspending = false;
  const receiverKey = Symbol("lexical this");
  const asynchronous = (owner) => !!owner.modifiers?.some((modifier) => modifier.kind === syntax.AsyncKeyword);
  const fail = (reason) => { throw new HostUnrepresented(reason); };
  const identifier = (node) => {
    if (node?.kind !== syntax.Identifier) fail("dynamic binding identifier");
    return node.text;
  };
  const monotonic = () => "temporary_" + temporary++;
  const mutable = (symbol, value) => "let mut " + symbol + " = " + value + ";";
  const put = (symbol, value) => "let " + symbol + " = " + value + ";";
  const label = (key, scope) => {
    if (key.kind === syntax.ComputedPropertyName) return expression(key.expression, scope);
    if ([syntax.Identifier, syntax.StringLiteral, syntax.NumericLiteral].includes(key.kind)) return jsString(key.text);
    return fail("dynamic property name");
  };
  const binary = new Map([
    [syntax.PlusToken, "+"], [syntax.MinusToken, "-"], [syntax.AsteriskToken, "*"], [syntax.SlashToken, "/"],
    [syntax.PercentToken, "%"], [syntax.AsteriskAsteriskToken, "**"], [syntax.EqualsEqualsToken, "=="],
    [syntax.ExclamationEqualsToken, "!="], [syntax.EqualsEqualsEqualsToken, "==="],
    [syntax.ExclamationEqualsEqualsToken, "!=="], [syntax.LessThanToken, "<"], [syntax.LessThanEqualsToken, "<="],
    [syntax.GreaterThanToken, ">"], [syntax.GreaterThanEqualsToken, ">="], [syntax.BarToken, "|"],
    [syntax.AmpersandToken, "&"], [syntax.CaretToken, "^"], [syntax.InKeyword, "in"], [syntax.InstanceOfKeyword, "instanceof"],
  ]);
  const unary = new Map([[syntax.ExclamationToken, "!"], [syntax.PlusToken, "+"], [syntax.MinusToken, "-"], [syntax.TildeToken, "~"]]);
  const compound = new Map([
    [syntax.PlusEqualsToken, "+"], [syntax.MinusEqualsToken, "-"], [syntax.AsteriskEqualsToken, "*"],
    [syntax.SlashEqualsToken, "/"], [syntax.PercentEqualsToken, "%"], [syntax.AsteriskAsteriskEqualsToken, "**"],
    [syntax.BarEqualsToken, "|"], [syntax.AmpersandEqualsToken, "&"], [syntax.CaretEqualsToken, "^"],
  ]);
  const elision = (element) => element?.kind === syntax.OmittedExpression
    || (element?.kind === syntax.BindingElement && !element.name && element.pos === element.end);
  const scopedWork = (name, type, lines) => [
    "let " + name + ": Result<" + type + ", JsValue> = " + (suspending ? "async {" : "(|| {"),
    ...lines,
    suspending ? "}.await;" : "})();",
  ];

  function bindingNames(pattern) {
    if (!pattern) return fail("missing binding pattern");
    if (pattern.kind === syntax.ArrayBindingPattern) {
      return pattern.elements.flatMap((element) =>
        elision(element) ? [] : bindingNames(element?.name));
    }
    if (pattern.kind === syntax.ObjectBindingPattern) {
      return pattern.elements.flatMap((element) => bindingNames(element.name));
    }
    return [identifier(pattern)];
  }

  function reserve(pattern, scope, declarations, writable, moduleScope = false, rebind = false) {
    return bindingNames(pattern).map((name) => {
      if (declarations.has(name)) fail("duplicate lexical binding");
      declarations.add(name);
      const symbol = monotonic();
      scope.set(name, symbol);
      const parameters = string(name) + ", " + writable;
      const value = moduleScope ? "LocalBinding::restore(host_module_local(bindings, " + parameters + ")?)"
        : "LocalBinding::new(" + parameters + ")";
      return rebind ? mutable(symbol, value) : put(symbol, value);
    });
  }

  function declare(pattern, value, scope) {
    if (pattern.kind === syntax.ArrayBindingPattern) {
      const state = monotonic();
      const outcome = monotonic();
      const body = [];
      for (const element of pattern.elements) {
        if (elision(element)) {
          body.push("let _ = host_iter_step(&" + state + ", false)?;");
          continue;
        }
        if (!element?.name) fail("missing array binding element");
        const value = monotonic();
        if (element.dotDotDotToken) {
          const rest = monotonic();
          body.push(put(rest, "Array::new()"), "while !host_iter_done(&" + state + ") {",
            "let current = host_iter_step(&" + state + ", true)?;",
            "if !host_iter_done(&" + state + ") { " + rest + ".push(&current); }", "}",
            put(value, "JsValue::from(" + rest + ")"));
        } else {
          body.push(mutable(value, "host_iter_step(&" + state + ", true)?"));
          if (element.initializer) {
            body.push("if " + value + ".is_undefined() { " + value + " = " + expression(element.initializer, scope) + "; }");
          }
        }
        body.push(...declare(element.name, value, scope));
      }
      return [
        put(state, "host_iter(&(" + value + "))?"),
        ...scopedWork(outcome, "()", [...body, "Ok(())"]),
        "match " + outcome + " {",
        "Ok(()) => { host_iter_close(&" + state + ")?; },",
        "Err(error) => { let _ = host_iter_close(&" + state + "); return Err(error); }",
        "};",
      ];
    }
    if (pattern.kind === syntax.ObjectBindingPattern) {
      const source = monotonic();
      const body = [put(source, value), "host_coercible(&" + source + ")?;"];
      const excluded = pattern.elements.some((element) => element.dotDotDotToken) ? monotonic() : null;
      if (excluded) body.push(put(excluded, "Array::new()"));
      for (const element of pattern.elements) {
        if (element.dotDotDotToken) {
          body.push(...declare(element.name, "host_rest_object(&" + source + ", &" + excluded + ")?", scope));
          continue;
        }
        const key = monotonic();
        body.push(put(key, "host_key(&(" + label(element.propertyName ?? element.name, scope) + "))?"));
        const selected = monotonic();
        body.push(mutable(selected, "host_member(&" + source + ", &" + key + ")?"));
        if (excluded) body.push(excluded + ".push(&" + key + ");");
        if (element.initializer) {
          body.push("if " + selected + ".is_undefined() { " + selected + " = " + expression(element.initializer, scope) + "; }");
        }
        body.push(...declare(element.name, selected, scope));
      }
      return body;
    }
    const name = identifier(pattern);
    const symbol = scope.get(name);
    if (!symbol) fail("binding was not declared in this scope");
    return [symbol + ".initialize(" + value + ");"];
  }

  function memberParts(node, scope) {
    return node.kind === syntax.PropertyAccessExpression ? jsString(identifier(node.name))
      : expression(node.argumentExpression, scope);
  }

  function array(values, scope, allowHoles = false) {
    const items = values.map((item) => {
      if (item.kind === syntax.SpreadElement) {
        return "host_spread_array(&array, &(" + expression(item.expression, scope) + "))?;";
      }
      if (item.kind === syntax.OmittedExpression) {
        if (!allowHoles) fail("omitted call argument");
        return "host_array_hole(&array);";
      }
      return "array.push(&(" + expression(item, scope) + "));";
    });
    return "{ let array = Array::new(); " + items.join(" ") + " array }";
  }

  function jsx(node, scope) {
    const fragment = node.kind === syntax.JsxFragment;
    const opening = node.kind === syntax.JsxElement ? node.openingElement : node;
    const resolvedTag = () => {
      if (fragment) return 'host_binding(bindings, "__Fragment")?';
      const tag = opening.tagName;
      if (tag.kind === syntax.Identifier && (/^[a-z]/.test(tag.text) || tag.text.includes("-"))) return jsString(tag.text);
      return expression(tag, scope);
    };
    const properties = [];
    const attributes = [...(opening.attributes?.properties ?? [])];
    let seenSpread = false;
    let classic = false;
    for (const property of attributes) {
      if (property.kind === syntax.JsxSpreadAttribute) seenSpread = true;
      if (property.kind === syntax.JsxAttribute && property.name.text === "key" && seenSpread) classic = true;
    }
    let key = null;
    for (const property of attributes) {
      if (property.kind === syntax.JsxSpreadAttribute) {
        properties.push("host_spread_object(&props, &(" + expression(property.expression, scope) + "))?;");
        continue;
      }
      if (property.kind !== syntax.JsxAttribute) return fail("dynamic JSX property");
      const name = identifier(property.name);
      const value = property.initializer;
      let lowered = "JsValue::TRUE";
      if (value) {
        if (value.kind === syntax.StringLiteral) {
          if (/[\r\n&]/.test(value.text)) return fail("normalized JSX attribute");
          lowered = jsString(value.text);
        } else if (value.kind === syntax.JsxExpression) {
          lowered = expression(value.expression, scope);
        } else {
          lowered = expression(value, scope);
        }
      }
      if (name === "key" && !classic) {
        key = lowered;
      } else {
        properties.push("host_own(&props, &" + jsString(name) + ", &(" + lowered + "))?;");
      }
    }
    const children = [];
    for (const child of node.children ?? []) {
      if (child.kind === syntax.JsxText) {
        if (child.containsOnlyTriviaWhiteSpaces && /[\r\n]/.test(child.text)) continue;
        if (child.text.includes("&")) return fail("JSX text entities");
        const lines = child.text.split(/\r\n|[\r\n]/).map((line) => line.replaceAll("\t", " "));
        const cleaned = lines.map((line, index) => {
          const left = index === 0 ? line : line.replace(/^ +/, "");
          return index === lines.length - 1 ? left : left.replace(/ +$/, "");
        }).filter(Boolean).join(" ");
        if (cleaned) children.push(jsString(cleaned));
      } else if (child.kind === syntax.JsxExpression) {
        if (child.dotDotDotToken) return fail("expanded JSX children");
        if (child.expression) children.push(expression(child.expression, scope));
      } else {
        children.push(expression(child, scope));
      }
    }
    if (children.length && !classic) {
      const values = children.map((entry) => "children.push(&(" + entry + "));");
      const value = children.length === 1 ? children[0]
        : "{ let children = Array::new(); " + values.join(" ") + " JsValue::from(children) }";
      properties.push('host_own(&props, &JsValue::from_str("children"), &(' + value + "))?;");
    }
    const factory = classic ? "__createElement" : children.length > 1 ? "__jsxs" : "__jsx";
    const extraArguments = classic ? children : key === null ? [] : [key];
    const append = extraArguments.map((value) => "args.push(&(" + value + "));");
    return "{ let factory = host_binding(bindings, " + string(factory) + ")?; let tag = " + resolvedTag()
      + "; let props = Object::new(); " + properties.join(" ")
      + " let args = Array::of2(&tag, props.as_ref()); " + append.join(" ")
      + " host_call(&factory, &JsValue::UNDEFINED, &args)? }";
  }

  function reference(node, scope) {
    const shortCircuit = (name) => name + ".is_null() || " + name + ".is_undefined()";
    const guard = (subject, value) => node.questionDotToken
      ? "if " + shortCircuit(subject) + " { None } else { " + value + " }" : value;
    if (node.kind === syntax.ParenthesizedExpression) {
      // Grouping ends a short circuit but preserves the receiver of a completed member access.
      return "Some((" + reference(node.expression, scope) + ").unwrap_or((JsValue::UNDEFINED, JsValue::UNDEFINED)))";
    }
    if ([syntax.AsExpression, syntax.NonNullExpression, syntax.TypeAssertionExpression,
         syntax.SatisfiesExpression].includes(node.kind)) {
      return reference(node.expression, scope);
    }
    if ([syntax.PropertyAccessExpression, syntax.ElementAccessExpression].includes(node.kind)) {
      const key = memberParts(node, scope);
      return "match " + reference(node.expression, scope) + " { None => None, Some((base, _)) => { "
        + guard("base", "Some((host_member(&base, &(" + key + "))?, base))") + " } }";
    }
    if (node.kind === syntax.CallExpression) {
      if (node.expression.kind === syntax.ImportKeyword) fail("dynamic import");
      const value = "Some((host_call(&target, &receiver, &(" + array(node.arguments, scope)
        + "))?, JsValue::UNDEFINED))";
      return "match " + reference(node.expression, scope) + " { None => None, Some((target, receiver)) => { "
        + guard("target", value) + " } }";
    }
    return "Some((" + expression(node, scope) + ", JsValue::UNDEFINED))";
  }

  function deleteValue(node, scope) {
    if ([syntax.ParenthesizedExpression, syntax.AsExpression, syntax.NonNullExpression,
         syntax.TypeAssertionExpression, syntax.SatisfiesExpression].includes(node.kind)) {
      return deleteValue(node.expression, scope);
    }
    if ([syntax.PropertyAccessExpression, syntax.ElementAccessExpression].includes(node.kind)) {
      const del = "host_delete_member(&base, &(" + memberParts(node, scope) + "))?";
      const value = node.questionDotToken ? "if base.is_null() || base.is_undefined() { JsValue::TRUE } else { " + del + " }"
        : del;
      return "match " + reference(node.expression, scope) + " { None => JsValue::TRUE, Some((base, _)) => { "
        + value + " } }";
    }
    if (node.kind === syntax.Identifier) return fail("delete of an unqualified identifier");
    return "{ let _ = " + expression(node, scope) + "; JsValue::TRUE }";
  }

  function callable(node, outer) {
    const scope = new Map(outer);
    const declarations = new Set();
    const prelude = [];
    for (const parameter of node.parameters) {
      if (parameter.name.kind === syntax.Identifier && parameter.name.text === "this") fail("explicit this parameter");
      prelude.push(...reserve(parameter.name, scope, declarations, true));
    }
    const prior = suspending;
    try {
      suspending = false;
      for (const [index, parameter] of node.parameters.entries()) {
        const value = monotonic();
        const initial = parameter.dotDotDotToken ? "JsValue::from(host_rest(&arguments, " + index + "))"
          : "arguments.get(" + index + ")";
        prelude.push(mutable(value, initial));
        if (parameter.initializer) {
          const inferred = parameter.name.kind === syntax.Identifier ? parameter.name.text : "";
          prelude.push("if " + value + ".is_undefined() { " + value + " = " + expression(parameter.initializer, scope, inferred) + "; }");
        }
        prelude.push(...declare(parameter.name, value, scope));
      }
      suspending = asynchronous(node);
      const body = node.body.kind === syntax.Block ? [...block(node.body.statements, scope), "Ok(JsValue::UNDEFINED)"]
        : ["Ok(" + expression(node.body, scope) + ")"];
      return [...prelude, ...body];
    } finally {
      suspending = prior;
    }
  }

  function generatedFunction(node, scope, name, ordinary = false, method = false) {
    if (node.asteriskToken) fail("generator callback");
    const receiver = monotonic();
    const inner = new Map(scope);
    if (ordinary) inner.set(receiverKey, receiver);
    const body = callable(node, inner).join(" ");
    const references = new Set(body.match(/\btemporary_\d+\b/g) ?? []);
    const captures = [...scope.entries()].filter(([key, symbol]) =>
      symbol && references.has(symbol) && (key !== receiverKey || !ordinary));
    const capture = (key, symbol) => key === receiverKey ? "&" + symbol : "&" + symbol + ".storage";
    const collected = captures.map(([key, symbol]) => "lexical.push(" + capture(key, symbol) + ");");
    const rebound = captures.map(([key, symbol], index) => {
      const value = "lexical.get(" + (index + 1) + ")";
      return put(symbol, key === receiverKey ? value : "LocalBinding::restore(" + value + ")");
    });
    const firstOptional = node.parameters.findIndex((parameter) => parameter.initializer || parameter.dotDotDotToken);
    const length = firstOptional < 0 ? node.parameters.length : firstOptional;
    const callback = "let supplied = lexical.get(0).unchecked_into::<Object>(); let bindings = &supplied; "
      + rebound.join(" ") + " " + body;
    return "{ let lexical = Array::new(); lexical.push(bindings.as_ref()); " + collected.join(" ")
      + " generated_function(" + string(name) + ", " + length + ", " + ordinary + ", " + asynchronous(node) + ", "
      + method + ", &lexical, "
      + "move |lexical: Array, arguments: Array, " + receiver + ": JsValue| { "
      + (asynchronous(node) ? "Ok(hosted_async(async move { " + callback + " }))" : callback) + " })? }";
  }

  function anonymousCallable(node) {
    if ([syntax.ParenthesizedExpression, syntax.AsExpression, syntax.NonNullExpression,
         syntax.TypeAssertionExpression, syntax.SatisfiesExpression].includes(node.kind)) {
      return anonymousCallable(node.expression);
    }
    return node.kind === syntax.ArrowFunction || node.kind === syntax.FunctionExpression && !node.name;
  }

  function objectProperty(property, scope) {
    if (property.kind === syntax.SpreadAssignment) {
      return "host_spread_object(&object, &(" + expression(property.expression, scope) + "))?;";
    }
    if (property.kind === syntax.ShorthandPropertyAssignment && !property.objectAssignmentInitializer) {
      return "host_own(&object, &" + jsString(identifier(property.name)) + ", &(" + expression(property.name, scope) + "))?;";
    }
    if ([syntax.MethodDeclaration, syntax.GetAccessor, syntax.SetAccessor].includes(property.kind)) {
      if (!property.body) return fail("object method without a body");
      const accessor = property.kind === syntax.GetAccessor ? "get" : property.kind === syntax.SetAccessor ? "set" : "";
      const generated = generatedFunction(property, scope, "", true, true);
      const defined = accessor ? "host_accessors(&object, &key, " + string(accessor) + ", &method)?;"
        : "host_own(&object, &key, &method)?;";
      return "{ let key = host_key(&(" + label(property.name, scope) + "))?; let method = " + generated
        + "; host_set_function_name(&method, &key, " + string(accessor) + ")?; " + defined + " }";
    }
    if (property.kind !== syntax.PropertyAssignment || property.name.text === "__proto__") return fail("dynamic object member");
    const rename = anonymousCallable(property.initializer) ? 'host_set_function_name(&value, &key, "")?; ' : "";
    return "{ let key = host_key(&(" + label(property.name, scope) + "))?; let value = " + expression(property.initializer, scope)
      + "; " + rename + "host_own(&object, &key, &value)?; }";
  }

  function assignmentTarget(node, scope) {
    if ([syntax.ParenthesizedExpression, syntax.AsExpression, syntax.NonNullExpression,
         syntax.TypeAssertionExpression, syntax.SatisfiesExpression].includes(node.kind)) {
      return assignmentTarget(node.expression, scope);
    }
    if (node.kind === syntax.Identifier) {
      const binding = scope.get(node.text);
      if (!binding) {
        const name = string(node.text);
        return {
          setup: "",
          read: "host_binding(bindings, " + name + ")?",
          write: (value) => "host_set_binding(bindings, " + name + ", &(" + value + "))?",
        };
      }
      return { setup: "", read: binding + ".read()?", write: (value) => binding + ".assign(" + value + ")?" };
    }
    if ([syntax.PropertyAccessExpression, syntax.ElementAccessExpression].includes(node.kind) && !node.questionDotToken) {
      return {
        setup: "let assigned_base = " + expression(node.expression, scope)
          + "; let assigned_name = " + memberParts(node, scope) + "; ",
        read: "host_member(&assigned_base, &assigned_name)?",
        write: (value) => "host_set_member(&assigned_base, &assigned_name, &(" + value + "))?",
      };
    }
    return fail("assignment target");
  }

  const assignmentPattern = (node) => [syntax.ArrayLiteralExpression, syntax.ObjectLiteralExpression].includes(node.kind);

  function assignElement(node, fallback, scope, collect) {
    const binding = assignmentPattern(node) ? null : assignmentTarget(node, scope);
    const incoming = monotonic();
    const value = collect(incoming);
    return ["{", binding?.setup ?? "", ...value,
      ...(fallback ? ["if " + incoming + ".is_undefined() { " + incoming + " = "
        + expression(fallback, scope, node.kind === syntax.Identifier ? node.text : "") + "; }"] : []),
      ...(binding ? ["let _ = " + binding.write(incoming) + ";"] : assignPattern(node, incoming, scope)), "}"];
  }

  function assignPattern(node, source, scope) {
    if (node.kind === syntax.ArrayLiteralExpression) {
      const iterator = monotonic();
      const outcome = monotonic();
      const body = [];
      for (const element of node.elements) {
        if (elision(element)) {
          body.push("let _ = host_iter_step(&" + iterator + ", false)?;");
        } else if (element.kind === syntax.SpreadElement) {
          body.push(...assignElement(element.expression, null, scope, (incoming) => {
            const rest = monotonic();
            return [put(rest, "Array::new()"), "while !host_iter_done(&" + iterator + ") {",
              "let item = host_iter_step(&" + iterator + ", true)?;",
              "if !host_iter_done(&" + iterator + ") { " + rest + ".push(&item); }", "}",
              put(incoming, "JsValue::from(" + rest + ")")];
          }));
        } else {
          const defaulted = element.kind === syntax.BinaryExpression && element.operatorToken.kind === syntax.EqualsToken;
          body.push(...assignElement(defaulted ? element.left : element, defaulted ? element.right : null, scope,
            (incoming) => [mutable(incoming, "host_iter_step(&" + iterator + ", true)?")]));
        }
      }
      return [
        put(iterator, "host_iter(&" + source + ")?"),
        ...scopedWork(outcome, "()", [...body, "Ok(())"]),
        "match " + outcome + " {",
        "Ok(()) => { host_iter_close(&" + iterator + ")?; },",
        "Err(error) => { let _ = host_iter_close(&" + iterator + "); return Err(error); }",
        "};",
      ];
    }
    const excluded = node.properties.some((property) => property.kind === syntax.SpreadAssignment) ? monotonic() : null;
    const lines = ["host_coercible(&" + source + ")?;"];
    if (excluded) lines.push(put(excluded, "Array::new()"));
    for (const property of node.properties) {
      if (property.kind === syntax.SpreadAssignment) {
        lines.push(...assignElement(property.expression, null, scope,
          (incoming) => [put(incoming, "host_rest_object(&" + source + ", &" + excluded + ")?")]));
        continue;
      }
      const key = monotonic();
      let target;
      let fallback;
      if (property.kind === syntax.ShorthandPropertyAssignment) {
        target = property.name;
        fallback = property.objectAssignmentInitializer;
      } else if (property.kind === syntax.PropertyAssignment) {
        target = property.initializer;
        if (target.kind === syntax.BinaryExpression && target.operatorToken.kind === syntax.EqualsToken) {
          fallback = target.right;
          target = target.left;
        }
      } else {
        fail("object assignment member");
      }
      lines.push(put(key, "host_key(&(" + label(property.name, scope) + "))?"));
      lines.push(...assignElement(target, fallback, scope, (incoming) => [
        mutable(incoming, "host_member(&" + source + ", &" + key + ")?"),
      ]));
      if (excluded) lines.push(excluded + ".push(&" + key + ");");
    }
    return lines;
  }

  function expression(node, scope, inferredName = "") {
    if (!node) return fail("absent expression");
    if (node.kind === syntax.Identifier) {
      const name = identifier(node);
      const local = scope.get(name);
      if (!local && (name === "eval" || name === "arguments")) return fail("frame-dependent browser binding");
      return local ? local + ".read()?" : "host_binding(bindings, " + string(name) + ")?";
    }
    if ([syntax.ParenthesizedExpression, syntax.AsExpression, syntax.NonNullExpression,
         syntax.TypeAssertionExpression, syntax.SatisfiesExpression].includes(node.kind)) {
      return expression(node.expression, scope, inferredName);
    }
    if (node.kind === syntax.ThisKeyword) return scope.get(receiverKey) + ".clone()";
    if (node.kind === syntax.ArrowFunction) return generatedFunction(node, scope, inferredName);
    if (node.kind === syntax.FunctionExpression) {
      if (!node.name) return generatedFunction(node, scope, inferredName, true);
      const context = new Map(scope);
      const reserved = reserve(node.name, context, new Set(), false);
      const value = generatedFunction(node, context, node.name.text, true);
      return "{ " + reserved.join(" ") + " let callable = " + value + "; "
        + declare(node.name, "callable.clone()", context).join(" ") + " callable }";
    }
    if ([syntax.StringLiteral, syntax.NoSubstitutionTemplateLiteral].includes(node.kind)) return jsString(node.text);
    if (node.kind === syntax.RegularExpressionLiteral) {
      const end = node.text.lastIndexOf("/");
      return "host_regexp(" + string(node.text.slice(1, end)) + ", " + string(node.text.slice(end + 1)) + ")?";
    }
    if (node.kind === syntax.TemplateExpression) {
      const lines = ["let mut rendered = " + jsString(node.head.text) + ";"];
      for (const segment of node.templateSpans) {
        lines.push("let addition = host_template(&(" + expression(segment.expression, scope) + "))?;",
          'rendered = host_binary("+", &rendered, &addition)?;',
          'rendered = host_binary("+", &rendered, &' + jsString(segment.literal.text) + ")?;");
      }
      return "{ " + lines.join(" ") + " rendered }";
    }
    if (node.kind === syntax.NumericLiteral) {
      const value = Number(node.text.replaceAll("_", ""));
      return "JsValue::from_f64(" + (Number.isFinite(value) ? String(value) + "_f64" : "f64::INFINITY") + ")";
    }
    if (node.kind === syntax.TrueKeyword) return "JsValue::TRUE";
    if (node.kind === syntax.FalseKeyword) return "JsValue::FALSE";
    if (node.kind === syntax.NullKeyword) return "JsValue::NULL";
    if (node.kind === syntax.VoidExpression) {
      return "{ let _ = " + expression(node.expression, scope) + "; JsValue::UNDEFINED }";
    }
    if (node.kind === syntax.DeleteExpression) return deleteValue(node.expression, scope);
    if (node.kind === syntax.AwaitExpression) {
      if (!suspending) fail("await outside an asynchronous body");
      return "hosted_await(" + expression(node.expression, scope) + ").await?";
    }
    if ([syntax.JsxElement, syntax.JsxSelfClosingElement, syntax.JsxFragment].includes(node.kind)) {
      return jsx(node, scope);
    }
    if (node.kind === syntax.ArrayLiteralExpression) return "JsValue::from(" + array(node.elements, scope, true) + ")";
    if (node.kind === syntax.ObjectLiteralExpression) {
      const fields = node.properties.map((property) => objectProperty(property, scope));
      return "{ let object = Object::new(); " + fields.join(" ") + " JsValue::from(object) }";
    }
    if ([syntax.PropertyAccessExpression, syntax.ElementAccessExpression, syntax.CallExpression].includes(node.kind)) {
      return "(" + reference(node, scope) + ").map_or(JsValue::UNDEFINED, |(value, _)| value)";
    }
    if (node.kind === syntax.NewExpression) {
      return "{ let target = " + expression(node.expression, scope) + "; host_construct(&target, &("
        + array(node.arguments ?? [], scope) + "))? }";
    }
    if (node.kind === syntax.BinaryExpression) {
      const op = node.operatorToken.kind;
      if (op === syntax.CommaToken) {
        return "{ let _ = " + expression(node.left, scope) + "; " + expression(node.right, scope) + " }";
      }
      if (op === syntax.EqualsToken && assignmentPattern(node.left)) {
        const value = monotonic();
        return "{ " + put(value, expression(node.right, scope)) + " "
          + assignPattern(node.left, value, scope).join(" ") + " " + value + " }";
      }
      if (op === syntax.EqualsToken || compound.has(op)
          || [syntax.AmpersandAmpersandEqualsToken, syntax.BarBarEqualsToken, syntax.QuestionQuestionEqualsToken].includes(op)) {
        const binding = assignmentTarget(node.left, scope);
        const rhsName = op === syntax.EqualsToken && node.left.kind === syntax.Identifier ? node.left.text : "";
        const rhs = expression(node.right, scope, rhsName);
        if (op === syntax.EqualsToken) return "{ " + binding.setup + binding.write(rhs) + " }";
        if (compound.has(op)) {
          const value = "host_binary(" + string(compound.get(op)) + ", &old, &(" + rhs + "))?";
          return "{ " + binding.setup + "let old = " + binding.read + "; " + binding.write(value) + " }";
        }
        const test = op === syntax.QuestionQuestionEqualsToken ? "old.is_null() || old.is_undefined()"
          : (op === syntax.BarBarEqualsToken ? "!" : "") + "host_truth(&old)";
        return "{ " + binding.setup + "let old = " + binding.read + "; if " + test + " { "
          + binding.write(rhs) + " } else { old } }";
      }
      const left = expression(node.left, scope);
      const right = expression(node.right, scope);
      if ([syntax.AmpersandAmpersandToken, syntax.BarBarToken, syntax.QuestionQuestionToken].includes(op)) {
        const test = op === syntax.QuestionQuestionToken ? "left.is_null() || left.is_undefined()"
          : (op === syntax.BarBarToken ? "!" : "") + "host_truth(&left)";
        return "{ let left = " + left + "; if " + test + " { " + right + " } else { left } }";
      }
      if (!binary.has(op)) return fail("dynamic binary operator");
      return "host_binary(" + string(binary.get(op)) + ", &(" + left + "), &(" + right + "))?";
    }
    if (node.kind === syntax.ConditionalExpression) {
      return "(if host_truth(&(" + expression(node.condition, scope) + ")) { " + expression(node.whenTrue, scope)
        + " } else { " + expression(node.whenFalse, scope) + " })";
    }
    if (node.kind === syntax.PrefixUnaryExpression && unary.has(node.operator)) {
      return "host_unary(" + string(unary.get(node.operator)) + ", &(" + expression(node.operand, scope) + "))?";
    }
    if ([syntax.PrefixUnaryExpression, syntax.PostfixUnaryExpression].includes(node.kind)
        && [syntax.PlusPlusToken, syntax.MinusMinusToken].includes(node.operator)) {
      const binding = assignmentTarget(node.operand, scope);
      const operator = node.operator === syntax.PlusPlusToken ? "++" : "--";
      return "{ " + binding.setup + "let pair = host_update(" + string(operator) + ", &(" + binding.read + "))?; "
        + (node.kind === syntax.PostfixUnaryExpression ? "let _ = " + binding.write("pair.get(1)") + "; pair.get(0)"
          : binding.write("pair.get(1)")) + " }";
    }
    if (node.kind === syntax.TypeOfExpression) {
      if (node.expression.kind === syntax.Identifier && !scope.has(identifier(node.expression))) {
        return "host_typeof_binding(bindings, " + string(identifier(node.expression)) + ")?";
      }
      return 'host_unary("typeof", &(' + expression(node.expression, scope) + "))?";
    }
    return fail("expression " + syntax[node.kind]);
  }

  function returnValue(value, flow) {
    return flow === "iteration" ? "return Ok(IterationFlow::Return(" + value + "));"
      : "return Ok(" + value + ");";
  }

  function forOf(statement, outer, flow) {
    if (statement.awaitModifier || statement.initializer.kind !== syntax.VariableDeclarationList
        || !(statement.initializer.flags & (flags.Const | flags.Let))
        || statement.initializer.declarations.length !== 1) fail("for-of declaration");
    const [declaration] = statement.initializer.declarations;
    const writable = !(statement.initializer.flags & flags.Const);
    const head = new Map(outer);
    const iteration = new Map(outer);
    const headDeclarations = reserve(declaration.name, head, new Set(), writable);
    const iterationDeclarations = reserve(declaration.name, iteration, new Set(), writable);
    const iterator = monotonic();
    const item = monotonic();
    const outcome = monotonic();
    const statements = statement.statement.kind === syntax.Block ? statement.statement.statements : [statement.statement];
    return [
      "{",
      ...headDeclarations,
      put(iterator, "host_iter(&(" + expression(statement.expression, head) + "))?"),
      "loop {",
      put(item, "host_iter_step(&" + iterator + ", true)?"),
      "if host_iter_done(&" + iterator + ") { break; }",
      ...scopedWork(outcome, "IterationFlow", [
        ...iterationDeclarations,
        ...declare(declaration.name, item, iteration),
        ...block(statements, iteration, "iteration", "iteration"),
        "Ok(IterationFlow::Next)",
      ]),
      "match " + outcome + " {",
      "Ok(IterationFlow::Next | IterationFlow::Continue) => {}",
      "Ok(IterationFlow::Break) => { host_iter_close(&" + iterator + ")?; break; }",
      "Ok(IterationFlow::Return(value)) => { host_iter_close(&" + iterator + ")?; " + returnValue("value", flow) + " }",
      "Err(error) => { let _ = host_iter_close(&" + iterator + "); return Err(error); }",
      "}",
      "}",
      "}",
    ];
  }

  function replayLoopExit(action, looping) {
    if (looping === "iteration") return "return Ok(IterationFlow::" + action + ");";
    if (looping === "rust") return action.toLowerCase() + ";";
    return "unreachable!();";
  }

  function regularLoop(statement, outer, flow) {
    const scope = new Map(outer);
    const lines = ["{"];
    const renew = [];
    const classic = statement.kind === syntax.ForStatement;
    if (classic && statement.initializer?.kind === syntax.VariableDeclarationList) {
      const mutableBinding = !!(statement.initializer.flags & flags.Let);
      if (!mutableBinding && !(statement.initializer.flags & flags.Const)) fail("var loop declaration");
      const declarations = new Set();
      for (const row of statement.initializer.declarations) {
        lines.push(...reserve(row.name, scope, declarations, mutableBinding, false, mutableBinding));
      }
      for (const row of statement.initializer.declarations) {
        lines.push(...declare(row.name, row.initializer ? expression(row.initializer, scope) : "JsValue::UNDEFINED", scope));
      }
      if (mutableBinding) {
        for (const name of declarations) {
          const binding = scope.get(name);
          renew.push(binding + " = " + binding + ".next_iteration();");
        }
        lines.push(...renew);
      }
    } else if (classic && statement.initializer) {
      lines.push("let _ = " + expression(statement.initializer, scope) + ";");
    }
    const condition = classic ? statement.condition : statement.expression;
    const guard = condition ? "if !host_truth(&(" + expression(condition, scope) + ")) { break; }" : null;
    const body = statement.statement.kind === syntax.Block ? statement.statement.statements : [statement.statement];
    const outcome = monotonic();
    lines.push("loop {");
    if (classic && guard) lines.push(guard);
    lines.push(...scopedWork(outcome, "IterationFlow", [...block(body, scope, "iteration", "iteration"), "Ok(IterationFlow::Next)"]),
      "match " + outcome + " {",
      "Ok(IterationFlow::Next | IterationFlow::Continue) => {}",
      "Ok(IterationFlow::Break) => break,",
      "Ok(IterationFlow::Return(value)) => { " + returnValue("value", flow) + " }",
      "Err(error) => return Err(error),",
      "}",
      ...renew);
    if (classic && statement.incrementor) lines.push("let _ = " + expression(statement.incrementor, scope) + ";");
    if (!classic) lines.push(guard);
    lines.push("}", "}");
    return lines;
  }

  function tryStatement(statement, scope, flow, looping) {
    const innerLoop = looping ? "iteration" : null;
    let result = monotonic();
    const lines = ["{", ...scopedWork(result, "IterationFlow", [
      ...block(statement.tryBlock.statements, scope, "iteration", innerLoop), "Ok(IterationFlow::Next)",
    ])];
    if (statement.catchClause) {
      const error = monotonic();
      const handled = monotonic();
      const caught = new Map(scope);
      const binding = statement.catchClause.variableDeclaration;
      const setup = binding ? [...reserve(binding.name, caught, new Set(), true), ...declare(binding.name, error, caught)] : [];
      const next = monotonic();
      lines.push("let " + next + " = match " + result + " {",
        "Err(" + error + ") => {",
        ...scopedWork(handled, "IterationFlow", [
          ...setup,
          ...block(statement.catchClause.block.statements, caught, "iteration", innerLoop),
          "Ok(IterationFlow::Next)",
        ]),
        handled,
        "}",
        "other => other,",
        "};");
      result = next;
    }
    if (statement.finallyBlock) {
      const finished = monotonic();
      const next = monotonic();
      lines.push(...scopedWork(finished, "IterationFlow", [
        ...block(statement.finallyBlock.statements, scope, "iteration", innerLoop), "Ok(IterationFlow::Next)",
      ]),
        "let " + next + " = match " + finished + " { Ok(IterationFlow::Next) => " + result + ", other => other };");
      result = next;
    }
    lines.push("match " + result + " {",
      "Ok(IterationFlow::Next) => {}",
      "Ok(IterationFlow::Break) => { " + replayLoopExit("Break", looping) + " }",
      "Ok(IterationFlow::Continue) => { " + replayLoopExit("Continue", looping) + " }",
      "Ok(IterationFlow::Return(value)) => { " + returnValue("value", flow) + " }",
      "Err(error) => return Err(error),",
      "}",
      "}");
    return lines;
  }

  function block(statements, outer, flow = null, looping = null, moduleScope = false) {
    const scope = new Map(outer);
    const lines = [];
    const declarations = new Set();
    for (const statement of statements) {
      if (statement.kind === syntax.FunctionDeclaration) {
        lines.push(...reserve(statement.name, scope, declarations, true, moduleScope));
        continue;
      }
      if (statement.kind !== syntax.VariableStatement) continue;
      if (!(statement.declarationList.flags & (flags.Const | flags.Let))) fail("var declaration");
      for (const row of statement.declarationList.declarations) {
        lines.push(...reserve(row.name, scope, declarations, !(statement.declarationList.flags & flags.Const), moduleScope));
      }
    }
    for (const statement of statements) {
      if (statement.kind !== syntax.FunctionDeclaration) continue;
      if (!statement.body) fail("function declaration without a body");
      lines.push(...declare(statement.name, generatedFunction(statement, scope, identifier(statement.name), true), scope));
    }
    for (const statement of statements) {
      if (statement.kind === syntax.ReturnStatement) {
        lines.push(returnValue(statement.expression ? expression(statement.expression, scope) : "JsValue::UNDEFINED", flow));
      } else if (statement.kind === syntax.ExpressionStatement) {
        lines.push("let _ = " + expression(statement.expression, scope) + ";");
      } else if (statement.kind === syntax.ThrowStatement) {
        lines.push("return Err(" + expression(statement.expression, scope) + ");");
      } else if (statement.kind === syntax.Block) {
        lines.push("{", ...block(statement.statements, scope, flow, looping), "}");
      } else if (statement.kind === syntax.IfStatement) {
        const arm = (node) => block(node.kind === syntax.Block ? node.statements : [node], scope, flow, looping);
        const test = expression(statement.expression, scope);
        lines.push("if host_truth(&(" + test + ")) {", ...arm(statement.thenStatement), "}");
        if (statement.elseStatement) lines.push("else {", ...arm(statement.elseStatement), "}");
      } else if (statement.kind === syntax.VariableStatement) {
        for (const row of statement.declarationList.declarations) {
          const inferred = row.name.kind === syntax.Identifier ? row.name.text : "";
          lines.push(...declare(row.name, row.initializer ? expression(row.initializer, scope, inferred) : "JsValue::UNDEFINED", scope));
        }
      } else if (statement.kind === syntax.ForOfStatement) {
        lines.push(...forOf(statement, scope, flow));
      } else if ([syntax.ForStatement, syntax.DoStatement].includes(statement.kind)) {
        lines.push(...regularLoop(statement, scope, flow));
      } else if (statement.kind === syntax.TryStatement) {
        lines.push(...tryStatement(statement, scope, flow, looping));
      } else if (statement.kind === syntax.WhileStatement) {
        const statements = statement.statement.kind === syntax.Block ? statement.statement.statements : [statement.statement];
        lines.push("while host_truth(&(" + expression(statement.expression, scope) + ")) {",
          ...block(statements, scope, flow, "rust"), "}");
      } else if ([syntax.BreakStatement, syntax.ContinueStatement].includes(statement.kind)) {
        if (statement.label || !looping) fail("labelled or non-loop exit");
        const action = statement.kind === syntax.BreakStatement ? "Break" : "Continue";
        lines.push(looping === "iteration" ? "return Ok(IterationFlow::" + action + ");" : action.toLowerCase() + ";");
      } else if (![syntax.EmptyStatement, syntax.FunctionDeclaration, syntax.TypeAliasDeclaration,
                    syntax.InterfaceDeclaration].includes(statement.kind)) {
        fail("statement " + syntax[statement.kind]);
      }
    }
    return lines;
  }

  function moduleImport(statement) {
    if (statement.moduleSpecifier.kind !== syntax.StringLiteral || statement.attributes) {
      fail("module specifier or import attributes");
    }
    const clause = statement.importClause;
    if (clause?.isTypeOnly) fail("type-only module import");
    const lines = [put("namespace", "host_dependency(bindings, " + string(statement.moduleSpecifier.text) + ")?")];
    const link = (from, to, whole = false) =>
      "host_import_local(bindings, &namespace, " + string(from) + ", " + string(to) + ", " + whole + ")?;";
    if (clause?.name) lines.push(link("default", identifier(clause.name)));
    const named = clause?.namedBindings;
    if (named?.kind === syntax.NamespaceImport) lines.push(link("", identifier(named.name), true));
    if (named?.kind === syntax.NamedImports) {
      for (const entry of named.elements) {
        if (!entry.isTypeOnly) lines.push(link(entry.propertyName?.text ?? identifier(entry.name), identifier(entry.name)));
      }
      if (!clause.name && lines.length === 1 && named.elements.length !== 0) fail("type-only named imports");
    }
    return [...lines, "Ok(JsValue::UNDEFINED)"];
  }

  if (!moduleStatement && (!node.body || node.asteriskToken || node.modifiers?.some((modifier) =>
    ![syntax.ExportKeyword, syntax.DefaultKeyword, syntax.AsyncKeyword].includes(modifier.kind)))) {
    fail("generator or unsupported function");
  }
  if (!name) fail("unnamed browser function");
  const environment = new Map([[receiverKey, "this_value"]]);
  const importModule = moduleStatement?.kind === syntax.ImportDeclaration;
  const lines = importModule ? moduleImport(moduleStatement)
    : moduleStatement ? [...block([moduleStatement], environment, null, null, true), "Ok(JsValue::UNDEFINED)"]
      : callable(node, environment);
  const body = !moduleStatement && asynchronous(node) ? [
    "let arguments: Array = arguments.clone();",
    "let owned_bindings: Object = bindings.clone();",
    "Ok(hosted_async(async move {",
    "let bindings = &owned_bindings;",
    ...lines,
    "}))",
  ] : lines;
  const digest = createHash("sha256").update(path + ":" + (source.start ?? source.begin) + ":" + name).digest("hex");
  const symbol = "hosted_browser_" + digest.slice(0, 20);
  return {
    row: { path, name, symbol, begin: source.begin, end: source.end,
      source_sha256: createHash("sha256").update(source.source).digest("hex"),
      module_initializer: !!moduleStatement,
      dependency_specifier: importModule ? moduleStatement.moduleSpecifier.text : undefined,
      module_bindings: moduleStatement?.declarationList?.declarations.flatMap((entry) => bindingNames(entry.name)) ?? [] },
    rust: ["#[wasm_bindgen]", "pub fn " + symbol + "(arguments: &Array, bindings: &Object, this_value: JsValue) -> Result<JsValue, JsValue> {",
      ...body.map((line) => "    " + line), "}", ""].join("\n"),
  };
}
