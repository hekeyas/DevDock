// Parse supplied source text with DevDock's TypeScript compiler. Never load target project code.
const fs = require("node:fs");
const ts = require("../../frontend/node_modules/typescript");

function analyze({ path, source }) {
  const unit = ts.createSourceFile(path, source, ts.ScriptTarget.Latest, true);
  const defs = [],
    imports = [],
    calls = [],
    requests = [];
  const line = (n) =>
    unit.getLineAndCharacterOfPosition(n.getStart(unit)).line + 1;
  const name = (n) =>
    n && (ts.isIdentifier(n) || ts.isStringLiteral(n)) ? n.text : "";
  function paths(n) {
    if (!n) return [];
    if (ts.isStringLiteralLike(n)) return [n.text];
    if (ts.isConditionalExpression(n))
      return [...paths(n.whenTrue), ...paths(n.whenFalse)];
    if (ts.isTemplateExpression(n))
      return [
        n.head.text +
          n.templateSpans.map((s) => "{}" + s.literal.text).join(""),
      ];
    if (
      ts.isBinaryExpression(n) &&
      n.operatorToken.kind === ts.SyntaxKind.PlusToken
    )
      return paths(n.left).map((v) => v + (paths(n.right)[0] ?? "{}"));
    return [];
  }
  function visit(n, parent) {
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
        for (const p of paths(n.arguments[0]))
          if (p.startsWith("/"))
            requests.push({
              parent,
              path:
                (target === "fetch" ? "" : "/api/v1/desktop") + p.split("?")[0],
              verb,
              line: line(n),
            });
      }
    }
    ts.forEachChild(n, (child) => visit(child, parent));
  }
  visit(unit, "");
  return {
    defs,
    imports,
    calls,
    requests,
    invalid: !!unit.parseDiagnostics.length,
  };
}
process.stdout.write(
  JSON.stringify(JSON.parse(fs.readFileSync(0, "utf8")).map(analyze)),
);
