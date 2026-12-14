"""Local manifest matches are candidates, not proof of runtime resolution."""

import json
import re
import tomllib
from xml.etree import ElementTree
from collections import defaultdict
from pathlib import Path

from app.services import local_git
from app.services.errors import DesktopError
from app.services.project_agent import snapshot
from app.services.project_map import MAP_FILE_LIMIT, SKIP


def maven(content):
    # Only direct dependencies and literal coordinates. Never run Maven or read parent files.
    if "<!DOCTYPE" in content:
        raise ValueError("Unsupported POM declaration")
    try:
        root = ElementTree.fromstring(content)
    except ElementTree.ParseError as error:
        raise ValueError("Invalid POM") from error

    def value(node, key):
        return (node.findtext("{*}" + key) or "").strip()

    group = value(root, "groupId") or value(root, "parent/{*}groupId")

    def coordinate(group_id, artifact):
        if all(re.fullmatch(r"[\w.-]+", part) for part in (group_id, artifact)):
            return group_id + ":" + artifact
        return None

    dependencies = set()
    for child in root.findall("{*}dependencies/{*}dependency"):
        ref = value(child, "groupId")
        if ref in {"${project.groupId}", "${pom.groupId}"}:
            ref = group
        key = coordinate(ref, value(child, "artifactId"))
        if key:
            dependencies.add(key)
    return "Maven", coordinate(group, value(root, "artifactId")), dependencies


def packages(path, content):
    if Path(path).name == "pom.xml":
        return maven(content)
    if Path(path).name == "package.json":
        data = json.loads(content)
        deps = set()
        for field in (
            "dependencies",
            "devDependencies",
            "peerDependencies",
            "optionalDependencies",
        ):
            values = data.get(field)
            if isinstance(values, dict):
                deps.update(values)
        return "npm", data.get("name"), deps
    project = tomllib.loads(content).get("project", {})

    def normalize(name):
        return re.sub(r"[-_.]+", "-", name).lower()

    deps = set()
    values = project.get("dependencies", [])
    if isinstance(values, list):
        for value in values:
            if isinstance(value, str) and (match := re.match(r"\s*([\w.-]+)", value)):
                deps.add(normalize(match[1]))
    name = project.get("name")
    return "Python", normalize(name) if isinstance(name, str) else None, deps


def related(current, repos):
    providers = defaultdict(list)
    requests = []
    incomplete = set()
    for repo in repos:
        root = Path(repo["directory"])
        try:
            local_git.verify_checkout(root)
            paths = local_git.run_git(
                root,
                "ls-files",
                "--cached",
                "--others",
                "--exclude-standard",
                "-z",
                "--",
                "package.json",
                "*/package.json",
                "pyproject.toml",
                "*/pyproject.toml",
                "pom.xml",
                "*/pom.xml",
            ).stdout.split("\0")
        except (DesktopError, OSError):
            incomplete.add(repo["id"])
            continue
        paths = sorted({p for p in paths if p and not SKIP.intersection(Path(p).parts)})
        if len(paths) > 128:
            incomplete.add(repo["id"])
        for path in paths[:128]:
            try:
                content, _ = snapshot(root, path, limit=MAP_FILE_LIMIT)
                family, name, deps = packages(path, content or "")
            except (DesktopError, ValueError, AttributeError, RecursionError):
                incomplete.add(repo["id"])
                continue
            site = dict(id=repo["id"], name=repo["full_name"], path=path)
            if isinstance(name, str) and name:
                providers[family, name].append(site)
            requests.extend(((family, dep), site) for dep in sorted(deps))
    links = []
    for key, source in requests:
        matches = providers.get(key, [])
        if len(matches) != 1:
            continue
        target = matches[0]
        if source["id"] != target["id"] and current in (source["id"], target["id"]):
            links.append(
                dict(source=source, target=target, family=key[0], package=key[1])
            )
    return dict(links=links, scanned=len(repos), incomplete=len(incomplete))
