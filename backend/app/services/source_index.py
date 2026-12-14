"""Common source inventory and evidence, independent of frameworks and build systems."""

from collections import defaultdict
from pathlib import PurePosixPath
import posixpath
import re

# Only source formats are eligible for model evidence. Do not read arbitrary
# text files such as local configuration, credentials, datasets or lockfiles.
LANGUAGES = {
    "." + ext: name
    for name, suffixes in {
        "Go": "go",
        "Rust": "rs",
        "Kotlin": "kt kts",
        "Scala": "scala sc",
        "Groovy": "groovy",
        "C / C++": "c h cc hh cpp cxx hpp hxx",
        "C#": "cs",
        "F#": "fs fsx",
        "Objective-C": "m mm",
        "Swift": "swift",
        "Dart": "dart",
        "PHP": "php phtml",
        "Ruby": "rb",
        "Lua": "lua",
        "Shell": "sh bash zsh fish ps1",
        "Elixir": "ex exs",
        "Erlang": "erl",
        "Haskell": "hs",
        "Clojure": "clj cljs",
        "R": "r",
        "Julia": "jl",
        "Zig": "zig",
        "Perl": "pl pm",
        "Svelte": "svelte",
        "Astro": "astro",
        "GraphQL": "graphql gql",
        "Protobuf": "proto",
        "Solidity": "sol",
        "OCaml": "ml mli",
        "Visual Basic": "vb",
    }.items()
    for ext in suffixes.split()
}
TEST_DIRS = {"test", "tests", "testFixtures", "__tests__", "spec"}
ENTRY = re.compile(
    r"(?:main|index|app|server|program|application|.*(?:Application|Controller|Resource|Service|ServiceImpl|Endpoint|Client))$"
)
COMMENT = re.compile(
    r"^\s*(?://[/!]?|#\s|/\*+|\*\s|--\s|<!--)\s*(.+?)\s*(?:\*/|-->)?\s*$"
)
IMPORT = re.compile(
    r"""^\s*(?:pub\s+)?(?:#?\s*include|import|from|require(?:_relative)?|use|mod|using|load)\b\s*[(<"']*\s*([\w.:/\\-]+)"""
)
DECLARATION = re.compile(
    r"^\s*(?:(?:public|private|protected|pub|static|export|async|final|open|abstract|override)\s+)*(?:class|struct|enum|interface|trait|def|func|fun|function|fn|module|service|message|type|record)\s+"
)


def priority(path):
    file = PurePosixPath(path)
    if TEST_DIRS.intersection(file.parts[:-1]) or file.stem.endswith(
        ("Test", "Tests", "_test", ".spec")
    ):
        return 2
    return 0 if ENTRY.fullmatch(file.stem) else 1


def hints(source):
    """Sample non-boilerplate comments and declarations, with original line numbers."""
    notes = []
    anchors = []
    for row, value in enumerate(source.splitlines(), 1):
        if len(value) > 500:
            continue
        match = COMMENT.match(value)
        if match:
            label = match[1].strip(" *-=/")
            if (
                3 <= len(label) <= 140
                and not re.match(
                    r"(?i)(?:@|copyright|generated|auto.generated|spdx|https?://|licensed|license|all rights|todo|fixme)",
                    label,
                )
                and any(c.isalpha() for c in label)
            ):
                notes.append((row, label))
        elif DECLARATION.match(value):
            anchors.append(row)
        if len(anchors) >= 8 or len(notes) >= 6:
            break
    return notes[:4], anchors[:4]


def index(sources, paths):
    """Resolve explicit module references only when one local file matches."""
    by_name = defaultdict(set)
    by_stem = defaultdict(list)
    for p in paths:
        stem = posixpath.splitext(p)[0]
        by_stem[stem].append(p)
        by_name[stem.rpartition("/")[2]].add(stem)
    result = {}
    for path in paths:
        edges = []
        for row, value in enumerate(sources[path].splitlines(), 1):
            if len(value) > 500 or not (match := IMPORT.match(value)):
                continue
            ref = match[1].replace("\\", "/").replace("::", "/")
            suffix = PurePosixPath(ref).suffix.lower()
            if suffix in LANGUAGES:
                ref = posixpath.splitext(ref)[0]
            if ref.startswith("."):
                ref = posixpath.normpath(posixpath.join(posixpath.dirname(path), ref))
            else:
                ref = ref.replace(".", "/")
            options = [
                s
                for s in by_name.get(ref.rpartition("/")[2], ())
                if s == ref or s.endswith("/" + ref)
            ]
            if len(options) != 1:
                continue
            language = LANGUAGES.get(PurePosixPath(path).suffix.lower())
            targets = [
                p
                for p in by_stem[options[0]]
                if (
                    p.lower().endswith(suffix)
                    if suffix in LANGUAGES
                    else LANGUAGES.get(PurePosixPath(p).suffix.lower()) == language
                )
            ]
            if len(targets) == 1 and targets[0] != path:
                edges.append((path, targets[0], "引用", path, row, True))
        result[path] = dict(defs=[], imports=[], calls=[], resolved=edges)
    return result
