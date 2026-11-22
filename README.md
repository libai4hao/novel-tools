# novel-tools

[![tests](https://github.com/libai4hao/novel-tools/actions/workflows/tests.yml/badge.svg)](https://github.com/libai4hao/novel-tools/actions/workflows/tests.yml)
[![coverage](https://img.shields.io/badge/coverage-100%25-brightgreen)](docs/TEST-PLAN.md)
[![python](https://img.shields.io/badge/python-3.9%20%7C%203.10%20%7C%203.11%20%7C%203.12%20%7C%203.13-blue)](pyproject.toml)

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

### 1. 先体检，再转换

```powershell
novel detect 我有一扇穿界门.txt
```

```
  编码 utf-8 / 换行 lf / 体积 28.89 MiB
  行数 394,933 / 字符 10,446,182 / 汉字 7,382,644 / 全角缩进段 379,745
  章节标记 2,910
  繁体证据字 2,023,280（274.1/千字）/ 简体证据字 3（0.0/千字）
  结论: 繁体为主
  样例繁体字: 門閒簡殺樓後帶顛風則遠繪聽繆會邊營懷裏毆總說戰錘...
```

繁简判断用 OpenCC 的两张字形表取「只此一家」的证据字算命中率，不靠关键词猜。
`--json` 输出机器可读结果，方便批量脚本。

### 2. 繁转简

```powershell
novel convert 我有一扇穿界门.txt --to s -o out\
```

规则：

- 目标语 `--to`：`s` 简体、`t` 通用繁体、`tw` 台湾正体、`hk` 香港繁体；`sp`（简体含大陆词汇）需配合 `--from tw`
- 源语 `--from` 默认 `auto`，只在简体 / 繁体之间判方向；已知源文本是台湾正体时显式写 `--from tw`
- 不给 `-o` 时，输出为同目录下的 `原名.simp.txt`（标签随 `--to` 变化，如 `.simp` / `.trad` / `.tw`），不会覆盖原文件
- 输出默认转成 **UTF-8**；要保留源文件编码（如 GB18030）用 `--output-encoding keep`
- `--in-place` 原地覆盖；`--dry-run` 只打印前几行变化对照

### 3. 保护专有名词

小说里的人名、地名、功法名容易被误转（比如「乾」被转成「干」）。写一个词表：

```text
# 一行一词，# 为注释
穿界門
妖怪閒者
```

```powershell
novel convert 我有一扇穿界门.txt --to s --protect protect.txt -o out\
```

实现方式是「按保护词切片，只转换普通片段」，不是占位符替换，因此不会干扰 OpenCC 的上下文判断。

### 4. 找保护词候选

转换后仍残留的繁体字通常是 OpenCC 不认识的专名。`suggest` 会扫描这些证据字，统计周围的 2–4 字片段并按频率排序：

```powershell
novel suggest out\我有一扇穿界门.simp.txt --top 20
novel suggest out\我有一扇穿界门.simp.txt --plain > protect-suggest.txt
```

输出形如 `602	穿界門`。候选可能带上下文，需要人工裁掉多余字符后再放进保护词表；已被 OpenCC 正确转换的专名不会出现在候选里。

### 5. 其它常用参数

| 参数 | 作用 |
| --- | --- |
| `--encoding auto` | 输入编码，默认自动识别 UTF-8 / GB18030 / Big5 |
| `--output-encoding utf-8` | 输出编码，默认 UTF-8；`keep` 跟随源文件，也可指定 gb18030 / big5 / utf-16-le 等 |
| `--eol keep\|lf\|crlf` | 换行符，默认跟随原文件 |
| `--bom keep\|yes\|no` | BOM 处理，默认跟随原文件 |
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
python scripts/check_docs.py           # 文档与代码一致性（符号 / 参数 / 链接）
```

测试分层：

- **单元**：编码嗅探 / BOM / 换行往返、词级转换与保护词边界、体检判定分支
- **端到端**：CLI 四个子命令，覆盖目录批处理、默认命名、覆盖策略、GB18030 转 UTF-8、混合换行、JSON 输出、失败退出码
- **负例**：非法编码、BOM 与 GB18030 冲突、不支持的方向组合、文档里的假符号/假参数
- **一致性**：`check_docs.py` 校验符号索引、模块覆盖率、CLI 参数和文档链接

CI 在 GitHub Actions 上跑 Python 3.9 / 3.10 / 3.11 / 3.12 / 3.13 × Ubuntu / Windows 十组组合，每组都执行测试、覆盖率门禁（≥95%）与文档检查。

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
.github/        # CI：测试 + 覆盖率 + 文档检查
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
- `suggest` 只能发现转换后仍残留的繁体字；已被 OpenCC 正确转换的专名不会出现，候选也可能带上下文，需要人工裁剪
- 不做版面重排，只处理字符与编码；乱码修复（非编码问题）不在范围内
- 版权内容请勿随仓库分发，`out/` 已在 `.gitignore` 中排除

## License

MIT


