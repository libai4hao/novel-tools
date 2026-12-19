# 技术选型

## 运行环境

| 项 | 取值 |
| --- | --- |
| 语言 | Python，`requires-python >= 3.9` |
| 实测环境 | Windows + Python 3.13.18，pwsh 7 |
| 分发形式 | 本地 `pip install -e .`，提供 `novel` 控制台脚本 |
| 运行时依赖 | `opencc-python-reimplemented >= 0.1.7`（唯一一个） |
| 开发依赖 | `pytest >= 7`（可选，unittest 也能跑） |

选择 3.9 作为下限：`from __future__ import annotations` 让 `str | Path` 这类写法在 3.9 也可用，不需要 `typing.Optional`；同时不需要为 3.8 及更早做兼容。

## 选型明细

### 1. 繁简转换引擎：opencc-python-reimplemented

| 方案 | 优点 | 问题 |
| --- | --- | --- |
| **opencc-python-reimplemented（选用）** | 纯 Python 轮子，`pip install` 即用；自带 TSCharacters / TSPhrases / TWVariants 等词典与 10 个现成配置 | 逐字查表，速度约 1.8 μs/字（10M 字 ≈ 19 s） |
| OpenCC 官方 C++ 绑定 | 快一个数量级 | Windows 上要 MSVC 工具链 + 编译；换机器容易装不上 |
| 自建单字映射表 | 零依赖、完全可控 | 一对多（干→乾/幹）和词组（頭髮→头发）处理不了，正文质量不可接受 |
| 在线转换 API | 无需本地算力 | 小说全文上传不可接受，且结果不可复现 |

结论：以「装得上、结果可复现、词级质量」优先，接受纯 Python 的速度代价。速度不够时再考虑可选的本地 C++ 加速，而不是改架构。

### 2. 命令行框架：argparse

- 备选 click / typer：装饰器写法好看，但要多一个依赖，且本项目的命令面很小（3 个子命令、十几个参数）。
- 选择 argparse 的实际收益：帮助信息、参数校验（`choices`）、`--version`、子命令都在标准库内；测试里可以直接 `build_parser().parse_args()` 做断言。
- 代价：帮助排版偏朴素；复杂嵌套子命令时会啰嗦。

### 3. 测试框架：unittest 为主，pytest 为可选

- 用例只用到 `assertEqual` / `assertRaises` / `assertIn`，unittest 足够。
- `pyproject.toml` 写了 `[tool.pytest.ini_options]`，装了 pytest 也能直接 `pytest -q`，不锁定团队工具。
- 需要 fixture / 参数化时再迁 pytest，用例写法不用大改。
- 覆盖率用 `coverage.py`（pytest-cov 的底层），`[tool.coverage.run]` 只统计 `src/novel_tools`，`fail_under = 95`；当前 721 条语句全命中。
- CI 用 GitHub Actions 矩阵跑 `coverage run -m pytest` 与 `coverage report`：Linux 覆盖 Python 3.9–3.15，Windows 取 3.9 / 3.13 / 3.15 三档（3.9 固定 ubuntu-22.04，其余用 ubuntu-latest）；lint、`compileall`、弃用告警当错误、文档检查（含版本号一致性）与打包冒烟集中在单个 `quality` 作业，不需要额外的服务或密钥。开发依赖为 `pytest` / `coverage` / `pyflakes`。
- 静态检查选 `pyflakes`：零配置，只报未定义名与未使用导入这类真问题，不掺格式偏好；备选 `ruff` 规则与速度更好，但要额外配置文件与更多依赖，规模变大再换。

### 4. 打包：setuptools + src 布局

- `src/novel_tools/` 布局避免「仓库根目录同名包」导致的导入歧义，测试必须走安装后的包，能提前暴露打包问题。
- 备选 Poetry / Hatch / uv：功能更全，但会引入新的锁文件与构建后端；本项目只有一个依赖，`pyproject.toml` + setuptools 足够。
- 控制台入口 `novel = novel_tools.cli:main`，`main()` 返回退出码，便于脚本调用。

### 5. 编码识别：自研启发式

- 顺序固定：拒绝 UTF-32 BOM → 支持 BOM → UTF-8 → gb18030 / big5 / shift_jis 采样打分；候选文本含全角假名时优先 Shift-JIS，否则按 CJK 占比择优。
- 输出默认统一写 UTF-8；`--output-encoding keep` 跟随源编码，或显式指定 gb18030 / big5 / utf-16 等。换编码时默认不沿用源 BOM。
- 不使用 chardet / charset-normalizer：少一个依赖；小说文本的候选集很小（UTF-8、GB18030、Big5、Shift-JIS），固定顺序反而更可预测。
- 关键防呆：UTF-16 只在有 BOM 时才认；UTF-32 LE/BE BOM 明确拒绝，避免 `FF FE 00 00` 被误当 UTF-16 LE 后留下 NUL。没有 BOM 的任意字节串都能「成功」解成 UTF-16，误判代价极高。

### 6. 大文件策略：全量读入 + 原子写

- 以 30 MB 量级为目标，`read_bytes()` + 一次 `decode` 足够；不做流式分块，因为 OpenCC 的短语匹配依赖上下文，分块会切断「頭髮」「麪條」这类词。
- 实测峰值内存（Windows 工作集）：30 MB 样本 436 MiB（约 15 倍）、116 MB 样本 1,689 MiB（约 14.6 倍），随文件线性增长；耗时 30 MB 约 19–21 s、116 MB 约 78 s。
- 运行要求：可用内存至少为文件大小的 15 倍。≤120 MB 在 8 GB 机器上可行；更大的文件当前不建议直接转，后续若要支持应做段落级流式处理（保留段落内短语上下文），而不是简单按字节切块。
- CLI 在读写前做一次体积预检：超过 120 MiB 打印预计内存与耗时，`--strict-memory` 时直接报错退出（退出码 2），避免批量任务写到一半 OOM。
- 写盘用 `tempfile.mkstemp` 生成唯一临时名 + `os.replace`，异常清理临时文件；`overwrite=False` 用 `os.link` 原子抢占，遇到 FAT32/SMB 等不支持硬链接的文件系统（EPERM/EACCES/EXDEV/EINVAL/EOPNOTSUPP）时退化为 `O_CREAT|O_EXCL` 占位再替换，语义仍是“只有一个写入者成功”；Windows 替换冲突做短暂重试。

### 7. 文档：Markdown + 脚本校验

- `README.md` 面向使用者，`docs/ARCHITECTURE.md` / `docs/TECH-STACK.md` / `docs/CODE-MAP.md` / `docs/TEST-PLAN.md` 面向维护者。
- `scripts/check_docs.py` 把「文档里写的文件、符号、命令行参数、版本号」与真实代码对照，纳入 `tests/test_docs_consistency.py`。
- 不用文档生成器（Sphinx / mkdocs）：本项目符号量小，手写 Markdown 更直观；一致性靠脚本而不是靠工具链。

### 8. 许可证：MIT

工具型项目，无专利诉求，MIT 最省事；与 OpenCC（Apache-2.0）兼容，仅作为依赖使用。

## 版本与兼容性约束

- `opencc-python-reimplemented` 的可选配置以安装包自带的 `config/*.json` 为准：目前提供 `t2s / s2t / s2tw / s2twp / tw2s / tw2sp / t2tw / t2hk / s2hk / hk2s`。
- 因此 CLI 只开放 `s / t / tw / hk / sp` 五个目标语；`jp`（日本新字体）在该包中没有配置，已从矩阵和帮助信息中移除，避免「参数能传、运行才报错」。
- `sp`（简体含大陆词汇）只对台湾正体源文本有意义，矩阵里只有 `tw -> sp`，其它源语会得到明确的组合错误提示。
- Python 版本下限 3.9；3.9 以下不保证 `dict[...]` 等注解写法。

## 实测数据（本机）

| 指标 | 数值 |
| --- | --- |
| 输入 | 28.89 MiB / 394,933 行 / 10,446,182 字符 |
| 转换 | t2s，18.6–21 s |
| 吞吐 | 约 1.8–2 μs/字符（含读盘、写盘） |
| 内存 | 峰值 436 MiB（约 15 倍）；116 MB 样本 1,689 MiB / 78 s |
| 测试 | 196 个用例（含并发、硬链接降级、内存预检、候选去重、Big5/Shift-JIS/UTF-32 识别、GBK stdout、权限保持），pytest 运行约 8 s，行覆盖率 100% |



