import { execFileSync } from "node:child_process";
import { createHash } from "node:crypto";
import { existsSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { createRequire, stripTypeScriptTypes } from "node:module";
import { dirname, resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { HostUnrepresented, hostedFunction } from "./browser_host_lowering.mjs";

const [root, revision, output, wasmOutput] = process.argv.slice(2);
if (!root || !revision || !output) {
  throw new Error("Usage node batch_browser.mjs REPOSITORY REVISION OUTPUT [WASM_SOURCE]");
}
const repo = resolve(root);
const web = resolve(repo, "web");
const importer = createRequire(resolve(web, "package.json"));
const compiler = (name) => import(pathToFileURL(importer.resolve(name)).href);
const { API } = await compiler("typescript/unstable/sync");
const { SyntaxKind: syntax, NodeFlags } = await compiler("typescript/unstable/ast");
const tsVersion = importer("typescript/package.json").version;
const git = (...args) => execFileSync("git", ["-C", repo, ...args], { encoding: "utf8" });
const commit = git("rev-parse", "--verify", revision + "^{commit}").trim();
const hash = (value) => createHash("sha256").update(value).digest("hex");
const rustTypes = { number: "f64", boolean: "bool", string: "String" };
const isArray = (kind) => typeof kind === "string" && kind.startsWith("array:");
const elementKind = (kind) => kind.slice("array:".length);
const rustType = (kind) => isArray(kind) ? `Vec<${rustType(elementKind(kind))}>` : rustTypes[kind];
const copiesByValue = (kind) => kind === "number" || kind === "boolean";

function exactBrowserSource() {
  const reader = resolve(output, "reader", commit);
  const entries = git("ls-tree", "-r", "-z", commit, "web/src", "web/tsconfig.json", "web/package.json")
    .split("\u0000").filter(Boolean).map((row) => {
      const [metadata, path] = row.split("\t");
      const [mode, kind, oid] = metadata.split(" ");
      if (kind !== "blob" || mode === "120000" || !path.startsWith("web/") || path.split("/").includes("..")) {
        throw new Error(`Unexpected tracked browser entry ${path}`);
      }
      return { path, oid };
    });
  const payload = execFileSync("git", ["-C", repo, "cat-file", "--batch"], {
    input: entries.map((entry) => entry.oid + "\n").join(""), maxBuffer: 64 * 1024 * 1024,
  });
  let offset = 0;
  for (const entry of entries) {
    const marker = payload.indexOf(10, offset);
    const [oid, type, size] = payload.toString("ascii", offset, marker).split(" ");
    if (oid !== entry.oid || type !== "blob" || !Number.isSafeInteger(Number(size))) {
      throw new Error(`Cannot read exact browser source ${entry.path}`);
    }
    const bytes = payload.subarray(marker + 1, marker + 1 + Number(size));
    const path = resolve(reader, entry.path);
    mkdirSync(dirname(path), { recursive: true });
    if (!existsSync(path) || !readFileSync(path).equals(bytes)) writeFileSync(path, bytes);
    offset = marker + bytes.length + 2;
  }
  return {
    reader,
    paths: entries.map((entry) => entry.path).filter((path) => /\.tsx?$/.test(path) && !path.includes("/generated/")),
  };
}

const { reader, paths } = exactBrowserSource();

class Unsupported extends Error {}

function annotation(node, aliases, resolving = new Set()) {
  if (node?.kind === syntax.TypeOperator && node.operator === syntax.ReadonlyKeyword) {
    return annotation(node.type, aliases, resolving);
  }
  if (node?.kind === syntax.ArrayType) {
    const element = annotation(node.elementType, aliases, resolving);
    if (isArray(element)) throw new Unsupported("nested browser array annotation");
    return `array:${element}`;
  }
  if (node?.kind === syntax.TypeReference && !node.typeArguments?.length) {
    const name = nameOf(node.typeName);
    if (aliases.has(name) && !resolving.has(name)) {
      return annotation(aliases.get(name), aliases, new Set([...resolving, name]));
    }
  }
  if (node?.kind === syntax.UnionType && node.types.length > 0) {
    const variants = node.types.map((type) => annotation(type, aliases, resolving));
    if (variants.every((kind) => kind === variants[0])) return variants[0];
    throw new Unsupported("heterogeneous type union");
  }
  if (node?.kind === syntax.LiteralType) {
    const literal = node.literal.kind;
    if (literal === syntax.StringLiteral) return "string";
    if (literal === syntax.NumericLiteral) return "number";
    if (literal === syntax.TrueKeyword || literal === syntax.FalseKeyword) return "boolean";
  }
  const names = {
    [syntax.NumberKeyword]: "number",
    [syntax.BooleanKeyword]: "boolean",
    [syntax.StringKeyword]: "string",
  };
  const result = names[node?.kind];
  if (!result) throw new Unsupported("nonprimitive type annotation");
  return result;
}

function nameOf(node) {
  if (!node || node.kind !== syntax.Identifier || !/^[A-Za-z_][A-Za-z0-9_]*$/.test(node.text)) {
    throw new Unsupported("nonportable binding name");
  }
  return node.text;
}

function rustString(value) {
  let escaped = '"';
  for (const char of value) {
    const point = char.codePointAt(0);
    if (point >= 0xd800 && point <= 0xdfff) throw new Unsupported("unpaired UTF-16 surrogate");
    if (char === '"' || char === "\\") escaped += "\\" + char;
    else if (point < 32 || point === 127) escaped += "\\u{" + point.toString(16) + "}";
    else escaped += char;
  }
  return escaped + '"';
}

function literal(value, kind) {
  if (isArray(kind)) {
    if (!Array.isArray(value)) throw new Unsupported("literal differs from its declared array type");
    if (value.length === 0) return `Vec::<${rustType(elementKind(kind))}>::new()`;
    return `vec![${value.map((item) => literal(item, elementKind(kind))).join(", ")}]`;
  }
  if (typeof value !== kind) throw new Unsupported("literal differs from its declared type");
  if (kind === "string") return `String::from(${rustString(value)})`;
  if (kind === "boolean") return String(value);
  if (Number.isNaN(value)) return "f64::NAN";
  if (value === Infinity) return "f64::INFINITY";
  if (value === -Infinity) return "f64::NEG_INFINITY";
  if (Object.is(value, -0)) return "-0.0_f64";
  return `${value}_f64`;
}

function requireType(value, kind) {
  if (value.kind !== kind) throw new Unsupported("implicit JavaScript coercion");
  return value.code;
}

function javascriptMethod(node, names) {
  const member = node.expression;
  if (member.kind !== syntax.PropertyAccessExpression || node.questionDotToken || member.questionDotToken) {
    throw new Unsupported("dynamic browser call");
  }
  const method = nameOf(member.name);
  const receiver = expression(member.expression, names);
  if (isArray(receiver.kind)) return javascriptArrayMethod(node, names, receiver, method);
  const target = requireType(receiver, "string");
  const args = node.arguments.map((arg) => requireType(expression(arg, names), "string"));
  if (method === "replaceAll" && args.length === 2 && node.arguments[0].kind === syntax.StringLiteral
      && node.arguments[0].text && node.arguments[1].kind === syntax.StringLiteral
      && !node.arguments[1].text.includes("$")) {
    return { kind: "string", code: `(${target}).replace(&*(${args[0]}), &*(${args[1]}))` };
  }
  const functions = { startsWith: "starts_with", endsWith: "ends_with", includes: "contains" };
  if (args.length === 1 && functions[method]) {
    return { kind: "boolean", code: `(${target}).${functions[method]}(&*(${args[0]}))` };
  }
  if ((method === "toLowerCase" || method === "toUpperCase") && args.length === 0) {
    return { kind: "string", code: `ascii_${method === "toLowerCase" ? "lower" : "upper"}(${target})?` };
  }
  if (method === "trim" && args.length === 0) {
    return { kind: "string", code: `(${target}).trim_matches(js_whitespace).to_owned()` };
  }
  throw new Unsupported(`method ${method}`);
}

function javascriptArrayMethod(node, names, receiver, method) {
  const { code: target, kind } = receiver;
  const item = elementKind(kind);
  if (["some", "every", "map", "filter", "findIndex"].includes(method) && node.arguments.length === 1) {
    const callback = node.arguments[0];
    if (callback.kind !== syntax.ArrowFunction || callback.body.kind === syntax.Block
        || callback.parameters.length < 1 || callback.parameters.length > 2
        || callback.parameters.some((arg) => arg.dotDotDotToken || arg.initializer || arg.questionToken)) {
      throw new Unsupported("array callback signature");
    }
    const local = new Map(names);
    const element = nameOf(callback.parameters[0].name);
    local.set(element, item);
    const index = callback.parameters.length === 2 ? nameOf(callback.parameters[1].name) : null;
    if (index === element) throw new Unsupported("duplicate array callback bindings");
    if (index !== null) local.set(index, "number");
    const result = expression(callback.body, local);
    const counter = index === null ? "" : `let js_${index} = index as f64;`;
    const iteration = receiver.place ? `${receiver.place}.iter().cloned()` : `(${target}).into_iter()`;
    const binding = index !== null || method === "findIndex"
      ? `(index, js_${element}) in ${iteration}.enumerate()`
      : `js_${element} in ${iteration}`;
    if (method === "map" || method === "filter") {
      if (isArray(result.kind)) throw new Unsupported("nested browser array result");
      const append = method === "map" ? `output.push(${result.code});`
        : `if ${requireType(result, "boolean")} { output.push(js_${element}); }`;
      return {
        kind: method === "map" ? `array:${result.kind}` : kind,
        code: `{ let mut output = Vec::new(); for ${binding} {
          ${counter} ${append} } output }`,
      };
    }
    const condition = requireType(result, "boolean");
    if (method === "findIndex") {
      return {
        kind: "number",
        code: `{ let mut found = -1.0_f64; for ${binding} {
          ${counter} if ${condition} { found = index as f64; break; } } found }`,
      };
    }
    const wanted = method === "some";
    return {
      kind: "boolean",
      code: `{ let mut matched = ${!wanted}; for ${binding} {
        ${counter} if ${wanted ? "" : "!"}(${condition}) { matched = ${wanted}; break; } } matched }`,
    };
  }
  if ((method === "indexOf" || method === "includes") && node.arguments.length === 1) {
    const value = requireType(expression(node.arguments[0], names), item);
    const array = receiver.place ? `&${receiver.place}` : target;
    if (method === "indexOf") {
      return { kind: "number", code: `{ let array = ${array}; let needle = ${value};
        array.iter().position(|item| item == &needle).map_or(-1.0, |index| index as f64) }` };
    }
    const nan = item === "number" ? " || (item.is_nan() && needle.is_nan())" : "";
    return { kind: "boolean", code: `{ let array = ${array}; let needle = ${value};
      array.iter().any(|item| item == &needle${nan}) }` };
  }
  if (method === "slice" && node.arguments.length >= 1 && node.arguments.length <= 2) {
    const [start, stop] = node.arguments.map((value) => requireType(expression(value, names), "number"));
    return { kind, code: `js_slice(${target}, ${start}, ${stop ? `Some(${stop})` : "None"})` };
  }
  if (method === "sort" && node.arguments.length === 0 && item === "string"
      && node.expression.expression.kind === syntax.ArrayLiteralExpression) {
    return { kind, code: `{ let mut array = ${target};
      array.sort_by(|left, right| left.encode_utf16().cmp(right.encode_utf16())); array }` };
  }
  throw new Unsupported(`array method ${method}`);
}

function binary(node, names) {
  const left = expression(node.left, names);
  const right = expression(node.right, names);
  const operator = node.operatorToken.getText();
  if (left.kind !== right.kind) throw new Unsupported("mixed operand types");
  if (isArray(left.kind)) throw new Unsupported("JavaScript array identity or coercion");
  if (["===", "!=="].includes(operator)) {
    return { kind: "boolean", code: `(${left.code} ${operator === "===" ? "==" : "!="} ${right.code})` };
  }
  if (["<", "<=", ">", ">="].includes(operator)) {
    if (left.kind === "string") {
      const comparison = { "<": "is_lt", "<=": "is_le", ">": "is_gt", ">=": "is_ge" };
      return { kind: "boolean", code: `(${left.code}).encode_utf16().cmp((${right.code}).encode_utf16()).${comparison[operator]}()` };
    }
    return { kind: "boolean", code: `(${left.code} ${operator} ${right.code})` };
  }
  if (left.kind === "number" && ["+", "-", "*", "/", "%"].includes(operator)) {
    return { kind: "number", code: `(${left.code} ${operator} ${right.code})` };
  }
  if (left.kind === "string" && operator === "+") {
    return { kind: "string", code: `(${left.code} + &(${right.code}))` };
  }
  if (left.kind === "boolean" && ["&&", "||"].includes(operator)) {
    return { kind: "boolean", code: `(${left.code} ${operator} ${right.code})` };
  }
  throw new Unsupported(`operator ${operator}`);
}

function expression(node, names) {
  if (!node) throw new Unsupported("expression without a value");
  switch (node.kind) {
    case syntax.Identifier: {
      const name = nameOf(node);
      const kind = names.get(name);
      if (!kind) throw new Unsupported("external browser name");
      const code = `js_${name}`;
      return { kind, code: copiesByValue(kind) ? code : code + ".clone()", place: code };
    }
    case syntax.TrueKeyword:
    case syntax.FalseKeyword:
      return { kind: "boolean", code: String(node.kind === syntax.TrueKeyword) };
    case syntax.StringLiteral:
      return { kind: "string", code: literal(node.text, "string") };
    case syntax.NumericLiteral:
      return { kind: "number", code: literal(Number(node.text), "number") };
    case syntax.ArrayLiteralExpression: {
      let item;
      const entries = [];
      for (const entry of node.elements) {
        const spread = entry.kind === syntax.SpreadElement;
        const value = expression(spread ? entry.expression : entry, names);
        const candidate = spread ? elementKind(requireArray(value)) : value.kind;
        if (item && item !== candidate || isArray(candidate)) throw new Unsupported("mixed array literal items");
        item = candidate;
        entries.push(`array.${spread ? "extend" : "push"}(${value.code});`);
      }
      if (!item) throw new Unsupported("untyped empty array");
      return { kind: `array:${item}`, code: `{ let mut array = Vec::new(); ${entries.join(" ")} array }` };
    }
    case syntax.ElementAccessExpression: {
      if (node.questionDotToken) throw new Unsupported("optional array indexing");
      const array = expression(node.expression, names);
      const kind = elementKind(requireArray(array));
      const index = requireType(expression(node.argumentExpression, names), "number");
      return { kind, code: `js_array_item(&(${array.place ?? array.code}), ${index})?` };
    }
    case syntax.ParenthesizedExpression:
      return expression(node.expression, names);
    case syntax.CallExpression:
      return javascriptMethod(node, names);
    case syntax.BinaryExpression:
      return binary(node, names);
    case syntax.ConditionalExpression: {
      const decision = requireType(expression(node.condition, names), "boolean");
      const yes = expression(node.whenTrue, names);
      const no = requireType(expression(node.whenFalse, names), yes.kind);
      return { kind: yes.kind, code: `(if ${decision} { ${yes.code} } else { ${no} })` };
    }
    case syntax.PrefixUnaryExpression: {
      const operand = expression(node.operand, names);
      if (node.operator === syntax.ExclamationToken) {
        return { kind: "boolean", code: `!(${requireType(operand, "boolean")})` };
      }
      if (node.operator === syntax.MinusToken || node.operator === syntax.PlusToken) {
        return { kind: "number", code: `${node.operator === syntax.MinusToken ? "-" : ""}(${requireType(operand, "number")})` };
      }
      break;
    }
    case syntax.PropertyAccessExpression:
      if (node.name.text === "length" && !node.questionDotToken) {
        const receiver = expression(node.expression, names);
        const length = isArray(receiver.kind) ? `(${receiver.place ?? receiver.code}).len()`
          : `(${requireType(receiver, "string")}).encode_utf16().count()`;
        return { kind: "number", code: `(${length} as f64)` };
      }
      break;
  }
  throw new Unsupported(`expression ${syntax[node.kind]}`);
}

function requireArray(value) {
  if (!isArray(value.kind)) throw new Unsupported("expected a dense typed browser array");
  return value.kind;
}

function block(statements, names, returns, aliases, prefix = "    ") {
  const lines = [];
  let complete = false;
  for (const statement of statements) {
    if (complete) throw new Unsupported("unreachable statement");
    if (statement.kind === syntax.ReturnStatement) {
      const result = expression(statement.expression, names);
      returns.kind ??= result.kind;
      lines.push(`${prefix}return Some(${requireType(result, returns.kind)});`);
      complete = true;
    } else if (statement.kind === syntax.IfStatement) {
      const condition = requireType(expression(statement.expression, names), "boolean");
      const statementsOf = (arm) => arm.kind === syntax.Block ? arm.statements : [arm];
      const yes = block(statementsOf(statement.thenStatement), new Map(names), returns, aliases, prefix + "    ");
      const no = statement.elseStatement && block(statementsOf(statement.elseStatement), new Map(names), returns, aliases, prefix + "    ");
      lines.push(`${prefix}if ${condition} {`, ...yes.lines, prefix + "}");
      if (no) lines.push(prefix + "else {", ...no.lines, prefix + "}");
      complete = !!no && yes.complete && no.complete;
    } else if (statement.kind === syntax.VariableStatement && statement.declarationList.flags & NodeFlags.Const) {
      for (const declaration of statement.declarationList.declarations) {
        const name = nameOf(declaration.name);
        if (names.has(name)) throw new Unsupported("rebound local declaration");
        const value = expression(declaration.initializer, names);
        if (declaration.type) requireType(value, annotation(declaration.type, aliases));
        names.set(name, value.kind);
        lines.push(`${prefix}let js_${name} = ${value.code};`);
      }
    } else {
      throw new Unsupported(`statement ${syntax[statement.kind]}`);
    }
  }
  return { lines, complete };
}

function sourceLocation(node, file, original) {
  const source = node.getText(file);
  const start = original.indexOf(source);
  if (start < 0 || original.lastIndexOf(source) !== start) return null;
  const begin = original.slice(0, start).split("\n").length;
  return { source, start, begin, end: begin + source.split("\n").length - 1 };
}

function emit(node, path, aliases, location) {
  if (!node.body || node.asteriskToken || node.typeParameters
      || node.modifiers?.some((modifier) => modifier.kind !== syntax.ExportKeyword)) {
    throw new Unsupported("browser function signature");
  }
  const name = nameOf(node.name);
  const returns = { kind: node.type ? annotation(node.type, aliases) : null };
  const params = new Map();
  for (const parameter of node.parameters) {
    if (parameter.dotDotDotToken || parameter.questionToken || parameter.initializer) {
      throw new Unsupported("rest, optional, or default parameter");
    }
    params.set(nameOf(parameter.name), annotation(parameter.type, aliases));
  }
  if (params.size > 4) throw new Unsupported("argument count");
  const rendered = block(node.body.statements, new Map(params), returns, aliases);
  if (!rendered.complete) throw new Unsupported("implicit return");
  const symbol = "browser_" + hash(path + ":" + name).slice(0, 18);
  const declaration = [...params].map(([key, kind]) => `js_${key}: ${rustType(kind)}`).join(", ");
  const rust = [`pub fn ${symbol}(${declaration}) -> Option<${rustType(returns.kind)}> {`, ...rendered.lines, "}"].join("\n");
  if (!location) throw new Unsupported("ambiguous source location");
  const { source, begin, end } = location;
  return { path, name, symbol, source, begin, end, source_sha256: hash(source), params, returns: returns.kind, rust };
}

function samples(kind) {
  if (isArray(kind)) {
    const items = samples(elementKind(kind));
    return [[], [items[0]], items.slice(0, 3), items.slice(1, 3), items.slice(1).reverse()];
  }
  if (kind === "boolean") return [false, true];
  if (kind === "number") return [0, -0, 1, -1, 2.5, NaN, Infinity, -Infinity];
  return ["", "a", "abc/replay~1", " Åß😀 ", "\r\n", "ABC", "\u0085", "\uFEFF"];
}

function differential(unit) {
  const source = unit.source.replace(/^export\s+/u, "");
  const javascript = stripTypeScriptTypes(source, { mode: "strip" });
  const run = new Function(javascript + `\nreturn ${unit.name};`)();
  const kinds = [...unit.params.values()];
  const domains = kinds.map(samples);
  const vectors = [[]];
  for (const domain of domains) {
    const choices = vectors.splice(0, vectors.length);
    vectors.push(...choices.flatMap((left) => domain.map((value) => [...left, value])));
  }
  const tests = [`    #[test]\n    fn compare_${unit.symbol}() {`, "        let mut executed = 0;"];
  for (const sample of vectors.slice(0, 96)) {
    const arguments_ = sample.map((value, i) => literal(value, kinds[i]));
    const value = run(...sample);
    const call = `${unit.symbol}(${arguments_.join(", ")})`;
    if (value === undefined) {
      tests.push(`        assert!(${call}.is_none());`);
      continue;
    }
    const expected = literal(value, unit.returns);
    const asciiOnly = (value) => Array.isArray(value) ? value.every(asciiOnly)
      : typeof value !== "string" || !/[^\u0000-\u007f]/u.test(value);
    const mayFallBack = unit.rust.includes("ascii_") && !sample.every(asciiOnly);
    tests.push(mayFallBack ? `        if let Some(actual) = ${call} {`
      : `        { let actual = ${call}.expect("represented JavaScript input");`);
    if (unit.returns === "number") {
      tests.push(Number.isNaN(value) ? "            assert!(actual.is_nan());"
        : `            assert_eq!(actual.to_bits(), (${expected}).to_bits());`);
    } else if (unit.returns === "array:number") {
      tests.push(`            let expected = ${expected};`,
        "            assert_eq!(actual.len(), expected.len());",
        "            for (actual, expected) in actual.iter().zip(expected) {",
        "                assert!(if expected.is_nan() { actual.is_nan() } else { actual.to_bits() == expected.to_bits() });",
        "            }");
    } else {
      tests.push(`            assert_eq!(actual, ${expected});`);
    }
    tests.push("            executed += 1;", "        }");
  }
  tests.push("        assert!(executed > 0);", "    }");
  return { tests, cases: Math.min(96, vectors.length) };
}

const support = String.raw`
fn ascii_lower(value: String) -> Option<String> {
    value.is_ascii().then(|| value.to_ascii_lowercase())
}
fn ascii_upper(value: String) -> Option<String> {
    value.is_ascii().then(|| value.to_ascii_uppercase())
}
fn js_whitespace(point: char) -> bool {
    matches!(point, '\u{9}'..='\u{d}' | ' ' | '\u{a0}' | '\u{1680}'
        | '\u{2000}'..='\u{200a}' | '\u{2028}' | '\u{2029}' | '\u{202f}'
        | '\u{205f}' | '\u{3000}' | '\u{feff}')
}
fn js_array_item<T: Clone>(values: &[T], index: f64) -> Option<T> {
    if index >= 0.0 && index.fract() == 0.0 { values.get(index as usize).cloned() } else { None }
}
fn js_slice<T: Clone>(values: Vec<T>, start: f64, end: Option<f64>) -> Vec<T> {
    let len = values.len();
    let position = |value: f64| {
        if value < 0.0 { (len as f64 + value.trunc()) as usize } else { (value as usize).min(len) }
    };
    let start = position(start);
    let end = end.map_or(len, position).max(start);
    values[start..end].to_vec()
}
`;

const readerWeb = resolve(reader, "web");
const api = new API({ cwd: readerWeb });
const emitted = [];
const blocked = [];
const hosted = [];
const hostedBlocked = [];
const host = (node, path, location, name, moduleStatement) => {
  if (!location) return;
  try {
    hosted.push(hostedFunction(syntax, NodeFlags, node, path, location, name, moduleStatement));
  } catch (error) {
    if (!(error instanceof HostUnrepresented)) throw error;
    hostedBlocked.push({ path, name, begin: location.begin, end: location.end, reason: error.message });
  }
};
try {
  const snapshot = api.updateSnapshot({ openFiles: paths.map((path) => resolve(reader, path)) });
  const project = snapshot.getProject(resolve(readerWeb, "tsconfig.json"));
  if (!project) throw new Error("TypeScript could not load the pinned browser project");
  for (const path of paths) {
    const file = project.program.getSourceFile(resolve(reader, path));
    if (!file) throw new Error(`TypeScript did not read ${path}`);
    const original = readFileSync(resolve(reader, path), "utf8");
    const aliases = new Map(file.statements
      .filter((node) => node.kind === syntax.TypeAliasDeclaration && !node.typeParameters?.length)
      .map((node) => [node.name.text, node.type]));
    for (const node of file.statements) {
      if ((node.kind === syntax.VariableStatement && !node.modifiers?.some((modifier) => modifier.kind === syntax.DeclareKeyword))
          || node.kind === syntax.ExpressionStatement || node.kind === syntax.ImportDeclaration) {
        const location = sourceLocation(node, file, original);
        if (location) host(node, path, location, "initialize_" + location.begin, node);
      }
      if (node.kind === syntax.VariableStatement && node.declarationList.flags & NodeFlags.Const
          && node.declarationList.declarations.length === 1) {
        const [declaration] = node.declarationList.declarations;
        if (declaration.name.kind === syntax.Identifier && declaration.initializer?.kind === syntax.ArrowFunction) {
          host(declaration.initializer, path, sourceLocation(node, file, original), declaration.name.text);
        }
      }
      if (node.kind !== syntax.FunctionDeclaration) continue;
      const location = sourceLocation(node, file, original);
      try {
        const unit = emit(node, path, aliases, location);
        emitted.push({ unit, proof: differential(unit) });
      } catch (error) {
        if (!(error instanceof Unsupported)) throw error;
        blocked.push({ path, name: node.name?.text, reason: error.message,
          begin: location?.begin, end: location?.end });
        host(node, path, location, node.name?.text);
      }
    }
  }
} finally {
  api[Symbol.dispose]?.();
}
const src = resolve(output, "src");
mkdirSync(src, { recursive: true });
const body = [
  "#![allow(unused_parens, dead_code, non_snake_case)]", support, ...emitted.map(({ unit }) => unit.rust),
  "#[cfg(test)]\nmod checks {\n    use super::*;",
  ...emitted.flatMap(({ proof }) => proof.tests), "}", "",
].join("\n");
writeFileSync(resolve(src, "lib.rs"), body);
writeFileSync(resolve(output, "Cargo.toml"), '[package]\nname = "quorune-browser-translation-audit"\nversion = "0.1.0"\nedition = "2024"\npublish = false\n');
const hostedSource = resolve(output, "hosted", "src");
mkdirSync(hostedSource, { recursive: true });
const hostedBody = [
  "#![allow(dead_code, unused_variables, unused_mut, unreachable_code, unused_parens)]",
  readFileSync(new URL("./browser_host_runtime.rs", import.meta.url), "utf8"),
  ...hosted.map(({ rust }) => rust), "",
].join("\n");
writeFileSync(resolve(hostedSource, "lib.rs"), hostedBody);
writeFileSync(resolve(output, "hosted", "Cargo.toml"), [
  "[package]", 'name = "quorune-browser-hosted-candidates"', 'version = "0.1.0"', 'edition = "2024"',
  "publish = false", "", "[lib]", 'crate-type = ["cdylib"]', "", "[dependencies]",
  'wasm-bindgen = "=0.2.130"', 'js-sys = { version = "=0.3.107", default-features = false }', "",
].join("\n"));
writeFileSync(resolve(output, "browser-report.json"), JSON.stringify({
  source_commit: commit, typescript_version: tsVersion, files: paths.length, generated_sha256: hash(body),
  emitted: emitted.map(({ unit, proof }) => ({
    path: unit.path, name: unit.name, symbol: unit.symbol,
    begin: unit.begin, end: unit.end, source_sha256: unit.source_sha256, comparisons: proof.cases,
  })),
  blocked,
  hosted: hosted.map(({ row }) => row),
  hosted_blocked: hostedBlocked,
  hosted_generated_sha256: hash(hostedBody),
}, null, 2) + "\n");
if (wasmOutput) {
  const exports = new Set();
  const wrapper = [];
  for (const { unit } of emitted) {
    if (exports.has(unit.name)) throw new Error(`Duplicate browser export ${unit.name}`);
    exports.add(unit.name);
    const declarations = [...unit.params].map(([name, kind]) => `js_${name}: ${rustType(kind)}`).join(", ");
    const args = [...unit.params.keys()].map((name) => `js_${name}`).join(", ");
    wrapper.push(
      `#[wasm_bindgen(js_name = ${unit.name})]`,
      `pub fn export_${unit.symbol}(${declarations}) -> Option<${rustType(unit.returns)}> {`,
      `    ${unit.symbol}(${args})`,
      "}",
    );
  }
  writeFileSync(wasmOutput, [
    "#![allow(unused_parens, dead_code, non_snake_case)]",
    "use wasm_bindgen::prelude::*;", support,
    ...emitted.map(({ unit }) => unit.rust), ...wrapper, "",
  ].join("\n"));
}
console.log(`${paths.length} browser source files, ${emitted.length} generated functions, ${blocked.length} functions need further lowering`);
