"""命令行入口：novel convert / novel detect / novel suggest / novel configs。"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path

from . import __version__
from .convert import (
    CONFIG_MATRIX,
    SOURCE_ALIASES,
    TARGET_NAMES,
    available_configs,
    changed_lines,
    convert_text,
    detect_script,
    load_protect_words,
    resolve_config,
)
from .detect import analyze
from .encoding import normalize_encoding, read_text, write_text
from .memory import check_file_size
from .suggest import collect_candidates, rank_candidates

TEXT_SUFFIXES = (".txt", ".md", ".text")
UTF16_ENCODINGS = ("utf-16-le", "utf-16-be")
TAG = {"s": "simp", "sp": "simp", "t": "trad", "tw": "tw", "hk": "hk"}
# --config 直接指定配置时，输出标签跟随配置而不是 --to 的默认值
CONFIG_TAGS = {
    "t2s": "simp",
    "tw2s": "simp",
    "tw2sp": "simp",
    "hk2s": "simp",
    "s2t": "trad",
    "s2tw": "tw",
    "s2twp": "tw",
    "t2tw": "tw",
    "s2hk": "hk",
    "t2hk": "hk",
}
# 本工具产出的文件名形态：原名.<标签>.txt
GENERATED_NAME_RE = re.compile(r"^.+\.(?:simp|trad|tw|hk)\.(?:txt|md|text)$", re.IGNORECASE)


def _looks_generated(path: Path) -> bool:
    """判断文件名是否是本工具上次生成的产物（`原名.simp.txt` 之类）。"""
    return GENERATED_NAME_RE.match(path.name) is not None


def _expand(inputs: list[str], recursive: bool, skip_generated: bool = False) -> list[Path]:
    """展开输入；`skip_generated` 用于目录扫描时跳过上次生成的输出。

    只在 convert 里开启：对同一目录重跑 `convert -r` 时，`卷一.simp.txt` 会同时是
    输入和另一份输入的输出，预检会整批拒绝。显式传入的文件不受影响。
    """
    files: list[Path] = []
    for item in inputs:
        path = Path(item)
        if path.is_dir():
            pattern = "**/*" if recursive else "*"
            files.extend(
                p
                for p in sorted(path.glob(pattern))
                if p.is_file()
                and p.suffix.lower() in TEXT_SUFFIXES
                and not (skip_generated and _looks_generated(p))
            )
        elif path.is_file():
            files.append(path)
        else:
            raise ValueError(f"找不到输入: {path}")
    if not files:
        raise ValueError("没有匹配到任何文本文件（支持 .txt / .md）")

    unique: list[Path] = []
    seen: set[Path] = set()
    for path in files:
        key = path.resolve()
        if key in seen:
            continue
        seen.add(key)
        unique.append(path)
    return unique


def _out_path(src: Path, out: str | None, target: str, multi: bool, config: str | None = None) -> Path:
    """只计算目标路径，不创建目录（写盘时由 write_text 统一创建）。"""
    tag = CONFIG_TAGS.get(config or "", TAG.get(target, target))
    default = src.with_name(f"{src.stem}.{tag}{src.suffix}")
    if not out:
        return default
    out_path = Path(out)
    looks_like_file = out_path.suffix.lower() in TEXT_SUFFIXES and not out.endswith(("/", "\\"))
    if multi or not looks_like_file:
        return out_path / default.name
    return out_path


def _per_k(hits: int, cjk: int) -> float:
    return hits * 1000 / cjk if cjk else 0.0


def cmd_convert(args: argparse.Namespace) -> int:
    files = _expand(args.inputs, args.recursive, skip_generated=True)
    multi = len(files) > 1
    protect = load_protect_words(args.protect) if args.protect else []

    # 先算好所有输出路径：重名冲突、已存在的目标在写盘前就拦下，避免批量处理写一半再失败
    source_keys = {path.resolve() for path in files}
    planned: list[tuple[Path, Path]] = []
    destinations: dict[Path, tuple[Path, Path]] = {}
    for src in files:
        dst = src if args.in_place else _out_path(src, args.out, args.to, multi, args.config)
        if not args.in_place:
            key = dst.resolve()
            if key in source_keys and key != src.resolve():
                raise ValueError(f"输出会覆盖输入文件: {dst}（来自 {src.name}）；请先改名或调整 -o")
            if key in destinations:
                other = destinations[key][1]
                raise ValueError(
                    f"输出文件重名: {dst.name}（{other} 与 {src} 会写到同一路径），"
                    f"请为它们指定不同的 -o 目录或先改名"
                )
            destinations[key] = (dst, src)
        planned.append((src, dst))

    if not args.dry_run and not args.in_place:
        for dst, src in destinations.values():
            if dst.exists() and not args.force:
                raise ValueError(f"输出文件已存在: {dst}（来自 {src.name}），使用 --force 覆盖")

    # 大文件在真正读入前提示内存与耗时；严格模式下整批中止，避免写到一半 OOM
    for src in files:
        if not check_file_size(src, args.strict_memory):
            return 2

    started = time.perf_counter()
    failures = 0
    skipped = 0
    total_chars = 0.0
    total_secs = 0.0

    for src, dst in planned:
        t0 = time.perf_counter()
        try:
            text, meta = read_text(src, args.encoding)

            source = args.from_mode
            if source == "auto":
                source = detect_script(text)
            config = args.config or resolve_config(source, args.to)
            if config is None:
                # 源语与目标语一致：这不是错误，跳过即可，不能让整批停下来
                print(f"· {src.name}: 已是{TARGET_NAMES.get(args.to, args.to)}，跳过")
                skipped += 1
                continue

            converted = convert_text(text, config, protect)
            target_eol = "keep" if args.eol == "keep" else args.eol
            display_eol = meta.eol if args.eol == "keep" else target_eol
            out_encoding = meta.encoding if args.output_encoding == "keep" else args.output_encoding
            if out_encoding in UTF16_ENCODINGS:
                if args.bom == "no":
                    raise ValueError("UTF-16 输出必须带 BOM，否则本工具无法再读回；请去掉 --bom no")
                target_bom = True  # 无 BOM 的 UTF-16 无法被 read_text 识别
            else:
                target_bom = meta.bom if args.bom == "keep" else args.bom == "yes"
                if args.bom == "keep" and out_encoding != meta.encoding:
                    # 换编码时不沿用源文件 BOM，避免 GB18030 文本被写成 UTF-8 BOM 等意外
                    target_bom = False

            if args.dry_run:
                total, pairs = changed_lines(text, converted, limit=5)
                shown = f"（仅显示前 {len(pairs)} 处）" if total > len(pairs) else ""
                print(f"· {src}  [{meta.encoding} -> {out_encoding} / {meta.eol}]  {config}  预览 {total} 处变化{shown}")
                for before, after in pairs:
                    print(f"    - {before.strip()[:90]}")
                    print(f"    + {after.strip()[:90]}")
            else:
                write_text(
                    dst,
                    converted,
                    encoding=out_encoding,
                    bom=target_bom,
                    eol=target_eol,
                    overwrite=args.force or args.in_place,
                )
                elapsed = time.perf_counter() - t0
                total_secs += elapsed
                total_chars += len(text)
                print(
                    f"✓ {src.name} -> {Path(dst).name}  {config}  {len(text):,} 字  "
                    f"[{meta.encoding} -> {out_encoding} / {display_eol}{' / BOM' if target_bom else ''}]  {elapsed:.2f}s"
                )
        except (ValueError, OSError) as exc:
            print(f"✗ {src.name}: {exc}", file=sys.stderr)
            failures += 1
            continue

    if not args.dry_run:
        done = len(files) - failures - skipped
        skip_note = f"（另有 {skipped} 个已是目标语，跳过）" if skipped else ""
        print(
            f"\n共 {done} 个文件{skip_note}，{int(total_chars):,} 字，"
            f"转换耗时 {total_secs:.2f}s，总耗时 {time.perf_counter() - started:.2f}s"
        )
    return 0 if failures == 0 else 2


def cmd_detect(args: argparse.Namespace) -> int:
    files = _expand(args.inputs, args.recursive)
    # 体检同样要全量读入，大文件先给内存提示
    for src in files:
        check_file_size(src, False)
    reports = []
    failures = 0
    for src in files:
        try:
            text, meta = read_text(src, args.encoding)
        except (ValueError, OSError) as exc:
            print(f"✗ {src.name}: {exc}", file=sys.stderr)
            failures += 1
            continue
        reports.append(analyze(src, text, meta))

    if args.json:
        print(json.dumps([r.as_dict() for r in reports], ensure_ascii=False, indent=2))
        return 0 if failures == 0 else 2

    for report in reports:
        print(f"\n{report.path}")
        print(
            f"  编码 {report.encoding}{' (BOM)' if report.bom else ''} / 换行 {report.eol} / "
            f"体积 {report.size / 1048576:.2f} MiB"
        )
        print(f"  行数 {report.lines:,} / 字符 {report.chars:,} / 汉字 {report.cjk:,} / 全角缩进段 {report.indent_paragraphs:,}")
        print(f"  章节标记 {report.chapters:,}")
        print(
            f"  繁体证据字 {report.trad_hits:,}（{_per_k(report.trad_hits, report.cjk):.1f}/千字）/ "
            f"简体证据字 {report.simp_hits:,}（{_per_k(report.simp_hits, report.cjk):.1f}/千字）"
        )
        print(f"  结论: {report.verdict}")
        if report.sample:
            print(f"  样例繁体字: {report.sample}")
    return 0 if failures == 0 else 2


def cmd_configs(_args: argparse.Namespace) -> int:
    print("OpenCC 可用配置:\n  " + ", ".join(available_configs()))
    print("\n繁简方向组合:")
    for source, target in sorted(CONFIG_MATRIX):
        print(f"  {source} -> {target}: {CONFIG_MATRIX[(source, target)]}")
    print("\n目标语:")
    for code, name in TARGET_NAMES.items():
        print(f"  {code}: {name}")
    return 0


def cmd_suggest(args: argparse.Namespace) -> int:
    files = _expand(args.inputs, args.recursive)
    # suggest 还要额外维护窗口集合，大文件比 convert 更吃内存
    for src in files:
        check_file_size(src, False)
    counter: Counter[str] = Counter()
    failures = 0
    for src in files:
        try:
            text, _ = read_text(src, args.encoding)
        except (ValueError, OSError) as exc:
            print(f"✗ {src.name}: {exc}", file=sys.stderr)
            failures += 1
            continue
        counter.update(collect_candidates(text))

    rows = rank_candidates(counter, args.min_count, args.top)
    if not rows and not failures:
        print("# 未发现残留繁体证据字候选：文件可能已完全转换，或专名已被 OpenCC 改写。")
        return 0

    if args.plain:
        for word, _count in rows:
            print(word)
    elif rows:
        print(f"# {len(rows)} 个候选（次数 / 词）；勾选后删掉次数列，即可作为 --protect 词表")
        for word, count in rows:
            print(f"{count}\t{word}")
    return 2 if failures else 0


def _positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError(f"需要正整数，得到 {value}")
    return number


OUTPUT_ENCODINGS = ("utf-8", "gb18030", "big5", "shift_jis", "utf-16-le", "utf-16-be")


def _output_encoding(value: str) -> str:
    if value == "keep":
        return value
    name = normalize_encoding(value)
    if name == "utf-16":  # 输出端必须明确字节序，否则写出时无法自描述
        name = "utf-16-le"
    if name not in OUTPUT_ENCODINGS:
        raise argparse.ArgumentTypeError(
            f"不支持的输出编码 {value}；可选 {', '.join(OUTPUT_ENCODINGS)} 或 keep"
        )
    return name


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="novel",
        description="中文小说文本工具：繁简转换（输出 UTF-8、保留换行）、文本体检",
    )
    parser.add_argument("--version", action="version", version=f"novel-tools {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("configs", help="列出可用的转换配置").set_defaults(func=cmd_configs)

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("inputs", nargs="+", help="文件或目录（目录默认只取一层）")
    common.add_argument("-r", "--recursive", action="store_true", help="目录递归查找")
    common.add_argument("--encoding", default="auto", help="输入编码，默认 auto（utf-8 / gb18030 / big5）")

    p_detect = sub.add_parser("detect", parents=[common], help="文本体检：编码、繁简倾向、章节数")
    p_detect.add_argument("--json", action="store_true", help="输出 JSON")
    p_detect.set_defaults(func=cmd_detect)

    p_conv = sub.add_parser("convert", parents=[common], help="繁简 / 地区用字转换")
    p_conv.add_argument(
        "--to",
        default="s",
        choices=sorted(TARGET_NAMES),
        help="目标语: s/t/tw/hk，或 sp（简体含大陆词汇，需配合 --from tw）",
    )
    p_conv.add_argument("--from", dest="from_mode", default="auto", choices=sorted(SOURCE_ALIASES), help="源语，默认 auto")
    p_conv.add_argument("--config", help="直接指定 OpenCC 配置，如 t2s、s2twp，覆盖 --from/--to")
    output_group = p_conv.add_mutually_exclusive_group()
    output_group.add_argument("-o", "--out", help="输出文件或目录")
    output_group.add_argument("--in-place", action="store_true", help="原地覆盖（谨慎）")
    p_conv.add_argument("--protect", help="保护词表文件，一行一词，转换时原样保留")
    p_conv.add_argument("--eol", default="keep", choices=("keep", "lf", "crlf"), help="换行风格，默认保持")
    p_conv.add_argument("--bom", default="keep", choices=("keep", "yes", "no"), help="BOM，默认保持")
    p_conv.add_argument(
        "--output-encoding",
        type=_output_encoding,
        default="utf-8",
        metavar="ENC",
        help="输出编码，默认 utf-8；keep 表示跟随源文件（utf-8 / gb18030 / big5 / shift_jis / utf-16-le / utf-16-be）",
    )
    p_conv.add_argument("--dry-run", action="store_true", help="只预览变化，不写文件")
    p_conv.add_argument("--force", action="store_true", help="允许覆盖已存在的输出文件")
    p_conv.add_argument(
        "--strict-memory",
        action="store_true",
        help="输入超过 120 MiB 时直接报错（默认只提示内存与耗时）",
    )
    p_conv.set_defaults(func=cmd_convert)

    p_sug = sub.add_parser("suggest", parents=[common], help="扫描残留繁体字，给出保护词候选")
    p_sug.add_argument("--min-count", type=_positive_int, default=2, help="最少出现次数，默认 2")
    p_sug.add_argument("--top", type=_positive_int, default=20, help="最多输出多少个候选，默认 20")
    p_sug.add_argument("--plain", action="store_true", help="只输出词，一行一个，可直接存为保护词表")
    p_sug.set_defaults(func=cmd_suggest)
    return parser


def _configure_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(errors="backslashreplace")
            except (OSError, ValueError):
                pass


def main(argv: list[str] | None = None) -> int:
    _configure_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except (ValueError, OSError) as exc:
        print(f"错误: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover - 模块入口
    raise SystemExit(main())
