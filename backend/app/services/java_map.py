"""Extract Java symbols, REST contracts and project-local calls without building the checkout."""

from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import PurePosixPath
import re

try:
    from tree_sitter import Language, Parser
    import tree_sitter_java

    JAVA = Language(tree_sitter_java.language())
except (ImportError, OSError, ValueError):
    # Older installations can still show the common file and evidence index.
    JAVA = None
TYPES = {
    "class_declaration",
    "interface_declaration",
    "record_declaration",
    "enum_declaration",
}
VERBS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS", "TRACE"}
MAPPINGS = {v.title() + "Mapping": v for v in VERBS}
MAPPINGS["RequestMapping"] = "ANY"


def project_type(files):
    if any(f.get("boot") and not f["test"] for f in files.values()):
        return "Spring Boot 应用"
    if any(f["routes"] for f in files.values()):
        return "Java API 服务"
    if any(f.get("entry") and not f["test"] for f in files.values()):
        return "Java 应用"
    return "Java 模块 / 库"


def module(path, facts):
    parent = PurePosixPath(path).parent
    roles = {
        "controller": "API 接口",
        "service": "业务服务",
        "client": "外部服务",
        "repository": "数据访问",
        "mapper": "数据映射",
        "dao": "数据访问",
        "config": "应用配置",
        "entity": "数据实体",
        "dto": "传输对象",
        "model": "数据模型",
        "util": "通用工具",
        "common": "公共模块",
    }
    role = roles.get(parent.name.lower().removesuffix("s"))
    if parent.name == "impl":
        role = roles.get(parent.parent.name.lower().removesuffix("s"))
    if facts["test"]:
        role = "测试"
    elif facts["routes"]:
        role = "API 接口"
    elif facts.get("entry"):
        role = "应用入口"
    elif any(
        "Service" in t.tags or t.name.endswith(("Service", "ServiceImpl"))
        for t in facts["types"]
    ):
        role = "业务服务"
    elif any(t.name.endswith("Client") for t in facts["types"]):
        role = "外部服务"
    label = role or parent.name or facts["package"] or "默认包"
    if parent.name == "impl" and role:
        label += "实现"
    return f":java:{parent}:{role or ''}", label, role or "代码模块"


def text(node):
    return node.text.decode("utf-8", errors="replace") if node else ""


def name(node):
    return text(node.child_by_field_name("name"))


def line(node):
    return node.start_point.row + 1


def modifiers(node):
    return next((n.children for n in node.children if n.type == "modifiers"), [])


def annotations(node):
    return {
        name(n).split(".")[-1]: n
        for n in modifiers(node)
        if n.type in {"marker_annotation", "annotation"}
    }


def values(annotation, keys=("value",)):
    """Return [] for a supplied nonliteral and None when the attribute is absent."""
    if not annotation:
        return None
    args = annotation.child_by_field_name("arguments")
    for arg in args.named_children if args else []:
        key = "value"
        if arg.type == "element_value_pair":
            key = text(arg.child_by_field_name("key"))
            arg = arg.child_by_field_name("value")
        if key not in keys or not arg:
            continue
        nodes = (
            arg.named_children
            if arg.type == "element_value_array_initializer"
            else [arg]
        )
        if key == "method":
            return [verb for n in nodes if (verb := text(n).split(".")[-1]) in VERBS]
        return [
            text(n)[1:-1]
            for n in nodes
            if n.type == "string_literal" and not re.search(r"[$#]\{", text(n))
        ]
    return None


def description(node, tags):
    for annotation, keys in (
        ("Tag", ("name",)),
        ("Api", ("tags", "value")),
        ("Operation", ("summary",)),
        ("ApiOperation", ("value",)),
    ):
        labels = values(tags.get(annotation), keys)
        if labels:
            return labels[0][:100]
    prev = node.prev_named_sibling
    if prev and prev.type == "block_comment" and text(prev).startswith("/**"):
        for row in text(prev)[3:-2].splitlines():
            row = re.sub(r"<[^>]*>|\{@[^}]*}", "", row.strip(" *\t")).strip()
            if row.startswith("@"):
                break
            if row:
                return row.split("。")[0][:100]
    return ""


def mappings(owner, tags):
    """Combine class and method annotations, retaining the method source line."""
    for key, annotation in tags.items():
        if key in MAPPINGS:
            base = owner.get("RequestMapping")
            verbs = (
                values(annotation, ("method",))
                if key == "RequestMapping"
                else [MAPPINGS[key]]
            )
            if verbs is None:
                verbs = values(base, ("method",))
        elif key in VERBS and ("Path" in owner or "Path" in tags):
            base = owner.get("Path")
            annotation = tags.get("Path", annotation)
            verbs = [key]
        else:
            continue
        prefixes = values(base, ("path", "value"))
        paths = values(annotation, ("path", "value"))
        for prefix in [""] if prefixes is None else prefixes:
            for path in [""] if paths is None else paths:
                endpoint = "/" + "/".join(
                    p.strip("/") for p in (prefix, path) if p.strip("/")
                )
                for verb in ["ANY"] if verbs is None else verbs:
                    yield dict(verb=verb, path=endpoint, line=line(annotation))


def body_nodes(body):
    stack = [body] if body else []
    while stack:
        n = stack.pop()
        if n.type in TYPES or n.type == "class_body":
            continue
        if n.type in {"method_invocation", "local_variable_declaration"}:
            yield n
        stack.extend(reversed(n.named_children))


@dataclass
class JavaType:
    path: str
    name: str
    line: int
    interface: bool
    description: str
    tags: set
    heading: str = ""
    fields: dict = field(default_factory=dict)
    parents: list = field(default_factory=list)
    methods: dict = field(default_factory=lambda: defaultdict(list))
    calls: list = field(default_factory=list)
    actions: list = field(default_factory=list)


def variables(node):
    kind = text(node.child_by_field_name("type")).split("<")[0]
    return {
        name(d): kind for d in node.named_children if d.type == "variable_declarator"
    }


def read_method(t, node, facts, owner):
    tags = annotations(node)
    flags = {m.type for m in modifiers(node)}
    params = node.child_by_field_name("parameters")
    if not params or not name(node):
        return
    args = [
        p
        for p in params.named_children
        if p.type in {"formal_parameter", "spread_parameter"}
    ]
    symbol = t.name + "." + name(node)
    if any(key[0] == name(node) for key in t.methods):
        symbol += f"@{line(node)}:{node.start_point.column + 1}"
    t.methods[name(node), len(args)].append(symbol)
    facts["defs"].append(
        dict(id=symbol, parent=t.name, kind="function", line=line(node))
    )
    entry = (
        name(node) == "main"
        and {"static", "public"} <= flags
        and text(node.child_by_field_name("type")) == "void"
    )
    if entry:
        facts["entry"] = True
    routes = []
    if not facts["test"] and "FeignClient" not in t.tags:
        for route in mappings(owner, tags):
            routes.append(dict(**route, parent=symbol))
            # Keep annotation arrays bounded, even for generated sources.
            if len(routes) >= 128:
                break
        facts["routes"].extend(routes)
    if node.type == "method_declaration" and (
        routes or "public" in flags or (t.interface and "private" not in flags)
    ):
        t.actions.append(
            dict(
                name=name(node),
                symbol=symbol,
                doc=description(node, tags),
                line=line(node),
                routes=routes,
                entry=entry,
            )
        )
    local = {name(p): text(p.child_by_field_name("type")).split("<")[0] for p in args}
    for n in body_nodes(node.child_by_field_name("body")):
        if n.type == "local_variable_declaration":
            local.update(variables(n))
            continue
        receiver = n.child_by_field_name("object")
        if receiver and receiver.type not in {"identifier", "this", "field_access"}:
            continue
        target = text(receiver)
        arguments = n.child_by_field_name("arguments")
        if arguments:
            arity = sum(
                not c.type.endswith("_comment") for c in arguments.named_children
            )
            t.calls.append(
                (symbol, target, local.get(target), (name(n), arity), line(n))
            )


def parse(parser, path, source):
    root = parser.parse(source.encode()).root_node
    facts = dict(
        defs=[],
        imports=[],
        calls=[],
        routes=[],
        resolved=[],
        types=[],
        package="",
        uses={},
        stars=[],
        invalid=root.has_error,
        test=bool(
            {"test", "tests", "testFixtures"}.intersection(
                PurePosixPath(path).parts[:-1]
            )
        ),
    )
    for node in root.named_children:
        if node.type == "package_declaration":
            facts["package"] = (
                text(node.named_children[-1]) if node.named_children else ""
            )
        if node.type == "import_declaration" and "static" not in {
            c.type for c in node.children
        }:
            ref = next(
                (
                    text(c)
                    for c in node.named_children
                    if c.type in {"scoped_identifier", "identifier"}
                ),
                "",
            )
            if any(c.type == "asterisk" for c in node.named_children):
                facts["stars"].append(ref)
            elif ref:
                facts["uses"][ref.split(".")[-1]] = (ref, line(node))
        if node.type not in TYPES or not name(node):
            continue
        body = node.child_by_field_name("body")
        if not body:
            continue
        tags = annotations(node)
        t = JavaType(
            path,
            name(node),
            line(node),
            node.type == "interface_declaration",
            description(node, tags),
            set(tags),
        )
        facts["types"].append(t)
        facts["defs"].append(dict(id=t.name, parent="", kind="class", line=t.line))
        if "SpringBootApplication" in tags:
            facts["boot"] = facts["entry"] = True
        for clause in node.named_children:
            if clause.type in {"super_interfaces", "extends_interfaces", "superclass"}:
                for group in clause.named_children:
                    for parent in (
                        group.named_children if group.type == "type_list" else [group]
                    ):
                        t.parents.append(
                            (
                                text(parent).split("<")[0],
                                line(parent),
                                clause.type == "super_interfaces",
                            )
                        )
        headings = set()
        for member in body.named_children:
            if member.type == "field_declaration":
                t.fields.update(variables(member))
            elif member.type in {"method_declaration", "constructor_declaration"}:
                read_method(t, member, facts, tags)
            elif member.type == "line_comment" and (
                match := re.fullmatch(
                    r"//\s*[-=]{3,}\s*(.{2,24}?)\s*[-=]{3,}\s*", text(member)
                )
            ):
                headings.add(match[1])
        if len(headings) == 1:
            t.heading = headings.pop()
    if not facts["test"] and facts["types"]:
        primary = max(
            facts["types"],
            key=lambda t: (
                any(a["routes"] for a in t.actions),
                PurePosixPath(path).stem == t.name,
                len(t.actions),
            ),
        )
        if primary.actions or primary.description or facts.get("entry"):
            heading = re.sub(
                r"(?:Controller|Endpoint|Resource|Service(?:Impl)?|(?:Http)?Client)$",
                "",
                primary.name,
            )
            heading = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", heading) or primary.name
            role = module(path, facts)[2]
            suffix = {"业务服务": " 服务", "外部服务": " 集成"}.get(role, "")
            facts["capability"] = dict(
                heading=primary.heading or heading + suffix,
                description=primary.description,
                line=primary.line,
                methods=[
                    a
                    for t in facts["types"]
                    for a in t.actions
                    if t is primary or a["routes"]
                ],
            )
    return facts


def qualify(package, simple):
    return package + "." + simple if package else simple


def analyze(sources):
    if JAVA is None:
        return {}
    parser = Parser(JAVA)
    files = {
        p: parse(parser, p, s)
        for p, s in sources.items()
        if p.lower().endswith(".java")
    }
    index = defaultdict(list)
    for facts in files.values():
        for t in facts["types"]:
            index[qualify(facts["package"], t.name)].append(t)

    def resolve(facts, ref):
        if "." in ref:
            names = [ref]
        elif ref in facts["uses"]:
            names = [facts["uses"][ref][0]]
        else:
            names = [qualify(facts["package"], ref)]
            if names[0] not in index:
                names = [qualify(package, ref) for package in facts["stars"]]
        options = [
            t
            for key in names
            for t in index.get(key, [])
            if facts["test"] or not files[t.path]["test"]
        ]
        return options[0] if len(options) == 1 else None

    implementations = defaultdict(list)
    for path, facts in files.items():
        for ref, row in facts["uses"].values():
            target = resolve(facts, ref)
            if target and target.path != path:
                facts["resolved"].append((path, target.path, "导入", path, row))
        for t in facts["types"]:
            for ref, row, implements in t.parents:
                parent = resolve(facts, ref)
                if parent:
                    facts["resolved"].append(
                        (
                            path + "#" + t.name,
                            parent.path + "#" + parent.name,
                            "实现" if implements else "继承",
                            path,
                            row,
                        )
                    )
                    if implements and not facts["test"]:
                        implementations[parent.path, parent.name].append(t)
    for path, facts in files.items():
        for t in facts["types"]:
            for source, obj, local, signature, row in t.calls:
                receiver = obj.removeprefix("this.")
                target = (
                    t
                    if obj in {"", "this"}
                    else resolve(facts, local or t.fields.get(receiver, receiver))
                )
                if not target:
                    continue
                impl = implementations.get((target.path, target.name), [])
                if (
                    target.interface
                    and len(impl) == 1
                    and signature in impl[0].methods
                    and signature in target.methods
                ):
                    target = impl[0]
                matches = target.methods.get(signature, [])
                if len(matches) == 1:
                    facts["resolved"].append(
                        (
                            path + "#" + source,
                            target.path + "#" + matches[0],
                            "调用",
                            path,
                            row,
                            target is not t or bool(obj),
                        )
                    )
    return files
