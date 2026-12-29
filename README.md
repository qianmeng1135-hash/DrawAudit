# DrawAudit

**两份预测都留下了记录。结果出来以后，怎样公平比较它们？**

DrawAudit 在本地审计已结束的二元事件，核对记录时间、比较同一事件的两份概率，并生成可离线查看的报告。可用于设备告警、降雨概率、质检风险等历史日志。另有独立的排列三历史表格核验入口。

Python 3.10+ · 零运行时依赖 · MIT · [English quick start](docs/english.md)

![合成设备告警示例。报告显示 400 条记录的 Brier 分数、校准图和配对结果。](docs/report.png)

## 一分钟试用

解压后进入包含 `pyproject.toml` 的目录。无需安装第三方库，也无需注册服务。

**Windows 11** 可以双击 `Start-Windows.cmd`，按回车运行第一个示例。也可以在 PowerShell 中运行以下命令。

```powershell
py -3 -X utf8 -m drawaudit binary examples/events.csv --open
```

**Linux 和 macOS** 可以运行以下命令。

```sh
python3 -m drawaudit binary examples/events.csv --open
```

默认在当前目录的 `reports/` 下创建新目录。省略 `--open` 就只写文件。双击 `index.html`，切换右上角的时间段。`report.json` 包含全部窗口。`SHA256SUMS.txt` 记录这两个文件的摘要。

### 先看一个容易误读的结果

公开示例中的 400 条设备告警事件全部由[固定脚本](scripts/example_events.py)合成。Brier 分数越小，概率的平均平方误差越低。

| 同一批事件 | 模型 Brier | 基线 Brier | 哪一列平均误差更低 |
| --- | ---: | ---: | --- |
| 全部 400 条 | 0.130888 | 0.145540 | 模型 |
| 最近 30 条 | 0.138203 | 0.136250 | 基线 |

短窗口和全样本的排序相反。应该在查看结果前选定主要评价指标与时间段。两行共享样本，不能当成两次独立验证。

## 审计自己的 CSV

一行代表一个已结束事件。`forecast_at` 是两份预测都已固定的时间。每条记录只能使用当时已知的信息。两个时间都必须带明确时区，结果时间须严格晚于记录时间。

```csv
event_id,forecast_at,observed_at,outcome,model_probability,baseline_probability
unit-01,2024-01-01T08:00:00+08:00,2024-01-01T20:00:00+08:00,1,0.8,0.5
unit-02,2024-01-02T08:00:00+08:00,2024-01-02T20:00:00+08:00,0,0.3,0.5
```

```sh
python -m drawaudit binary my-events.csv --out reports/run-01
python -m drawaudit verify reports/run-01
```

`--out` 必须指向尚不存在的目录。工具拒绝重复编号、结果时间倒序、未来结果、空行、越界概率和缺失值。遇到输入错误会报告数据行号并退出，不会静默丢弃记录。

要在自己的程序中读取指标，可以直接导入。

```python
from drawaudit import audit_binary, write_report

report = audit_binary("examples/events.csv")
all_events = report["windows"]["all"]
print(all_events["brier_gain"], all_events["paired"])
print(write_report(report))
```

## 核验历史表格

项目源于一次排列三历史回测复核。`v15` 入口只读取已经给出结果的档案，按期号对齐历史表格、重算命中与模拟账目、比对汇总表。它不会生成新名单、计算下一期、连接销售渠道或给出购买建议。

```sh
python -m drawaudit v15 examples/v15 --warmup 2 --cross-check
```

这个小样本使用虚构的 1950 年日期。另一次本地核验涉及 7,322 期历史记录，新旧档案仅相差 1 期，配对单侧 p 值为 0.50。完整说明见[历史案例与复核边界](docs/history-case.md)。第三方原始记录未随项目发布。

## 仓库指南

| 想完成的工作 | 入口 |
| --- | --- |
| 准备 CSV、解释报错、安装命令行工具 | [输入格式与命令](docs/input.md) |
| 解释 Brier、对数损失、配对检验和不确定性 | [统计方法](docs/methods.md) |
| 读取 JSON、检查摘要、了解分享风险 | [报告字段](docs/output.md) |
| 用合成数据复现、改进和提交测试 | [贡献指南](CONTRIBUTING.md) |
| 报告安全问题或核对数据边界 | [安全说明](SECURITY.md) |

## 验证与许可

```sh
python -m unittest discover -s tests -v
```

Python 标准库即可运行测试。GitHub Actions 配置了 Linux 与 Windows 检查。请以目标仓库的实际运行记录为准。

代码、原创文档和随附合成样例采用 [MIT 许可](LICENSE)。你导入的数据仍受其原始授权约束。时间戳和账目一致性无法证明历史记录在结果公布前已经冻结。报告只能说明所提供的历史样本。
