# novel-tools

[![tests](https://github.com/libai4hao/novel-tools/actions/workflows/tests.yml/badge.svg)](https://github.com/libai4hao/novel-tools/actions/workflows/tests.yml)
[![coverage](https://img.shields.io/badge/coverage-100%25-brightgreen)](docs/TEST-PLAN.md)
[![python](https://img.shields.io/badge/python-3.9%20%7C%203.10%20%7C%203.11%20%7C%203.12%20%7C%203.13%20%7C%203.14%20%7C%203.15-blue)](pyproject.toml)

中文小说文本工具集，目前包含：

- **繁简转换**：基于 OpenCC，词级转换（不是逐字替换），可保护专有名词
- **文本体检**：识别编码 / BOM / 换行、判断繁简倾向、统计章节数与段落缩进
- **保护词候选**：扫描转换后残留的繁体字，给出高频上下文，供人工挑选进保护词表
- **工程细节**：输出默认统一为 UTF-8（`--output-encoding keep` 可保持源编码），BOM 与换行符默认跟随源文件，原子写入不留下半截文件

30 MB / 千万字级别的整本小说转换实测约 19–21 秒；峰值内存约为文件大小的 15 倍（30 MB 样本 436 MB），可用内存建议不低于文件大小的 15 倍。

## 文档

- [项目架构](docs/ARCHITECTURE.md)：分层、数据流、关键决策与扩展点
- [技术选型](docs/TECH-STACK.md)：转换引擎、CLI、打包等取舍与实测数据
- [代码地图](docs/CODE-MAP.md)：符号级索引、调用链、测试地图
- [测试计划与执行记录](docs/TEST-PLAN.md)：用例清单、覆盖范围、大文件验收与 CI 结果
- [路线图](docs/ROADMAP.md)：下一阶段事项、验收标准与节奏

## 安装

```powershell
pip install -e .
```

要求 Python 3.9+，依赖 `opencc-python-reimplemented`（纯 Python，无需编译）。

## 用法

最短三步，前两条就够日常使用：

```powershell
novel detect 书.txt          # 1. 体检：编码、换行、繁简倾向
novel convert 书.txt         # 2. 繁转简，写出 书.simp.txt（UTF-8）
novel suggest 书.simp.txt    # 3. 查残留专名，确认后加入保护词表
```

`convert` 的 `--to` 默认就是 `s`；不写 `-o` 时输出放在原文件同目录、加 `.simp` / `.trad` / `.tw` 后缀，原文件不动。已经是目标语的文件会打印「已是简体中文，跳过」并继续处理其余文件，不报错。

### 按场景查命令

| 我要 | 命令 |
| --- | --- |
| 繁转简（默认） | `novel convert 书.txt` |
| 转繁体 / 台湾正体 / 香港繁体 | `novel convert 书.txt --to t`（或 `--to tw` / `--to hk`） |
| 换输出目录 | `novel convert 书.txt -o out\` |
| 整个目录（含子目录） | `novel convert 小说 -r -o out\` |
| 保留源编码（如 GB18030） | `novel convert 书.txt --output-encoding keep` |
| 保护专名 | `novel convert 书.txt --protect protect.txt` |
| 只看改哪些行 | `novel convert 书.txt --dry-run` |
| 原地覆盖 | `novel convert 书.txt --in-place` |
| 机器可读体检 | `novel detect 书.txt --json` |

### 体检输出

样本 `我有一扇穿界门.txt` 的实际结果：

```
  编码 utf-8 / 换行 lf / 体积 28.89 MiB
  行数 394,933 / 字符 10,446,182 / 汉字 7,382,644 / 全角缩进段 379,745
  章节标记 2,910
  繁体证据字 2,023,280（274.1/千字）/ 简体证据字 3（0.0/千字）
  结论: 繁体为主
  样例繁体字: 門閒簡殺樓後帶顛風則遠繪聽繆會邊營懷裏毆總說戰錘…
```

样例最多列 40 个不同证据字，超出部分以 `…` 结尾。

繁简判断用 OpenCC 的两张字形表取「只此一家」的证据字算命中率，不靠关键词猜。

### 几条默认规则

- 源语 `--from` 默认 `auto`，只在简体 / 繁体之间判方向；已知是台湾正体时写 `--from tw`。`sp`（简体含大陆词汇）必须配合 `--from tw`。
- 保护词表一行一词，`#` 开头为注释。转换按保护词切片，只转普通片段，不干扰 OpenCC 的上下文判断。
- 默认拒绝覆盖已有输出，`--force` 才覆盖；`--in-place` 时自动允许。
- 输入超过 120 MiB 会提示预计内存（约 15 倍）与耗时，`--strict-memory` 改为直接中止；`detect` / `suggest` 同样提示（不中止）。
- 输出默认 UTF-8；要原样保留编码用 `--output-encoding keep`。换编码时默认不沿用源 BOM，同编码时 `--bom keep` 才生效；UTF-16 输出一律带 BOM。
- 源语与目标语相同（如已简体的书跑 `--to s`）只跳过并提示，不报错，也不写输出文件。
- 目录扫描会跳过本工具上次生成的 `原名.simp/trad/tw/hk.txt`，所以对同一目录重跑 `convert -r --force` 不会因“输出覆盖输入”整批失败；显式点名的文件仍照常处理。

### 全部参数

| 参数 | 作用 |
| --- | --- |
| `--encoding auto` | 输入编码，默认自动识别 UTF-8 / GB18030 / Big5 |
| `--output-encoding utf-8` | 输出编码，默认 UTF-8；`keep` 跟随源文件，也可指定 gb18030 / big5 / utf-16-le 等 |
| `--eol keep\|lf\|crlf` | 换行符，默认跟随原文件 |
| `--bom keep\|yes\|no` | BOM 处理，默认跟随原文件；UTF-16 输出强制带 BOM（否则无法读回） |
| `-r` | 目录递归处理 `.txt` / `.md` |
| `--force` | 覆盖已存在的输出文件；默认拒绝覆盖，`--in-place` 时自动允许 |
| `--strict-memory` | 输入超过 120 MiB 直接报错；默认只提示预计内存（约 15 倍）与耗时 |
| `suggest --top N` | 候选最多输出 N 个（默认 20）；`--min-count` 控制最少次数，`--plain` 只输出词 |
| `novel configs` | 列出 OpenCC 支持的配置与方向组合 |

## 开发

```powershell
pip install -e .[dev]
python -m pytest -q                    # 或 python -m unittest discover -s tests
python -m coverage run -m pytest -q; python -m coverage report   # 当前 100% 行覆盖
python -m pyflakes src tests scripts   # 静态检查（未用导入 / 未定义名）
python scripts/check_docs.py           # 文档与代码一致性（符号 / 参数 / 链接 / 版本号）
```

测试分层：

- **单元**：编码嗅探（含 Big5 / Shift-JIS 回归）/ BOM / 换行往返、词级转换与保护词边界、体检判定分支
- **端到端**：CLI 四个子命令，覆盖目录批处理、默认命名、覆盖策略、混合方向批次跳过、目录重跑、UTF-16 输出回读、GB18030 转 UTF-8、混合换行、JSON 输出、失败退出码
- **负例**：非法编码、BOM 与 GB18030 冲突、不支持的方向组合、文档里的假符号/假参数
- **一致性**：`check_docs.py` 校验符号索引、模块覆盖率、CLI 参数、文档链接与版本号

CI 在 GitHub Actions 上跑两段：

- **矩阵**：十组，Linux 跑满 3.9–3.15，Windows 取 3.9 / 3.13 / 3.15 三档（平台差异与版本差异基本正交）；每组执行测试与覆盖率门禁（≥95%）。
- **quality**：单一作业跑 `pyflakes`、`compileall`、以弃用告警为错误的 pytest、`check_docs.py`（含版本号一致性），再打 wheel 装进干净 venv，用安装出来的 `novel` 做一次真实繁体转简体冒烟——覆盖测试碰不到的打包与 entry point 路径。

同一分支的旧运行会被 `concurrency` 取消，作业带 `timeout-minutes` 与 `permissions: contents: read`，pip 依赖按 `pyproject.toml` 缓存。

目录结构：

```
src/novel_tools/
  cli.py        # 命令行解析与批处理
  convert.py    # 转换、保护词、方向推断
  detect.py     # 文本体检
  memory.py     # 大文件内存预检
  suggest.py    # 保护词候选
  encoding.py   # 编码 / BOM / 换行读写
tests/          # unittest 用例 + 繁体样例
docs/           # 架构、技术选型、代码地图、测试计划、路线图
scripts/        # check_docs.py 一致性检查
.github/        # CI：矩阵测试 + 覆盖率门禁 + lint/文档/打包冒烟；Dependabot 月度升级
```

## 实测

用一本 28.89 MiB 的繁体网文（394,933 行 / 10,446,182 字符 / 2,910 个章节标记）做端到端验证：

| 指标 | 结果 |
| --- | --- |
| 体检判定 | 繁体为主（274.1 个繁体证据字/千字，简体证据字 3 个） |
| 繁转简耗时 | 18.6–21 s，输出 `t2s` |
| 转换后残留 | 8 个繁体证据字，全部是「吒」（哪吒），保留是对的 |
| 编码 / 换行 / BOM | 默认 UTF-8 输出（样本源也是 UTF-8），LF，与原文换行一致 |
| 全角缩进 | 379,745 段「　　」缩进零改动 |
| 行数 | 394,933 → 394,933，无增删行 |

## 已知限制

- 转换质量取决于 OpenCC 词典；人名、生造词（如「穿界門」）建议进保护词表而不是改词典
- 简→繁存在一对多（干→乾/幹），OpenCC 已有短语表覆盖常见搭配，生僻组合仍可能选错
- 个别专名用字会被误转（如「哪吒」的「吒」已在词典里判为简体，实际不需要转，可用 `--protect` 兜底）
- 混合换行（CRLF 与 LF 混用）会按原字节保留，不做统一；要统一请显式传 `--eol lf` 或 `--eol crlf`
- 非 UTF-8 / UTF-16 编码不支持写 BOM，`--bom yes` 会直接报错而不是静默丢弃
- 输出默认是 UTF-8，源文件编码会被改变；需要原样保留编码用 `--output-encoding keep`；换编码时源文件的 BOM 默认不沿用
- 编码自动识别按「CJK 占比为主、假名按占比微调」打分，短到几个字的 Big5 样本仍可能判成 GB18030，可用 `--encoding big5` 指定
- `suggest` 只能发现转换后仍残留的繁体字；已被 OpenCC 正确转换的专名不会出现，候选也可能带上下文，需要人工裁剪
- `suggest` 直接扫整本未转换的繁体书时会生成大量候选（实测 200 万字约 6 秒、60 万个窗口），建议对转换后的文件使用
- 不做版面重排，只处理字符与编码；乱码修复（非编码问题）不在范围内
- 版权内容请勿随仓库分发，`out/` 已在 `.gitignore` 中排除

## License

MIT


