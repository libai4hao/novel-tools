# 项目架构

## 定位

`novel-tools` 只解决一件事：把一本中文小说文本安全地换个字形体系（繁 ↔ 简 / 地区变体），并且不破坏原文件的换行和排版。输出默认统一为 UTF-8，需要原样保留源编码时用 `--output-encoding keep`。所有设计都围绕「输入是一本几十 MB 的 txt、除编码外输出要和原文件长得一样」这个前提。

明确不做的事：版面重排、乱码修复、分章切书、格式转换（EPUB/PDF）。这些可以作为后续子命令接入，但不属于第一版。

## 分层

```
                ┌─────────────────────────────┐
                │  cli.py  命令行编排与批处理   │  argparse / 文件展开 / 输出命名 / 退出码
                └───────┬─────────────┬───────┘
                        │             │
          ┌─────────────▼───┐   ┌─────▼──────────────┐
          │ convert.py      │   │ detect.py          │
          │ 方向选择 / 转换 │   │ 证据字统计 / 体检  │
          │ 保护词切片      │   │ 章节数 / 缩进      │
          └───────┬─────────┘   └─────┬──────────────┘
                  │ 调用              │ 依赖
        ┌─────────▼───────┐   ┌───────▼────────────┐
        │ OpenCC 引擎     │   │ encoding.py        │
        │ 词典 + 短语表   │   │ 编码/BOM/EOL 读写  │
        └─────────────────┘   └────────────────────┘
```

cli 还会调用 `memory.py`（体积预检）与 `suggest.py`（候选提取）；两者不参与转换链路，保持独立便于单测。

三条边界：

- **cli 不碰字符**：只做参数解析、文件展开、输出路径决策、结果汇总。
- **convert / detect / suggest 不碰 IO**：接收 `text`，返回 `str`、`Report` 或候选列表，便于单测和复用。
- **encoding 是唯一的 IO 层**：所有字节读写、编码嗅探集中在这里，保证「一次只在一个地方处理 BOM 和换行」。

## 数据流

### 体检 `novel detect`

```
路径 → encoding.read_text
        ├─ sniff_encoding：拒绝 UTF-32 BOM → 支持 BOM → UTF-8 → 候选 gb18030/big5/shift_jis 打分（全角假名优先，再按 CJK 占比）
        ├─ BOM 剥离
        └─ sniff_eol_text：CRLF / LF / CR / mixed；行数统一统计 CRLF/CR/LF
     → detect.analyze(text, meta)
        ├─ 逐字扫描：CJK 计数、繁体证据字、简体证据字
        ├─ 正则统计：全角缩进段（^\u3000\u3000）、章节标记（^第…章/回/话/卷）
        └─ _verdict：按每千字命中率给出结论
     → Report（可 --json 序列化）
```

### 转换 `novel convert`

```
路径 → read_text（同上报码/EOL/BOM）
     → 方向：--from auto 时 detect_script(text[:200k]) 取 t / s；否则用显式值
     → resolve_config(from, to) 查 CONFIG_MATRIX 得到 OpenCC 配置
     → convert_text
        ├─ 无保护词：整段交给 OpenCC（短语表优先，再查字表）
        └─ 有保护词：正则按词切片，只转换普通片段，保护词原样拼回
     → 目标编码：--output-encoding 默认 utf-8，keep 则沿用源编码
     → 目标 EOL / BOM：keep 则沿用源文件，否则按参数改写；换编码时 BOM 默认不沿用
     → write_text：写 .tmp 再 os.replace，中途失败不留半截文件
```

## 关键决策

| 决策 | 做法 | 备选 | 理由与代价 |
| --- | --- | --- | --- |
| 转换引擎 | 复用 OpenCC 词典与短语表 | 自建字表 | 词级转换能处理「頭髮/干活/麪條」这类一对多；代价是多一个纯 Python 依赖，速度受其实现限制 |
| 保护专有名词 | 按词切片，只转换普通片段 | PUA 占位符 / 转后替换 | 不引入占位符，不会打断 OpenCC 的上下文判断，也不会因文本自带 PUA 字符而冲突 |
| 编码处理 | 输入自己嗅探 + 显式回退；拒绝 UTF-32 BOM，Shift-JIS 用全角假名辅助评分；输出默认 UTF-8，`--output-encoding keep` 保留源编码 | chardet / 固定 UTF-8 | 阅读器与后续工具普遍吃 UTF-8，统一输出省去二次转码；代价是默认会改变源编码，需要原样保留时必须显式 `keep` |
| 大文件 | 全量读入内存 | 流式分块 | OpenCC 的上下文判断跨行，分块会切断短语；30 MB 样本峰值 436 MB，≤120 MB 在 8 GB 机器可接受 |
| 写盘 | 唯一随机临时文件 + 原子替换（不覆盖时硬链接抢占，不支持则 `O_EXCL` 占位）；覆盖时保留原文件模式 | 固定 `.tmp` + 直接覆盖 | 避免多进程写同一目标时串写；Windows 下替换冲突重试；失败清理临时文件，不意外收紧 POSIX 权限 |
| 混合换行 | `--eol keep` 直接保持原文；检测风格只用于展示 | 统一成 LF 或 CRLF | 避免采样区外或少量混合换行被误规范化；要统一由 `--eol` 显式指定 |
| BOM | 仅 UTF-8 / UTF-16 允许，其它编码请求 BOM 直接报错 | 静默丢弃 | 静默丢弃会让 CLI 显示「/ BOM」而实际没有，属于谎报 |
| 命令行 | 标准库 argparse | click / typer | 零依赖、行为稳定，子命令与参数足够简单；代价是帮助信息排版一般 |
| 测试 | unittest | pytest | 不装额外包也能跑；`pyproject` 里保留 pytest 配置，装了也能直接用 |

## 错误处理与退出码

| 场景 | 行为 | 退出码 |
| --- | --- | --- |
| 正常完成 | 打印逐文件摘要 | 0 |
| 输入不存在 / 目录无匹配文件 | `错误: ...` 到 stderr | 2 |
| 未知编码 / 解码失败 | 提示用 `--encoding` 指定，跳过该文件 | 2（有失败即整体失败） |
| UTF-32 BOM | 明确拒绝，避免误当 UTF-16 后写出 NUL | 2 |
| 单文件读写 `OSError` | 打印错误并继续后续文件，最后汇总失败数 | 2（有失败即整体失败） |
| 输出文件已存在且无 `--force` | 写盘前预检，整批拒绝 | 2 |
| 输出会覆盖另一份输入 | 写盘前整批拒绝，即使指定 `--force` | 2 |
| 输入超过 120 MiB 且指定 `--strict-memory` | 读盘前提示并整批中止 | 2 |
| 多个输入会写到同一输出名 | 报重名并列出冲突来源 | 2 |
| 不支持的 `--from/--to` 组合 | 列出支持组合 | 2 |
| 目标编码不支持 BOM（如 gb18030 + `--bom yes`） | 报错并跳过该文件 | 2 |
| 参数非法（如 `--eol cr`） | 由 argparse 拦截 | 2 |

## 测试策略

| 层级 | 范围 | 位置 |
| --- | --- | --- |
| 单元 | 编码嗅探（含 Shift-JIS / UTF-32 BOM）、BOM/EOL 往返、CR-only 行数、转换与保护词边界、体检判定分支 | `tests/test_encoding.py`、`tests/test_convert.py`、`tests/test_detect.py` |
| 端到端 | CLI 四个子命令：批处理、命名、覆盖策略、GB18030、混合换行、JSON、大文件预检、候选、逐文件 OSError 续跑、退出码 | `tests/test_cli.py` |
| 并发与故障 | 唯一临时文件、替换失败回滚、并发覆盖、`overwrite=False` 抢占 | `tests/test_encoding.py` |
| 负例 | 非法字节、BOM 冲突、不支持方向、伪造符号/参数 | 同上 + `tests/test_docs_consistency.py` |
| 文档一致性 | 符号索引、模块覆盖、CLI 参数、文档链接 | `scripts/check_docs.py` |

- 行覆盖率 100%（657 条语句），CI 门禁 95%，矩阵为 Python 3.9–3.13 × Ubuntu / Windows（3.9 固定 ubuntu-22.04）。
- `unittest` 与 `pytest` 两种入口都能跑；CI 用 pytest，本地可用 unittest，不锁定工具。
- 大文件不在单测里造 30 MB 数据，避免测试时长膨胀；真实小说作为手动验收样本。

## 性能特征

- 转换是单线程字符扫描，实测 10,446,182 字符 / 28.89 MiB 耗时 18.6–21 秒（含读盘与写盘），约 1.8–2 μs/字。
- 内存峰值实测为文件大小的约 15 倍（30 MB → 436 MiB，116 MB → 1,689 MiB），主要是原文、转换结果与 OpenCC 转换过程的临时对象；不是“几十 MB”。
- 体检与转换都只做一次全文扫描，无重复解码。

## 扩展点

1. **新增子命令**：在 `cli.build_parser()` 注册，新增 `cmd_*`，复用 `_expand` / `read_text` / `write_text`。
2. **新增语言对**：在 `convert.CONFIG_MATRIX` 增加 `(source, target) -> opencc_config`，并在 `TARGET_NAMES` 登记；`novel configs` 会自动反映。
3. **分章导出**：`detect.CHAPTER_RE` 已经能定位章节行，可直接复用生成单章文件。
4. **自定义词典**：目前靠 `--protect` 做词级保护；若要改字形，需要在 OpenCC 词典层做，不在当前架构内。

## 文档与代码的一致性

`docs/CODE-MAP.md` 是符号级索引，`scripts/check_docs.py` 会解析它并与 AST / argparse 对照，`tests/test_docs_consistency.py` 把这项检查纳入测试；`docs/TEST-PLAN.md` 记录用例清单、大文件验收与 CI 结果。文档改动后跑一次测试即可发现失效链接或过时参数。



