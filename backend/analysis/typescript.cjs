// Parse supplied source text with DevDock's TypeScript compiler. Never load target project code.
const fs = require("node:fs");
const ts = require("../../frontend/node_modules/typescript");

function analyzeScript(path, source, offset = 0) {
  const unit = ts.createSourceFile(path, source, ts.ScriptTarget.Latest, true);
  const defs = [],
    imports = [],
    calls = [],
    requests = [],
    navigations = [];
  const line = (n) =>
    unit.getLineAndCharacterOfPosition(n.getStart(unit)).line + 1 + offset;
  const name = (n) =>
    n && (ts.isIdentifier(n) || ts.isStringLiteral(n)) ? n.text : "";
  const constants = new Map(),
    clients = {};
  let defaultClient;
  function declarations(n) {
    if (ts.isVariableDeclaration(n) && name(n.name) && n.initializer) {
      const id = name(n.name);
      constants.set(id, constants.has(id) ? null : n.initializer);
      if (
        ts.isCallExpression(n.initializer) &&
        n.initializer.expression.getText(unit) === "axios.create"
      ) {
        const options = n.initializer.arguments[0];
        const base =
          options &&
          ts.isObjectLiteralExpression(options) &&
          options.properties.find((p) => name(p.name) === "baseURL");
        if (
          base &&
          base.initializer &&
          ts.isStringLiteralLike(base.initializer)
        )
          clients[id] = { base: base.initializer.text, line: line(base) };
      }
    }
    if (ts.isExportAssignment(n)) defaultClient = name(n.expression);
    ts.forEachChild(n, declarations);
  }
  declarations(unit);
  function paths(n, depth = 0) {
    if (depth > 8) return [];
    if (n && ts.isIdentifier(n) && constants.get(n.text))
      return paths(constants.get(n.text), depth + 1);
    if (!n) return [];
    if (ts.isStringLiteralLike(n)) return [n.text];
    if (ts.isConditionalExpression(n))
      return [
        ...paths(n.whenTrue, depth + 1),
        ...paths(n.whenFalse, depth + 1),
      ];
    if (ts.isTemplateExpression(n))
      return [
        n.head.text +
          n.templateSpans.map((s) => "{}" + s.literal.text).join(""),
      ];
    if (
      ts.isBinaryExpression(n) &&
      n.operatorToken.kind === ts.SyntaxKind.PlusToken
    )
      return paths(n.left, depth + 1).map(
        (v) => v + (paths(n.right, depth + 1)[0] ?? "{}"),
      );
    return [];
  }
  function recordNavigation(arg, kind, n, parent, guard = false) {
    if (arg && ts.isConditionalExpression(arg)) {
      recordNavigation(arg.whenTrue, kind, n, parent, guard);
      recordNavigation(arg.whenFalse, kind, n, parent, guard);
      return;
    }
    const object = arg && ts.isObjectLiteralExpression(arg);
    const field =
      object &&
      ["path", "name"]
        .map((key) => arg.properties.find((p) => name(p.name) === key))
        .find(Boolean);
    const named = field && name(field.name) === "name";
    const values = paths(object ? field?.initializer : arg);
    const same =
      object &&
      !field &&
      arg.properties.every((p) =>
        ["params", "query", "hash", "replace"].includes(name(p.name)),
      );
    for (const value of values.length ? values : [null]) {
      navigations.push({
        url: value,
        named: !!named,
        same: !!same,
        kind,
        guard,
        parent,
        line: line(n),
      });
    }
  }
  function visit(n, parent, guardNext) {
    if (
      guardNext !== undefined &&
      ts.isReturnStatement(n) &&
      n.expression &&
      (ts.isObjectLiteralExpression(n.expression) || paths(n.expression).length)
    )
      recordNavigation(n.expression, "guard", n, parent, true);
    if (ts.isImportDeclaration(n) && ts.isStringLiteral(n.moduleSpecifier)) {
      const bindings = [],
        clause = n.importClause;
      if (clause?.name) bindings.push([clause.name.text, "default"]);
      const group = clause?.namedBindings;
      if (group && ts.isNamedImports(group))
        for (const e of group.elements)
          bindings.push([e.name.text, (e.propertyName ?? e.name).text]);
      else if (group) bindings.push([group.name.text, "*"]);
      imports.push({ spec: n.moduleSpecifier.text, bindings, line: line(n) });
    }
    const declared =
      ts.isFunctionDeclaration(n) ||
      ts.isClassDeclaration(n) ||
      ts.isMethodDeclaration(n) ||
      (ts.isVariableDeclaration(n) &&
        n.initializer &&
        (ts.isArrowFunction(n.initializer) ||
          ts.isFunctionExpression(n.initializer)));
    if (declared && name(n.name)) {
      const id = parent ? parent + "." + name(n.name) : name(n.name);
      defs.push({
        id,
        parent,
        line: line(n),
        kind: ts.isClassDeclaration(n) ? "class" : "function",
        default: !!n.modifiers?.some(
          (m) => m.kind === ts.SyntaxKind.DefaultKeyword,
        ),
      });
      parent = id;
    }
    if (
      ts.isCallExpression(n) ||
      ts.isNewExpression(n) ||
      ts.isJsxOpeningElement(n) ||
      ts.isJsxSelfClosingElement(n)
    ) {
      const expr = n.expression ?? n.tagName;
      const target = expr.getText(unit);
      if (
        /^(?:this\.)?\$?router\.(push|replace|back|go|forward)$/.test(target)
      ) {
        recordNavigation(n.arguments?.[0], target.split(".").pop(), n, parent);
      } else if (
        guardNext &&
        target === guardNext &&
        n.arguments?.length &&
        n.arguments[0].kind !== ts.SyntaxKind.FalseKeyword
      ) {
        recordNavigation(n.arguments[0], "guard", n, parent, true);
      } else if (target === "window.open" && n.arguments?.length) {
        let url = n.arguments[0];
        if (ts.isPropertyAccessExpression(url) && url.name.text === "href") {
          const ref = url.expression;
          const resolved = ts.isIdentifier(ref) ? constants.get(ref.text) : ref;
          if (
            resolved &&
            ts.isCallExpression(resolved) &&
            resolved.expression.getText(unit) === "router.resolve"
          )
            url = resolved.arguments[0];
        }
        recordNavigation(url, "open", n, parent);
      }
      const methodCall =
        /^(?:axios|request|http)\.(get|post|put|patch|delete)$/i.exec(target);
      if (methodCall && n.arguments?.length) {
        const urls = paths(n.arguments[0]);
        if (!urls.length)
          requests.push({
            parent,
            path: "〈动态地址〉",
            client: target.split(".")[0],
            verb: methodCall[1].toUpperCase(),
            line: line(n),
            inferred: true,
          });
        for (const url of urls)
          if (url.startsWith("/") || /^https?:/.test(url))
            requests.push({
              client: target.split(".")[0],
              parent,
              path: url.split("?")[0],
              verb: methodCall[1].toUpperCase(),
              line: line(n),
              inferred: true,
            });
      }
      if (/^[\w$]+(?:\.[\w$]+)*$/.test(target))
        calls.push({ parent, target, line: line(n) });
      if (
        ["fetch", "desktop", "sendDesktop"].includes(target) &&
        n.arguments?.length
      ) {
        const offset = target === "sendDesktop" ? n.arguments[2] : null;
        const init = target !== "sendDesktop" && n.arguments[1];
        const method =
          init &&
          ts.isObjectLiteralExpression(init) &&
          init.properties.find((p) => name(p.name) === "method");
        const verb = offset
          ? name(offset)
          : method
            ? name(method.initializer)
            : target === "sendDesktop"
              ? "POST"
              : "GET";
        const urls = paths(n.arguments[0]);
        if (!urls.length && target === "fetch")
          requests.push({
            parent,
            path: "〈动态地址〉",
            verb,
            line: line(n),
            inferred: true,
          });
        for (const p of urls)
          if (p.startsWith("/") || /^https?:/.test(p))
            requests.push({
              parent,
              path:
                (target === "fetch" ? "" : "/api/v1/desktop") + p.split("?")[0],
              verb,
              line: line(n),
            });
      }
    }
    const guard =
      ts.isCallExpression(n) &&
      /^(?:\$?router)\.before(?:Each|Resolve)$/.test(
        n.expression.getText(unit),
      );
    ts.forEachChild(n, (child) => {
      const callback =
        guard && (ts.isArrowFunction(child) || ts.isFunctionExpression(child));
      visit(
        child,
        parent,
        callback
          ? name(child.parameters[2]?.name)
          : ts.isFunctionLike(child)
            ? undefined
            : guardNext,
      );
    });
  }
  visit(unit, "");
  return {
    defs,
    imports,
    calls,
    requests,
    navigations,
    client: clients[defaultClient],
    invalid: !!unit.parseDiagnostics.length,
  };
}
function analyze({ path, source }) {
  if (!path.toLowerCase().endsWith(".vue")) return analyzeScript(path, source);
  const { parse } = require("../../frontend/node_modules/@vue/compiler-sfc");
  const { descriptor, errors } = parse(source, { filename: path });
  const facts = {
    defs: [],
    imports: [],
    calls: [],
    requests: [],
    tags: [],
    navigations: [],
    invalid: errors.length > 0,
  };
  for (const block of [descriptor.script, descriptor.scriptSetup]) {
    if (!block) continue;
    const script = analyzeScript(
      path + "." + (block.lang || "js"),
      block.content,
      block.loc.start.line - 1,
    );
    for (const key of ["defs", "imports", "calls", "requests", "navigations"])
      facts[key].push(...script[key]);
    facts.invalid ||= script.invalid;
  }
  facts.sections = {};
  for (const [key, block] of [
    ["script", descriptor.scriptSetup || descriptor.script],
    ["template", descriptor.template],
  ]) {
    if (block) facts.sections[key] = [block.loc.start.line, block.loc.end.line];
  }
  function visit(element) {
    const tag = element.tag?.replace(/-/g, "").toLowerCase();
    for (const prop of element.props ?? []) {
      const key = tag === "routerlink" ? "to" : tag === "a" ? "href" : null;
      if (key && prop.name === key && prop.value?.content.startsWith("/")) {
        facts.navigations.push({
          url: prop.value.content,
          kind: "link",
          line: prop.loc.start.line,
        });
      } else if (
        prop.exp &&
        ((key && prop.name === "bind" && prop.arg?.content === key) ||
          (prop.name === "on" &&
            /(?:router\.|window\.open)/.test(prop.exp.content)))
      ) {
        const bind = prop.name === "bind";
        const expression = bind
          ? "router.push(" + prop.exp.content + ")"
          : prop.exp.content;
        const parsed = analyzeScript(
          "template.ts",
          expression,
          prop.exp.loc.start.line - 1,
        );
        for (const nav of parsed.navigations)
          facts.navigations.push({
            ...nav,
            kind: bind ? "link" : nav.kind,
            event: bind ? undefined : prop.arg?.content,
          });
      }
    }
    if (element.tag)
      facts.tags.push({ name: element.tag, line: element.loc.start.line });
    for (const child of element.children ?? [])
      if (typeof child === "object") visit(child);
  }
  if (descriptor.template?.ast) visit(descriptor.template.ast);
  return facts;
}
process.stdout.write(
  JSON.stringify(JSON.parse(fs.readFileSync(0, "utf8")).map(analyze)),
);
