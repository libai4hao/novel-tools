# novel-tools 测试计划与执行记录

| 项 | 值 |
|---|---|
| 项目版本 | `0.2.1`（默认输出 UTF-8） |
| 文档版本 | `1.6`（2026-12-19） |
| 依据 | 仓库 `main` 源码、`README.md`、`docs/ARCHITECTURE.md`、`docs/TECH-STACK.md`、`docs/CODE-MAP.md`、`tests/`、CI 配置，以及 30 MB 级小说样本 |
| 测试类型 | 单元测试、CLI 集成测试、编码/文件往返、大文件验收、文档一致性检查、并发与故障注入 |

> 本文只记录在本仓库当前代码上实际执行过的结果。未执行或环境阻塞的项目明确标注，不记为通过。

## 0 复核说明（相对 1.0）

上一版（1.0）在缺少 OpenCC 的环境中执行，全量测试为 `50 passed / 52 failed`，覆盖率与大文件转换均未验证，结论为“部分通过”。本次复核确认：

- 那些失败是环境缺 `opencc` 导致，不是产品缺陷；在依赖完整的环境中 196 个用例纳入回归（Windows 为 194 passed / 2 skipped，跳过 POSIX 权限用例）。
- 1.0 提出的 P1/P2/P3 建议已全部落成代码与测试（见第 8 节），本文数据全部重跑。
- 1.0 的样本事实（大小、编码、字符/行/汉字/章节/缩进、SHA-256）与本次一致，予以保留。
- 1.0 的“UTF-16 读取未覆盖”“同名批量输出未处理”“`--in-place` 组合语义未固化”等缺口已补齐，不再是待验证项。

## 1 测试目标与范围

验证繁简及地区用字转换前后，能否正确识别文本、完成转换，并正确处理输出编码（默认 UTF-8，keep 时保持原编码）以及 BOM、换行和排版；同时验证 CLI 参数、批处理、输出命名、覆盖策略与文档索引的一致性。

| 模块 | 测试范围 | 对应代码 / 测试 |
|---|---|---|
| 编码处理 | UTF-8、BOM、GB18030、Big5/Shift-JIS 候选、UTF-16、解码失败、编码别名 | `encoding.py` / `tests/test_encoding.py` |
| 换行与写入 | LF、CRLF、CR、混合换行、BOM 重写、原子写、并发写、禁止覆盖 | `encoding.py` / `tests/test_encoding.py` |
| 繁简转换 | 通用繁简、台湾/香港配置、短语上下文、一对多字形 | `convert.py` / `tests/test_convert.py` |
| 专名保护 | 注释/空行、重复词、长词优先、正则元字符、词边界 | `convert.py` / `tests/test_convert.py` |
| 文本体检 | 繁简证据字、混合/中性文本、章节标记、全角缩进、JSON 字段 | `detect.py` / `tests/test_detect.py` |
| CLI | 文件/目录/递归、多文件输出、默认命名、`--force`、`--in-place`、`--dry-run`、退出码 | `cli.py` / `tests/test_cli.py` |
| 文档一致性 | 符号索引、模块登记、CLI 参数、子命令、Markdown 链接 | `scripts/check_docs.py` / `tests/test_docs_consistency.py` |

不在当前版本范围：EPUB/PDF 转换、自动分章、版面重排、乱码修复。

## 2 测试环境

### 2.1 本地实测环境

- Windows，Python 3.11.4，Git Bash；本轮回归与隔离安装验收均使用该解释器。
- 运行依赖 `opencc-python-reimplemented 0.1.7`；开发依赖 `pytest 7.4.0`、`coverage 7.17.4`、`pyflakes 3.0.1`（覆盖率工具安装在临时目录，本轮使用纯 Python tracer）。

### 2.2 CI 矩阵

`.github/workflows/tests.yml` 覆盖 10 个测试作业：Linux 跑满 Python 3.9 / 3.10 / 3.11 / 3.12 / 3.13 / 3.14 / 3.15（3.9 在 `ubuntu-latest` 已无构建，固定 ubuntu-22.04），Windows 取 3.9 / 3.13 / 3.15 三档。平台差异（路径、权限、换行）与版本差异（语法、弃用）基本正交，Windows 三档足以覆盖，同时把节省的作业额度用来补齐 3.14 / 3.15 这两个最新版本。

3.14 / 3.15 在本地实测通过（194 passed / 2 skipped / 16 subtests，721 语句 100% 覆盖、`pyflakes` 无告警、文档一致），因此不在矩阵里标 experimental，直接作为必需门禁。

矩阵每组只跑 `coverage run -m pytest` 与 `coverage report`；另有一个 `quality` 作业（ubuntu-latest + 3.15）依次跑 `pyflakes`、`compileall`、`python -W error::DeprecationWarning -m pytest -q`（弃用告警当错误，提前暴露新版本问题）、`scripts/check_docs.py`（其中一项是版本一致性：`pyproject.toml` 的 `version` 必须等于 `novel_tools.__version__`），再 `pip wheel` 打 wheel、装进干净 venv，用安装出来的 `novel` 做一次「繁体文件 → 简体」冒烟并 `grep` 校验产物。这条链路此前完全没有 CI 覆盖：测试走的是可编辑安装，入口脚本与 wheel 元数据（`entry_points`、`license-files`）坏了只有发版时才会发现；版本号写在 `pyproject.toml` 与 `__init__.py` 两处，此前只能靠人记得同步。

工作流级配置：`permissions: contents: read`、`concurrency` 取消同分支旧运行、每个作业 `timeout-minutes`、`setup-python` 按 `pyproject.toml` 缓存 pip 依赖，并支持 `workflow_dispatch` 手动触发与 `v*` tag 触发。动作与开发依赖的升级交给 `.github/dependabot.yml`（按月分组），避免再出现本次复核发现的动作主版本落后四代的情况。

### 2.3 安装

在项目根目录：

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
```

## 3 执行方式

```powershell
python -m pytest -q                              # 全量
python -m coverage run -m pytest -q; python -m coverage report
python -m pyflakes src tests scripts             # 静态检查
python scripts/check_docs.py                     # 文档一致性
python -m compileall -q src tests scripts        # 语法编译
```

覆盖率配置在 `pyproject.toml`：只统计 `src/novel_tools`，`fail_under = 95`。

## 4 用例与验收标准

### 4.1 编码与文件读写

| ID | 场景 | 预期结果 | 自动化落点 |
|---|---|---|---|
| ENC-001 | UTF-8 无 BOM | 识别为 UTF-8，BOM=false | `test_utf8_without_bom` |
| ENC-002 | UTF-8 BOM | 识别 BOM，返回文本不含 BOM 字符 | `test_utf8_with_bom` |
| ENC-003 | GB18030 | 自动识别或按 `--encoding` 解码 | `test_gb18030` |
| ENC-004 | 采样末尾截断多字节字符 | 不误判编码 | `test_truncated_sample_still_utf8` |
| ENC-005 | 非法字节 / 错误编码 | 报错并提示 `--encoding`，不静默丢数据 | `test_decode_failure_message` |
| ENC-006 | 别名 `utf8`、`gbk` | 规范化为内部编码名 | `test_explicit_encoding_aliases` |
| ENC-007 | 空文件 | 空文本、0 行、默认 LF | `test_empty_file` |
| ENC-008 | BOM + CRLF 重写 | 输出字节符合指定 BOM 与换行 | `test_bom_and_eol_rewrite` |
| ENC-009 | GB18030 往返 | 编码、内容、CRLF 保持 | `test_preserve_gb18030_and_crlf` |
| ENC-010 | GB18030 请求 BOM | 明确报错，不静默忽略 | `test_bom_rejected_for_gb18030` |
| ENC-011 | UTF-16 LE/BE 带 BOM 读回 | 解码正确，BOM 与换行往返一致 | `test_utf16_le_roundtrip`、`test_bom_for_utf16` |
| ENC-012 | 显式 `utf8` + BOM | 先归一别名再判 BOM，BOM 被剥离 | `test_explicit_utf8_with_bom` |
| ENC-013 | 未知输入编码 | 抛 `ValueError`；CLI 返回 2 且无 traceback | `test_unknown_encoding_raises_value_error`、`test_invalid_input_encoding_returns_clean_error` |
| ENC-014 | Shift-JIS 日文 | 全角假名占比高时判为 Shift-JIS；假名占比不高时也不能被 gb18030 抢走 | `test_shift_jis_with_kana`、`test_shift_jis_without_dominant_kana` |
| ENC-015 | UTF-32 LE/BE BOM | 明确抛 `ValueError`，不误当 UTF-16 留下 NUL | `test_utf32_bom_is_rejected` |
| ENC-016 | 8 句真实 Big5 | 全部识别为 big5，文件读回原文（回归：曾被 gb18030 静默误解码） | `test_big5_is_not_misread_as_gb18030`、`test_big5_file_reads_back_intact`、`test_legacy_score_prefers_correct_decode` |
| ENC-017 | 半角假名 | 计入扣分项，不参与 Shift-JIS 加分 | `test_halfwidth_kana_is_penalised` |
| ENC-018 | 采样前缀 ≤7 字节 | 回退不把样本剥空，短样本不被误认成 UTF-8 | `test_decode_prefix_never_empties_short_sample`、`test_short_gb18030_sample_detected` |
| ENC-019 | `utf16` 别名 | 读写都归一成 LE/BE；`--bom no` 不再被 codec 自带 BOM 破坏；无 BOM 输入明确报错 | `test_utf16_alias_does_not_smuggle_bom`、`test_utf16_alias_resolves_byte_order_from_bom`、`test_utf16_alias_without_bom_is_rejected` |
| ENC-020 | 编码别名归一 | `utf8` / `GBK` / `sjis` / `utf16` 统一到内部名字，CLI 与 IO 共用一份表 | `test_normalize_encoding_aliases` |

### 4.2 换行、原子写入与覆盖策略

| ID | 场景 | 预期结果 | 自动化落点 |
|---|---|---|---|
| IO-001 | LF / CRLF / CR | 分别识别并按目标风格写出 | `test_eol_styles`、`test_eol_cr`、`test_eol_lf` |
| IO-002 | 混合 / 采样区外 / 少数换行 | `--eol keep` 原样保留，不因检测风格而统一 | `test_mixed_eol`、`test_mixed_eol_preserved`、`test_keep_eol_preserves_late_crlf`、`test_keep_eol_preserves_minority_eol`、`test_eol_detection_uses_full_text` |
| IO-003 | `--eol lf` / `--eol crlf` | 按显式参数统一 | `test_bom_and_eol_rewrite` |
| IO-004 | 目标已存在且无 `--force` | 写盘前预检，整批拒绝，退出码 2 | `test_no_overwrite`、`test_preflight_refuses_batch_when_target_exists` |
| IO-005 | `--force` | 覆盖已有目标 | `test_force_overwrites_existing_output` |
| IO-006 | 原子写正常完成 | 内容完整，不遗留 `.tmp` | `test_overwrite_replaces_atomically` |
| IO-007 | 写入中途异常 | 目标保持完整，临时文件被清理 | `test_failure_keeps_target_and_cleans_temp` |
| IO-008 | 两个线程同时写同一目标 | 不因临时文件名冲突产生串写 | `test_concurrent_overwrite_ends_with_complete_file` |
| IO-009 | `overwrite=False` 并发竞争 | 只有一方成功，另一方拒绝，目标不被写坏 | `test_no_overwrite_is_atomic_under_race` |
| IO-010 | Windows 替换偶发冲突 | 重试后成功；重试耗尽则报错 | `test_replace_retries_then_succeeds`、`test_replace_retry_exhausted` |
| IO-011 | 两个独立进程同时写同一目标 | 输出等于其中一个完整载荷，不串写；失败方有明确错误 | `test_multiprocess_overwrite_ends_with_one_complete_file`、`test_multiprocess_no_overwrite_only_one_wins` |
| IO-012 | 文件系统不支持硬链接（FAT32/SMB） | 降级为 `O_EXCL` 占位仍只有一个成功；已有目标照常拒绝 | `test_no_overwrite_falls_back_when_link_unsupported`、`test_fallback_still_refuses_existing_target`、`test_fallback_exclusive_claim_under_race` |
| IO-013 | 降级路径替换失败 | 删除空占位符，目标不留空文件；其他 errno 不吞掉 | `test_fallback_removes_placeholder_when_replace_fails`、`test_link_error_other_than_unsupported_is_reraised` |
| IO-014 | 覆盖已有文件 | 原子替换后保留原 POSIX 文件模式 | `test_overwrite_preserves_file_mode` |
| IO-015 | CR-only 文本 | 行数正确，兼容有 / 无末尾换行 | `test_cr_only_line_count` |
| IO-016 | 新建输出文件 | 按 `0o666 & ~umask` 落权限，不沿用 `mkstemp` 的 0600 | `test_new_file_uses_umask_not_mkstemp_0600` |

### 4.3 繁简转换与专名保护

| ID | 场景 | 预期结果 |
|---|---|---|
| CVT-001 | `t2s` | 繁体按 OpenCC 词典转换 |
| CVT-002 | `s2t` | 多义字按短语上下文转换 |
| CVT-003 | `s2tw` | 台湾词汇符合对应配置 |
| CVT-004 | `tw2sp` | 仅当源语为 `tw` 时支持 |
| CVT-005 | 不支持的源/目标组合 | 可读错误并列出支持组合 |
| CVT-006 | 保护词命中 | 原样保留，其余片段照常转换 |
| CVT-007 | 保护词重叠 | 长词优先，短词不截断长词 |
| CVT-008 | 保护词含正则元字符 | 按字面匹配，不当正则 |
| CVT-009 | 空保护词表、重复词 | 无异常、无重复副作用 |
| CVT-010 | `--dry-run` | 只打印预览，不生成/覆盖文件 |

自动化：`tests/test_convert.py`；CLI 侧 `test_protect_via_cli`、`test_dry_run_does_not_write`、`test_to_sp_from_tw`、`test_to_sp_requires_tw_source`。

### 4.4 文本体检

| ID | 场景 | 预期结果 | 自动化落点 |
|---|---|---|---|
| DET-001 | 繁体为主 | 判为偏繁体 | `tests/test_detect.py` |
| DET-002 | 简体为主 | 判为偏简体 | 同上 |
| DET-003 | 繁简混合 | 达阈值判为混杂 | 同上 |
| DET-004 | 中性字形 / 无中文 | 不误判；cjk=0 不做除法 | `test_detect_english_file` |
| DET-005 | 章节标记 | 统计 `第…章/節/回/話/卷/集/部/篇` | `tests/test_detect.py` |
| DET-006 | 全角缩进 | 统计两全角空格开头的段落 | 同上 |
| DET-007 | JSON 输出 | 字段可解析、数值一致 | `test_detect_json`、`test_detect_directory_json_multiple` |
| DET-008 | 解码失败 | 返回退出码 2，不返回“0 汉字” | `test_detect_decode_failure_returns_2` |
| DET-009 | 样例繁体字 | 去重、上限 40 个，超出以 `…` 结尾 | `test_sample_is_capped`、`test_dedupes_sample_by_first_occurrence` |
| DET-010 | 扩展 B 汉字 | 计入汉字分母，每千字命中率不超过 1000 | `test_supplementary_plane_chars_count_as_cjk` |
| DET-011 | 大文件体检 | 与 convert 一样先提示预计内存 | `test_detect_warns_on_large_file` |

### 4.5 CLI 集成

| ID | 场景 | 预期结果 | 自动化落点 |
|---|---|---|---|
| CLI-001 | 单文件转换 | 输出正确，原文件不变 | `test_convert_writes_simplified` |
| CLI-002 | 默认命名 | 按目标生成 `.simp` / `.trad` / `.tw` / `.hk` | `test_default_output_naming_*` |
| CLI-003 | `--config` 覆盖方向 | 配置生效，文件名标签跟随配置 | `test_config_overrides_naming_tag` |
| CLI-004 | `--in-place` | 原路径更新，遵循 BOM/EOL | `test_in_place_with_bom_and_eol` |
| CLI-005 | 单层目录 | 只处理第一层 | `test_directory_flat_and_recursive` |
| CLI-006 | `-r` | 处理子目录 | 同上 |
| CLI-007 | 多输入 | 输出到目录；同名冲突或覆盖其他输入时写盘前整批拒绝 | `test_multiple_inputs_into_output_dir`、`test_duplicate_output_names_rejected`、`test_batch_rejects_output_that_is_another_input` |
| CLI-008 | 空目录 / 不存在路径 | 退出码 2 | `test_empty_directory_errors`、`test_missing_input` |
| CLI-009 | 批处理部分失败 | 转换 / 体检 / 候选的逐文件读写 `OSError` 均继续处理，最终退出码 2 | `test_batch_continues_after_failure`、`test_batch_continues_after_read_oserror`、`test_batch_continues_after_write_oserror`、`test_detect_continues_after_read_oserror`、`test_suggest_continues_after_read_oserror` |
| CLI-010 | `configs` / `--version` / `--help` | 正常输出 | `test_configs`、`test_version` |
| CLI-011 | `--in-place` 与 `-o` 同时给出 | 参数互斥，直接报错 | `test_out_and_in_place_are_mutually_exclusive` |
| CLI-012 | 同一输入重复传入 | 去重后只转换一次 | `test_same_input_twice_is_deduped` |
| CLI-013 | 输入超过 120 MiB | 默认提示预计内存/耗时并继续；`--strict-memory` 报错且不产出文件 | `test_large_input_warns_but_continues`、`test_strict_memory_aborts_before_writing` |
| CLI-014 | 输出编码 | 默认转 UTF-8；`--output-encoding keep` 保留 GB18030；换编码不沿用源 BOM；非法编码被拒绝 | `test_gb18030_roundtrip`、`test_output_encoding_keep_preserves_source`、`test_transcode_drops_source_bom`、`test_invalid_output_encoding_rejected` |
| CLI-015 | GBK stdout | 状态字符不可编码时转义，批量转换仍全部完成并返回 0 | `test_gbk_stdout_does_not_abort_batch`、`test_stdio_configuration_ignores_reconfigure_errors` |
| CLI-016 | 同向文件混排 | 已是目标语时打印跳过、批次继续、其余文件照常写出，退出码 0 | `test_same_direction_file_is_skipped_in_batch`、`test_default_convert_on_simplified_input_succeeds` |
| CLI-017 | UTF-16 输出 | 强制写 BOM 且能再读回；`--bom no` 明确报错而不是产出坏文件 | `test_utf16_output_carries_bom_and_reads_back`、`test_utf16_output_rejects_explicit_no_bom` |
| CLI-018 | `--dry-run` 总数 | 报真实变化行数，另注明只显示前 5 处 | `test_dry_run_reports_total_not_preview_limit`、`test_changed_lines_reports_total_beyond_limit` |
| CLI-019 | 同一目录重跑 `-r` | 目录扫描跳过上次生成的 `原名.tag.txt`；显式点名的同名文件仍处理 | `test_rerun_over_directory_ignores_generated_outputs`、`test_explicit_generated_name_still_processed` |
| CLI-020 | 输出编码别名 | `utf16` / `sjis` 归一后再校验，`keep` 直通 | `test_utf16_output_encoding_alias_normalized` |
| CLI-021 | `suggest` 大文件 | 与 convert 一样先提示预计内存 | `test_suggest_warns_on_large_file` |

### 4.6 保护词候选

| ID | 场景 | 预期结果 | 自动化落点 |
|---|---|---|---|
| SUG-001 | 残留证据字上下文 | 提取 2–4 字片段并计数 | `suggest_candidates` 用例 |
| SUG-002 | 同次数长短片段重叠 | 只保留长片段（穿界門 不拆成 界門） | `test_longer_candidate_suppresses_equal_count_substring` |
| SUG-003 | 标点 / 虚词边界 | 不跨标点拼词，两端虚词被过滤 | `test_window_stops_at_punctuation` |
| SUG-004 | `--plain` / 无候选 | 纯词表可直接保存；无候选给出说明且退出码 0 | `test_suggest_plain_output`、`test_suggest_without_candidates` |
| SUG-005 | 同一窗口含多个证据字 | 每次出现只计数一次；不同位置的重复片段分别计数 | `test_window_is_counted_once_per_occurrence` |
| SUG-006 | 长片段与短片段次数不同 | 不互相覆盖，两条都保留 | `test_suppression_only_within_same_count` |
| SUG-007 | 数万候选 | 排序在线性量级完成（旧实现 O(n²)，3.6 万候选约 60 s） | `test_rank_scales_to_many_candidates` |

## 5 大文件验收

### 5.1 样本信息

样本：`我有一扇穿界门.txt`（放在项目外，通过命令行路径传入）。

| 指标 | 实测 |
|---|---:|
| 大小 | 30,288,241 bytes（28.89 MiB） |
| 编码 / BOM / 换行 | UTF-8 / 无 / LF |
| 字符数 | 10,446,182 |
| 行数 | 394,933 |
| 汉字数 | 7,382,644 |
| 章节标记 | 2,910 |
| 全角缩进段 | 379,745（`detect` 行首口径；朴素子串计数为 379,748） |
| SHA-256 | `A82F4028CF8341995D27C00094584264FC9C0C89D1405D25451A2F9B75F41B0A` |

### 5.2 执行命令

```powershell
novel detect ".\我有一扇穿界门.txt"
novel convert ".\我有一扇穿界门.txt" -o ".\out\"
novel convert ".\我有一扇穿界门.txt" --protect ".\protect.txt" -o ".\out\protected\"
novel detect ".\out\protected\我有一扇穿界门.simp.txt"
```

保护词表两行有效词：`穿界門`、`妖怪閒者`。

### 5.3 验收标准与结果

| 标准 | 结果 |
|---|---|
| 未用 `--in-place` 时源文件不被修改 | 通过（SHA-256 未变） |
| 默认输出 UTF-8；`--eol keep` / `--bom keep` 保持换行与 BOM 策略 | 通过（样本源为 UTF-8，无 BOM、LF） |
| 行数前后一致 | 通过（394,933 → 394,933） |
| 全角缩进段一致 | 通过（379,748 → 379,748） |
| 保护词逐项不变 | 通过（`穿界門` 602→602，`妖怪閒者` 4→4） |
| 输出可重新读取、无替换字符、无截断 | 通过（`detect` 正常解码） |
| 既有输出无 `--force` 时拒绝覆盖 | 通过（预检拦截，见 IO-004） |
| 性能可记录 | 普通 `t2s` 18.6–21 s；带保护词 20.05 s；峰值内存 436 MiB（约 15 倍） |

转换后残留繁体证据字 8 个，全部是「吒」（哪吒用字，OpenCC 保留正确），不属于漏转。

### 5.4 字节往返

对样本直接调用 `encoding.read_text()` / `write_text()`，按相同编码/BOM/EOL 写回：

- 源文件与写回文件字节完全相同，SHA-256 一致。
- 读 0.08 s、写 0.09 s（本机实测，仅作环境记录）。

该结果只证明读写路径字节保真，不代表转换语义正确；语义验收见 5.3 的保护词与残留字检查。

### 5.5 语义抽检（发布前）

按章节位置均匀抽 25 段、每段 500 字，逐段执行 `t2s` 并检查：

- 25 段转换前后长度一致（500 → 500），无「该转未转」的繁体专属字；全局唯一例外是「吒」（哪吒用字，保留正确，全书 8 处）。
- 一对多词抽查：`頭髮→头发`（730）、`麵條→面条`（47）、`乾燥→干燥`（10）、`一隻→一只`（1172）、`之後→之后`（4823）、`裏面→里面`（427）、`著急→着急`（39）；`乾坤` 保留为「乾坤」（9 处，符合词典）。
- 「妳」全书 2 处未改写：该字不是繁体专属字，属称呼用字，保留不影响语义。

### 5.6 大文件内存评估（100 MB 级）

把原书复制 4 份拼成 121,152,964 B（115.5 MiB）的样本，走同一条 `read_text → convert_text → write_text` 管线，用系统峰值工作集与 `tracemalloc` 双口径测量。

| 指标 | 30 MB 样本 | 116 MB 样本 |
|---|---:|---:|
| 文件大小 | 28.9 MiB | 115.5 MiB |
| 字符数 | 10,446,182 | 41,784,728 |
| 读 / 转换 / 写 | 0.06 / 21.0 / 0.08 s | 0.24 / 77.6 / 0.32 s |
| 峰值工作集 | 436 MiB（15.1 倍） | 1,689 MiB（14.6 倍） |
| `tracemalloc` 峰值 | 399 MiB | 1,602 MiB |

结论：内存随文件线性增长，倍数稳定在 14.5–15 倍；30 MB 与 116 MB 的耗时也基本线性（约 0.65 s/MB）。≤120 MB 在 8 GB 机器上可接受；200 MB 以上需要 3 GB 以上空闲内存，当前不推荐直接转换，也不做按字节分块（会切断短语），要支持只能后续做段落级流式。

## 6 执行结果

### 6.1 本地

| 检查项 | 结果 |
|---|---|
| `python -m pytest -q` | **194 passed / 2 skipped**（Windows 跳过 POSIX 权限与 umask 用例，约 8 s） |
| 多版本回归 | Python 3.9 / 3.11 / 3.14 / 3.15 各跑一遍全量：均 194 passed / 2 skipped，721 语句 100% |
| 覆盖率 | **721 条语句，0 miss，100%**（门槛 95%） |
| `python -m pyflakes src tests scripts` | 通过（0 告警） |
| `python scripts/check_docs.py` | 通过（符号、模块、CLI 参数、子命令、链接、版本号） |
| `python -m compileall -q src tests scripts` | 通过 |
| `--version` / `convert --help` / `configs` | 通过 |

### 6.2 CI

已推送提交 [`656e4ea`](https://github.com/libai4hao/novel-tools/actions/runs/45541509032)：10 组全部 success。随后测试计划 CI 记录提交 `60e11e2` 的运行 [`45541829089`](https://github.com/libai4hao/novel-tools/actions/runs/45541829089) 也为 10 组 success。

> 1.5 轮的 Shift-JIS / UTF-32 BOM / CR-only / OSError 续跑 / 候选去重、编码打分 / 同向跳过 / UTF-16 BOM / rank 复杂度修复均已推送，对应 CI 结论为 10 组 success。

1.6 轮把矩阵从「3.10–3.13 全双平台 + 3.9」改为「Linux 3.9–3.15 跑满 + Windows 3.9 / 3.13 / 3.15 三档」，并新增 `quality` 作业（lint、字节码编译、弃用告警当错误、文档与版本号一致性、wheel 安装后 CLI 冒烟）。运行 [`50503020153`](https://github.com/libai4hao/novel-tools/actions/runs/50503020153) 覆盖提交 `7ce80c5`：**11 个作业全部 success**，作业墙钟 95 s（上一轮 10 个作业为 112 s）。

| 作业 | 覆盖 | 结论 |
|---|---|---|
| 矩阵（10） | py3.9 / 3.10 / 3.11 / 3.12 / 3.13 / 3.14 / 3.15 × Linux，py3.9 / 3.13 / 3.15 × Windows | 全部 success |
| quality | lint + compileall + `-W error::DeprecationWarning` + docs + wheel 冒烟 | success |

日志实测：每个矩阵作业均 `721 语句 0 miss 100%`；3.14 / 3.15 的 Linux 作业与 3.15 的 Windows 作业首次在 CI 通过；`quality` 作业 27 s 内跑完 lint（<1 s）、bytecode（1 s）、告警即错误的全量测试（8 s）、文档检查（<1 s）与 wheel 安装冒烟（4 s），其中 Install 7 s。

`dependabot.yml` 生效后，同日已触发 actions 与 pip 两个生态的更新作业（当前无开放 PR，说明动作与依赖都在最新范围内）；此后再有版本落后会按月开 PR，不必靠人工发现。

随后记录本轮结论的文档提交 `dc9fde0` 的运行 [`50503466547`](https://github.com/libai4hao/novel-tools/actions/runs/50503466547) 同样 11 个作业全部 success。

> **2026-12-19 15:15Z–16:15Z 的计费阻塞（已恢复）**：提交 `7595e0e` 的运行 [`50503638015`](https://github.com/libai4hao/novel-tools/actions/runs/50503638015) 与手动触发的 [`50504488985`](https://github.com/libai4hao/novel-tools/actions/runs/50504488985) 未真正执行，Annotations 统一为 `The job was not started because recent account payments have failed or your spending limit needs to be increased`。这是账号计费/额度问题，不是代码或工作流缺陷——同一份工作流此前两次运行全绿；恢复额度后，推送 `5d3ef34` 的运行 [`50510262852`](https://github.com/libai4hao/novel-tools/actions/runs/50510262852) 又是 **11 个作业全部 success**（墙钟 63 s，10 个矩阵作业日志均为 `721 语句 0 miss 100%`）。这两次未启动的运行不记为测试失败。

## 7 与 1.0 记录的差异

| 项 | 1.0 | 1.4（本次） |
|---|---|---|
| 全量测试 | 50 passed / 52 failed（缺 OpenCC） | 194 passed / 2 skipped（POSIX 权限 / umask 用例） |
| 覆盖率 | 未验证 | 721 语句 100%，门槛 95% |
| 大文件转换 | 未执行 | 已执行：普通 18.6–19.2 s，带保护词 20.05 s |
| CI | 8 组，无 3.12 | 10 组，含 3.12 |
| 编码读取 | UTF-16 仅覆盖输出 | 增加 LE/BE 读回（ENC-011） |
| 并发写 | 建议补充 | 已有并发覆盖、抢占、替换重试测试（IO-008/009/010） |
| 同名批量 | 待检查 | 预检报错并列出冲突（CLI-007） |
| 编码与行数边界 | 未覆盖 | 增加 Shift-JIS 全角假名、UTF-32 BOM、CR-only（ENC-014/015、IO-015） |
| 批处理 I/O 异常 | 未覆盖 | convert / detect / suggest 的读写 OSError 均续跑（CLI-009） |
| 候选计数 | 未覆盖 | 同一窗口按出现位置去重（SUG-005） |
| 结论 | 部分通过 | 本地通过；本轮改动已提交，CI 结论待补（剩余风险见第 9 节） |

## 8 建议落地情况

| 优先级 | 1.0 建议 | 状态 |
|---|---|---|
| P1 | 写临时文件时注入异常 | 已落地：`test_failure_keeps_target_and_cleans_temp` |
| P1 | 两进程同时写同一目标 | 已落地：唯一临时名 + 原子替换，`test_concurrent_overwrite_ends_with_complete_file` |
| P1 | `overwrite=False` 并发竞争 | 已落地：`os.link` 原子抢占，`test_no_overwrite_is_atomic_under_race` |
| P2 | UTF-16 LE/BE 读回 | 已落地：`test_utf16_le_roundtrip` |
| P2 | 同名输入批量输出 | 已落地：写盘前预检，`test_duplicate_output_names_rejected` |
| P2 | `--in-place` 与其他参数组合 | 已落地：与 `-o` 互斥，`test_out_and_in_place_are_mutually_exclusive` |
| P2 | 大文件转换后抽样与专名清单 | 已落地：`test_large_sample_with_protect` + 第 5 节实测 |
| P3 | Python 3.12 CI | 已落地：矩阵 10 组全绿 |
| P1（1.4） | 编码与行数边界 | 已修复：UTF-32 BOM 提前拒绝、Shift-JIS 全角假名强特征、CR-only 统一行数统计 |
| P1（1.4） | 批处理 I/O 异常 | 已修复：convert / detect / suggest 逐文件捕获 OSError 并续跑 |
| P2（1.4） | 候选重复计数 | 已修复：候选窗口按 `(start, size)` 去重 |
| P0（1.5） | Big5 被静默识别成 GB18030 | 已修复：打分改为 CJK 占比为主、假名按占比加减分；8 句真实 Big5 全部识别正确（ENC-016/017） |
| P0（1.5） | 同向文件击穿整批 | 已修复：`resolve_config` 同向返回 `None`，逐文件跳过并计数；批次继续（CLI-016） |
| P1（1.5） | UTF-16 输出无 BOM 读不回来 | 已修复：UTF-16 输出强制 BOM，`--bom no` 明确报错（CLI-017、ENC-019） |
| P1（1.5） | `rank_candidates` 二次复杂度 | 已修复：按次数分组 + 子串集合查表，3.6 万候选 60 s → 0.15 s（SUG-007） |
| P2（1.5） | 采样前缀被剥空、短样本误判 UTF-8 | 已修复：回退不越过样本开头（ENC-018） |
| P2（1.5） | `--dry-run` 把 5 条上限当总数 | 已修复：`changed_lines` 返回真实总数（CLI-018） |
| P2（1.5） | 样例繁体字无上限、每千字命中率可超 1000 | 已修复：样例上限 40 且去重；汉字分母纳入扩展区（DET-009/010） |
| P2（1.5） | 新产出文件仅属主可读（0600） | 已修复：新建文件按 `0o666 & ~umask` 落权限（IO-016） |
| P2（1.5） | `detect` / `suggest` 无大文件预检 | 已修复：两处都先提示预计内存（DET-011、CLI-021） |
| P2（1.5） | 同目录重跑整批失败；无用代码 | 已修复：目录扫描跳过生成产物；删除未使用的导入与常量（CLI-019） |

实现要点：`write_text` 使用 `tempfile.mkstemp` 生成唯一临时文件，`os.link` 做不覆盖抢占，`os.replace` 冲突重试，覆盖时保留原文件模式，`finally` 清理；CLI 在批量开始前统一预检重名、覆盖其他输入与已存在目标，`--eol keep` 直接保持原文，stdio 使用 `backslashreplace` 避免 locale 编码中断。

## 9 剩余风险与未覆盖项

- 语义质量只做了保护词与残留字抽样，没有逐章人工校对；OpenCC 词典本身的误转无法由测试发现。
- 编码嗅探是启发式：CJK 占比 + 假名占比能分开常见 Big5 / GB18030 / Shift-JIS，但几个字的超短样本（如 4 字 Big5）仍可能判成 GB18030；这类输入需要 `--encoding` 显式指定，已写入 README 的已知限制。
- 覆盖率的盲区风险：Big5 误判与「默认命令对简体书报错」都曾在 100% 行覆盖下存在，说明行覆盖不能代替行为断言。新增回归用例已覆盖这两条，但同类风险仍需靠审查与真实样本验收发现。
- 并发测试已覆盖同进程线程级与独立进程（`subprocess` + 同步起跑）；非 NTFS/网络盘上硬链接语义仍未验证。
- 内存已量化：约为文件的 15 倍；>120 MB 文件未做产品级支持，200 MB 以上需要 3 GB 以上空闲内存，建议先拆书或用段落级流式（未实现）。
- macOS / Linux 桌面未手工验证，仅由 CI 覆盖命令行路径。

## 10 结论

**本地通过，CI 待本次提交运行。** 本次提交纳入 196 个自动化用例（Windows 为 194 passed / 2 skipped，跳过 POSIX 权限与 umask 用例）、721 条语句行覆盖率 100%，文档与代码一致；既有 30 MB 真实样本验收记录保留。已推送的 `656e4ea`、`60e11e2`、`c38529d` 对应 CI 均为 10 组 success；本轮修复（编码打分、同向跳过、UTF-16 BOM、rank 复杂度等）的 CI 结论待运行后补充，在此之前不把旧 CI 结论套用到新改动。1.0 的“部分通过”系环境缺 OpenCC 所致，已由本轮本地结果取代。
