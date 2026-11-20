#!/usr/bin/env python3
"""Check Python syntax, language markers, documentation pairs, and commit messages."""

import argparse
import ast
import io
import re
import subprocess
import sys
import tokenize
from pathlib import Path
from urllib.parse import unquote

HAN = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\U00020000-\U0002fa1f]")
LINK = re.compile(r"(?<!!)\[[^\]]+\]\(([^)]+)\)")


def git(*args):
    return subprocess.check_output(["git", *args], stderr=subprocess.PIPE).decode("utf-8")


def files_from_git(*args):
    return set(filter(None, git(*args, "-z").split("\0")))


def check_python(path, errors):
    try:
        with tokenize.open(path) as source_file:
            source = source_file.read()
        tree = ast.parse(source, filename=str(path))
        compile(source, str(path), "exec")
        for token in tokenize.generate_tokens(io.StringIO(source).readline):
            if token.type == tokenize.COMMENT and HAN.search(token.string):
                errors.append(f"{path}:{token.start[0]}: Chinese character in comment")
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
                doc = ast.get_docstring(node, clean=False)
                if doc and HAN.search(doc):
                    errors.append(f"{path}:{node.body[0].lineno}: Chinese character in docstring")
    except (SyntaxError, UnicodeError, OSError, tokenize.TokenError) as exc:
        errors.append(f"{path}: Python check failed: {exc}")


def links_to(source, target):
    content = source.read_text(encoding="utf-8")
    for match in LINK.finditer(content):
        destination = match.group(1).strip().split(maxsplit=1)[0].strip("<>")
        destination = unquote(destination.split("#", 1)[0].split("?", 1)[0])
        if destination and (source.parent / destination).resolve() == target.resolve():
            return True
    return False


def check_docs(changed, errors):
    markdown = {Path(name) for name in changed if name.endswith(".md") and Path(name).is_file()}
    for path in sorted(markdown):
        if path.name == "AGENTS.md":
            content = path.read_text(encoding="utf-8")
            if re.search(r"^## English\s*$", content, re.M) and re.search(r"^## 中文\s*$", content, re.M):
                continue
        if path.name.endswith(".zh-CN.md"):
            other = path.with_name(path.name[:-len(".zh-CN.md")] + ".md")
        else:
            other = path.with_name(path.stem + ".zh-CN.md")
        if not other.is_file():
            errors.append(f"{path}: missing paired document {other}")
        elif other not in markdown:
            errors.append(f"{path}: paired document {other} must change together")
        elif not links_to(path, other):
            errors.append(f"{path}: missing visible link to {other}")


def check_commits(base, errors):
    commits = git("rev-list", "--reverse", f"{base}..HEAD").splitlines()
    print(f"Checking {len(commits)} commit(s) after {base}")
    for commit in commits:
        message = git("show", "-s", "--format=%B", commit)
        if HAN.search(message):
            errors.append(f"{commit}: Chinese character in commit message")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", required=True, help="Exclude this upstream commit and its ancestors")
    args = parser.parse_args()
    errors = []
    try:
        files = files_from_git("ls-files", "--cached", "--others", "--exclude-standard")
        changed = files_from_git("diff", "--name-only", args.base) | files_from_git(
            "ls-files", "--others", "--exclude-standard"
        )
        for name in sorted(files):
            path = Path(name)
            if path.suffix == ".py" and path.is_file():
                check_python(path, errors)
        check_docs(changed, errors)
        check_commits(args.base, errors)
    except (subprocess.CalledProcessError, UnicodeError, OSError) as exc:
        print(f"Policy check failed: {exc}", file=sys.stderr)
        return 1
    for error in errors:
        print(error, file=sys.stderr)
    if errors:
        print(f"Policy check failed: {len(errors)} issue(s)", file=sys.stderr)
        return 1
    print("Policy checks passed; human language and translation review is still required.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
