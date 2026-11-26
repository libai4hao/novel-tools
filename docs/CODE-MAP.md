# 代码地图

维护用的符号级索引：知道「改哪个功能该动哪个函数」。本文件由 `scripts/check_docs.py` 对照 AST 校验，路径与符号写错会直接让测试失败。

## 目录树

```
novel-tools/
├─ README.md                 # 使用者文档
├─ pyproject.toml            # 打包、依赖、console script
├─ LICENSE
├─ docs/
│  ├─ ARCHITECTURE.md        # 分层、数据流、关键决策
│  ├─ TECH-STACK.md          # 技术选型与取舍
│  ├─ TEST-PLAN.md           # 测试计划、用例与执行记录
│  ├─ ROADMAP.md             # 下一阶段事项与验收标准
│  └─ CODE-MAP.md            # 本文件
├─ scripts/
│  └─ check_docs.py          # 文档 ↔ 代码一致性检查
├─ .github/workflows/
│  └─ tests.yml              # CI：测试 + 覆盖率 + 文档检查
├─ src/novel_tools/
│  ├─ __init__.py            # 版本号
│  ├─ cli.py                 # 命令行编排
│  ├─ convert.py             # 转换与保护词
│  ├─ detect.py              # 文本体检
│  ├─ memory.py              # 大文件内存预检
│  ├─ suggest.py             # 保护词候选
│  └─ encoding.py            # 编码 / BOM / 换行 IO
└─ tests/
   ├─ fixtures/繁体样例.txt
   ├─ test_cli.py
   ├─ test_convert.py
   ├─ test_detect.py
   ├─ test_encoding.py
   └─ test_docs_consistency.py
```

## 符号索引

### src/novel_tools/encoding.py — IO 层

| 符号 | 职责 |
| --- | --- |
| `sniff_encoding(raw)` | 拒绝 UTF-32 BOM；按支持 BOM → UTF-8 → gb18030/big5/shift_jis 打分，全角假名优先 Shift-JIS |
| `sniff_eol(raw)` | 按字节统计 CRLF / LF / CR，返回 `crlf`/`lf`/`cr`/`mixed` |
| `sniff_eol_text(text)` | 按完整解码文本判断换行；`read_text` 用它避免采样区外换行漏检 |
| `read_text(path, encoding)` | 读全文并返回 `(text, TextMeta)`；未知编码、UTF-32 BOM 与解码失败均抛 `ValueError`；行数统计 CRLF/CR/LF |
| `write_text(path, text, encoding, bom, eol, overwrite)` | 唯一临时文件 + 原子替换；覆盖时保留原文件模式；不覆盖时硬链接抢占，不支持硬链接的文件系统降级为 `O_EXCL` 占位；异常清理临时文件 |
| `_claim_target(tmp, path)` | `overwrite=False` 的抢占逻辑：`os.link` → 失败按 errno 回退 `O_CREAT\|O_EXCL` → `os.replace` |
| `LINK_UNSUPPORTED_ERRNOS` | 触发降级的 errno 集合（EPERM/EACCES/EXDEV/ENOSYS/EINVAL/EOPNOTSUPP） |
| `_exists_error(path)` | 统一的“目标已存在”报错文案 |
| `encode_text(text, encoding, bom, eol)` | 纯函数：换行归一化 + 编码 + BOM 前缀 |
| `TextMeta` | 编码 / BOM / EOL / 体积 / 行数 的载体，`as_dict()` 供 JSON 输出 |
| `_replace_with_retry(src, dst)` | Windows 并发替换偶发 `PermissionError` 时短暂重试 |
| `_decode_prefix(data, encoding)` | 采样前缀解码，丢弃被截断的尾部字节 |
| `_cjk_ratio(text)` | 候选编码打分用的 CJK 占比 |
| `_has_fullwidth_kana(text)` | 日文 Shift-JIS 的强特征评分；半角假名不作为依据 |
| `_line_count(text)` | 统一统计 CRLF / CR / LF，兼容 CR-only 与无末尾换行 |
| `_UNSUPPORTED_BOMS` | 需明确拒绝的 UTF-32 LE/BE BOM，避免误判为 UTF-16 |
| `_eol_from_counts(crlf, cr, lf)` | 换行统计的唯一判定逻辑 |
| `_apply_eol(text, eol)` | 统一换行到目标风格 |
| `LEGACY_CANDIDATES` | 无 BOM 时的候选编码顺序 |

### src/novel_tools/convert.py — 转换层

| 符号 | 职责 |
| --- | --- |
| `convert_text(text, config, protect)` | 核心转换；有保护词时按词切片，仅转换普通片段 |
| `resolve_config(source, target)` | 由 `(source, target)` 查 `CONFIG_MATRIX` 得到 OpenCC 配置名 |
| `detect_script(text, sample_chars)` | `--from auto`：用前 20 万字判 `t` / `s` |
| `load_protect_words(path)` | 读保护词表，忽略空行与 `#` 注释 |
| `available_configs()` | 列出已安装 OpenCC 的 `config/*.json` |
| `preview_pairs(old, new, limit)` | `--dry-run` 的行级差异对照 |
| `CONFIG_MATRIX` | `(source, target) -> t2s / s2tw / tw2sp …` 的唯一真值 |
| `TARGET_NAMES` | 目标语代码与中文名，同时是 `--to` 的 choices |
| `SOURCE_ALIASES` | `--from` 的合法取值（含 `auto`） |
| `_converter(config)` | `OpenCC` 实例缓存；配置不可用时转成可读错误 |

### src/novel_tools/detect.py — 体检层

| 符号 | 职责 |
| --- | --- |
| `analyze(path, text, meta)` | 生成 `Report`：CJK 数、证据字命中、章节数、缩进段 |
| `char_sets()` | 从 OpenCC 词典算出「繁体专属字」「简体专属字」 |
| `Report` | 体检结果；`as_dict()` 为 `--json` 的序列化结构 |
| `_verdict(cjk, trad, simp)` | 按每千字命中率给出结论文字 |
| `_load_pairs(name)` | 解析 `TSCharacters.txt` / `STCharacters.txt` 的 `键\t值…` 格式 |
| `_dict_dir()` | 定位已安装 OpenCC 的 `dictionary/` |
| `CHAPTER_RE` | 章节标题正则：`第…章/節/回/話/卷/集/部/篇` |
| `INDENT_RE` | 全角双空格缩进段正则 |

### src/novel_tools/memory.py — 预检层

| 符号 | 职责 |
| --- | --- |
| `check_file_size(path, strict)` | 超过 120 MiB 时向 stderr 提示内存与耗时；`strict` 直接返回 False |
| `estimate_peak_bytes(size)` | 峰值内存估算：文件大小 × 15 |
| `estimate_seconds(size)` | 耗时估算：0.65 s/MB |
| `LARGE_FILE_BYTES` | 大文件阈值，120 MiB |
| `MEMORY_MULTIPLIER` | 实测内存倍数，15 |
| `SECONDS_PER_MB` | 实测吞吐，0.65 s/MB（十进制 MB） |

### src/novel_tools/suggest.py — 候选层

| 符号 | 职责 |
| --- | --- |
| `suggest_candidates(text, min_count, top)` | 扫描残留繁体字，返回 `(片段, 次数)` 并按热度排序 |
| `collect_candidates(text)` | 统计包含证据字的 2–4 字片段；同一窗口按出现位置去重，避免多个证据字重复计数 |
| `rank_candidates(counts, min_count, top)` | 次数过滤；同次数时长片段覆盖短片段 |
| `EDGE_CHARS` | 片段两端的虚词/动词集合，用于降噪 |
| `CJK_RE` | 片段只允许 CJK 汉字 |
| `WINDOW_SIZES` | 统计窗口 2 / 3 / 4 字 |

### src/novel_tools/cli.py — 编排层

| 符号 | 职责 |
| --- | --- |
| `main(argv)` | 入口；配置 stdio 容错输出、解析参数、分发子命令、把异常收敛成退出码 |
| `_configure_stdio()` | stdout/stderr 使用 `backslashreplace`，避免 GBK 等 locale 在写盘后因摘要编码失败而中断 |
| `build_parser()` | 全部子命令与参数的唯一定义处 |
| `cmd_convert(args)` | 批量转换：预检输出重名 / 覆盖其他输入 / 已存在 → 大文件内存提示 / 严格拦截 → 读 → 定向 → 转换 → 写 → 摘要；逐文件读写 `OSError` 续跑；`--eol keep` 原样保留换行 |
| `cmd_detect(args)` | 批量体检，支持 `--json`；逐文件读取 `OSError` 续跑 |
| `cmd_configs(args)` | 打印 OpenCC 配置与方向矩阵 |
| `cmd_suggest(args)` | 扫描残留繁体字，聚合候选并输出表格或纯词表；逐文件读取 `OSError` 续跑 |
| `_expand(inputs, recursive)` | 展开文件 / 目录（`.txt` / `.md`）并按真实路径去重 |
| `_out_path(src, out, target, multi, config)` | 只算输出路径（目录、单文件、或默认 `原名.tag.txt`），不创建目录 |
| `_per_k(hits, cjk)` | 每千字命中率，`cjk=0` 时返回 0（英文文本不除零） |
| `TAG` | 目标语 → 输出标签（`simp` / `trad` / `tw` / `hk`） |
| `CONFIG_TAGS` | `--config` 指定配置时覆盖标签，避免 s2tw 产出 `.simp.txt` |
| `_output_encoding(value)` | 输出编码参数校验：别名归一、拒绝未知编码、`keep` 直通 |
| `OUTPUT_ENCODINGS` | 允许的输出编码集合（utf-8 / gb18030 / big5 / shift_jis / utf-16-le / utf-16-be） |

### src/novel_tools/__init__.py

| 符号 | 职责 |
| --- | --- |
| `__version__` | 包版本，同时供 `novel --version` 使用 |

## 命令行接口

| 命令 | 参数 | 实现 |
| --- | --- | --- |
| `novel convert` | `--to`、`--from`、`--config`、`-o/--out`、`--in-place`、`--protect`、`--eol`、`--bom`、`--output-encoding`、`--dry-run`、`--force`、`--strict-memory`、`-r/--recursive`、`--encoding` | `cmd_convert` |
| `novel detect` | `--json`、`-r/--recursive`、`--encoding` | `cmd_detect` |
| `novel configs` | 无 | `cmd_configs` |
| `novel suggest` | `--min-count`、`--top`、`--plain`、`-r/--recursive`、`--encoding` | `cmd_suggest` |

退出码：0 成功；2 输入错误 / 解码失败 / 拒绝覆盖 / 不支持的转换组合。

## 三条关键调用链

1. **繁转简（批量）**
   `main` → `build_parser` → `cmd_convert` → `_expand` → `check_file_size` → `read_text` → `detect_script` → `resolve_config` → `convert_text` → `_out_path` → `write_text`
2. **体检 JSON**
   `main` → `cmd_detect` → `read_text` → `analyze` → `char_sets` → `Report.as_dict`
3. **保护词转换**
   `load_protect_words` → `convert_text`（正则切片）→ OpenCC 逐片段转换 → 拼回

## 测试地图

| 测试文件 | 覆盖对象 |
| --- | --- |
| `tests/test_encoding.py` | 编码嗅探边界（BOM / 1 MiB 截断 / 非法字节 / 未知 codec / Shift-JIS 全角假名 / UTF-32 BOM 拒绝）、完整文本 EOL、混合 EOL、CR-only 行数、UTF-16 LE/BE 读回、GB18030 + CRLF 往返、BOM 与 GB18030 冲突、原子写故障注入 / 权限保持 / 并发覆盖 / 不覆盖抢占 / 替换重试 |
| `tests/test_convert.py` | 词级转换与一对多、异体往返、保护词最长匹配 / 边界 / 正则元字符、方向矩阵、非法配置、采样窗口 |
| `tests/test_detect.py` | 判定阈值全分支、章节正则变体、缩进段、空文本 / 英文文本、词典解析容错、JSON 结构 |
| `tests/test_cli.py` | 四个子命令端到端：目录平铺/递归、默认命名与 `--config` 标签、输出预检与重名 / 覆盖其他输入、输出编码、GBK stdout、`--in-place`/`-o` 互斥、输入去重、GB18030→UTF-8、混合 / 采样区外 / 少数 EOL、批量失败与逐文件读写 `OSError` 续跑、大样本保护词、大文件提示 / 严格拦截、parser 校验、`--version` |
| `tests/test_memory.py` | 内存估算、阈值边界、警告与严格拒绝 |
| `tests/test_suggest.py` | 证据字上下文、窗口按位置去重、长片段覆盖、最少次数、标点边界、排序 |
| `tests/test_docs_consistency.py` | 本文件的路径/符号、README 与 docs 的链接和 CLI 参数、检查器负例 |

## 外部数据

| 资源 | 位置 | 用途 |
| --- | --- | --- |
| OpenCC 配置 | `opencc/config/*.json` | `available_configs`、转换配置合法性 |
| `TSCharacters.txt` | `opencc/dictionary/` | 繁→简字形表，用于繁体证据字 |
| `STCharacters.txt` | `opencc/dictionary/` | 简→繁字形表，用于简体证据字 |
| 测试样例 | `tests/fixtures/繁体样例.txt` | 小体量繁体文本，覆盖缩进 / 章节 / 专名 |

## 质量门禁

| 门禁 | 命令 | 阈值 |
| --- | --- | --- |
| 测试 | `python -m pytest -q`（或 `python -m unittest discover -s tests`） | 165 用例；Windows 为 164 passed / 1 skipped（POSIX 权限用例） |
| 覆盖率 | `python -m coverage run -m pytest -q` → `python -m coverage report` | ≥95%，当前 657 语句 100% |
| 文档一致性 | `python scripts/check_docs.py` | 0 问题 |
| CI | `.github/workflows/tests.yml` | 10 组：3.10–3.13 × Ubuntu/Windows，3.9 × ubuntu-22.04/Windows |

## 一致性检查

```powershell
python scripts/check_docs.py      # 失败时逐条列出问题
python -m unittest tests.test_docs_consistency -v
```

检查内容：

1. 上方符号索引里的每个文件存在，且符号能在 AST 中找到；
2. `src/` 下每个 `.py` 都出现在符号索引中（新增模块不能忘记登记）；
3. README 与 `docs/*.md` 里出现的 `--参数` 都在 argparse 中定义；
4. 文档里出现的 `novel <子命令>` 都是真实子命令；
5. README 引用的 `docs/*.md` 链接都存在。


