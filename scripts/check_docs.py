"""检查文档与代码是否一致。

检查项：
1. docs/CODE-MAP.md 符号索引中的文件存在、符号能在 AST 里找到；
2. src/ 下每个 .py 都被符号索引登记；
3. README 与 docs/*.md 中出现的 --参数 都在 argparse 中定义；
4. 文档里出现的 `novel <子命令>` 都是真实子命令；
5. 文档引用的 docs/*.md 链接都存在；
6. pyproject.toml 的 version 与 novel_tools.__version__ 一致。

用法：python scripts/check_docs.py
"""

from __future__ import annotations

import argparse
import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CODE_MAP = ROOT / "docs" / "CODE-MAP.md"
DOC_FILES = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md"))]

_SECTION_RE = re.compile(r"^###\s+(src/[\w./]+\.py)")
_ROW_RE = re.compile(r"^\|\s*`([^`]+)`\s*\|")
_OPTION_RE = re.compile(r"(?<![\w-])--[a-z][a-z0-9-]+")
_COMMAND_RE = re.compile(r"novel\s+([a-z][a-z0-9-]*)\b")
_DOC_LINK_RE = re.compile(r"(?:\(|\s)(docs/[^\s()]+\.md)")


def parse_symbol_index(text: str) -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    current: str | None = None
    for line in text.splitlines():
        if line.startswith("### "):
            section = _SECTION_RE.match(line)
            current = section.group(1) if section else None
            continue
        if line.startswith("## ") or line.startswith("# "):
            current = None
            continue
        if current:
            row = _ROW_RE.match(line)
            if row:
                entries.append((current, row.group(1).split("(")[0].strip()))
    return entries


def module_symbols(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            names.add(node.name)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
    return names


def cli_surface() -> tuple[set[str], set[str], set[str]]:
    """返回 (子命令, 全部选项串, 全部选项名)。"""
    sys.path.insert(0, str(ROOT / "src"))
    from novel_tools.cli import build_parser

    parser = build_parser()
    subcommands: set[str] = set()
    options: set[str] = set()
    dests: set[str] = set()

    def collect(p: argparse.ArgumentParser) -> None:
        for action in p._actions:
            options.update(action.option_strings)
            if action.dest and action.dest != "help":
                dests.add(action.dest)
        if p._subparsers:
            for action in p._subparsers._group_actions:
                for name, sub in action.choices.items():
                    subcommands.add(name)
                    collect(sub)

    collect(parser)
    return subcommands, options, dests


def check_symbol_index(entries: list[tuple[str, str]]) -> list[str]:
    issues: list[str] = []
    seen_files: set[str] = set()
    sources = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "src").rglob("*.py"))
    cache: dict[Path, set[str]] = {}
    for rel_file, symbol in entries:
        seen_files.add(rel_file)
        path = ROOT / rel_file
        if not path.exists():
            issues.append(f"CODE-MAP 引用了不存在的文件: {rel_file}")
            continue
        if path not in cache:
            cache[path] = module_symbols(path)
        if symbol not in cache[path]:
            issues.append(f"CODE-MAP 符号未找到: {rel_file}::{symbol}")
    for rel_file in sources:
        if rel_file not in seen_files:
            issues.append(f"CODE-MAP 缺少模块条目: {rel_file}")
    return issues


def check_docs_text(name: str, text: str, options: set[str], subcommands: set[str]) -> list[str]:
    issues: list[str] = []
    for token in sorted(set(_OPTION_RE.findall(text))):
        if token not in options:
            issues.append(f"{name}: 参数 {token} 未在 argparse 中定义")
    for match in _COMMAND_RE.finditer(text):
        command = match.group(1)
        if command not in subcommands:
            issues.append(f"{name}: 子命令 novel {command} 不存在")
    for link in _DOC_LINK_RE.findall(text):
        if not (ROOT / link).exists():
            issues.append(f"{name}: 引用链接失效 {link}")
    return issues


def check_version(project: str, package: str) -> list[str]:
    """版本号写在两处，发版时最容易只改一处。"""
    if project == package:
        return []
    return [f"版本号不一致: pyproject.toml={project} / __init__.py={package}"]


def declared_versions() -> tuple[str, str]:
    pyproject = ROOT / "pyproject.toml"
    project_version = ""
    for line in pyproject.read_text(encoding="utf-8").splitlines():
        if line.startswith("version ="):
            project_version = line.split("=", 1)[1].strip().strip('"').strip("'")
            break
    sys.path.insert(0, str(ROOT / "src"))
    from novel_tools import __version__ as package_version

    return project_version, package_version


def run_checks() -> list[str]:
    code_map_text = CODE_MAP.read_text(encoding="utf-8")
    entries = parse_symbol_index(code_map_text)
    issues = check_symbol_index(entries)

    project_version, package_version = declared_versions()
    if not project_version:
        issues.append("pyproject.toml 缺少 version 字段")
    issues.extend(check_version(project_version, package_version))

    # 文档里的参数、子命令、链接
    subcommands, options, _dests = cli_surface()
    for doc in DOC_FILES:
        if not doc.exists():
            issues.append(f"文档不存在: {doc.relative_to(ROOT)}")
            continue
        issues.extend(check_docs_text(doc.name, doc.read_text(encoding="utf-8"), options, subcommands))
    return issues


def _force_utf8_stdout() -> None:
    """Windows 控制台默认 cp1252，中文会打印失败；CI 日志按 UTF-8 渲染。"""
    for stream in (sys.stdout, sys.stderr):
        encoding = (getattr(stream, "encoding", "") or "").lower().replace("-", "")
        if encoding not in ("utf8", "utf8mb4") and hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass


def main() -> int:
    _force_utf8_stdout()
    issues = run_checks()
    if issues:
        print(f"文档一致性问题 {len(issues)} 处：")
        for issue in issues:
            print(f"  ✗ {issue}")
        return 1
    print("文档与代码一致：符号、模块、CLI 参数、子命令、链接、版本号全部通过")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
