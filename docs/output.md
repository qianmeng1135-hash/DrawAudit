# 报告格式 v1

程序先验证所有输入，再在新目录写出 `report.json`、`index.html` 和 `SHA256SUMS.txt`。摘要文件最后写入。目录名可以随运行时间改变，输出内容不包含运行时间和绝对路径。两个 JSON 相同的报告可以来自不同路径。跨平台数学库的末位舍入可能有差异。

## 通用结构

| 字段 | 含义 |
| --- | --- |
| `schema` / `version` | JSON 结构版本与生成工具版本 |
| `kind` | `binary` 为二元事件，`v15` 为历史表格 |
| `sources` | 固定来源标签到原始输入字节 SHA-256 的映射，包含原有 BOM 和换行方式 |
| `windows` | 时间段名称到独立汇总的映射，始终有 `all` |
| `windows.*.start` / `end` / `n` | 首尾日期和样本数，通用日期取 UTC 日历日，历史表使用档案日期 |
| `windows.*.paired` | `wins`、`losses`、`ties` 和条件配对检验 `p_one_sided`，没有差异对时最后一项为空 |
| `windows.*.wilson95` | 95% Wilson 比例区间。二元模式指实际正例比例，历史模式指主对照的命中比例 |

有足够数据时生成 `last_365`、`last_90`、`last_30`。窗口按记录条数截取，只有少于总记录数时才单列。跨年时生成各年汇总。历史模式还可能包含 `through_2020`、`y2021_2024`、`since_2025`。空区间及覆盖全集的分段省略。

## 二元事件

每个窗口的 `positives` 和 `rate` 分别为正例数和占比。`model` 与 `baseline` 各自包含以下字段。

| 字段 | 含义 |
| --- | --- |
| `brier`、`mean_probability` | 概率的均方误差和预测概率均值 |
| `log_loss`、`impossible` | 自然对数损失均值和概率为零的实际结果数。后者大于零时均值为 `null`，表示正无穷 |
| `ece10` | 十箱加权校准误差 |
| `calibration` | 非空分箱数组，每项包含从 0 开始的箱号 `bin`、样本数 `n`、概率均值 `mean_probability`、实际比例 `observed`、区间 `wilson95` |

`brier_gain` 是基线分数减模型分数。`brier_skill` 为相对改善，基线分数为 0 时返回 `null`。所有概率为 0 到 1 的比例。技能分数有可能是负数。

## 历史表格

顶层有档案行数 `archive_size` 和预热行数 `warmup`。仅在明确启用并成功完成汇总核对后才有 `cross_check_rows`。窗口包含起止期号、形态计数 `shapes`、共同命中 `both`、共同未中 `neither` 与相对固定 6% 参照的单侧尾概率 `p_fair_one_sided`。

`ledgers` 以原表名称为键。`hits`、`hit6`、`hit3` 为命中计数。`only_six`、`only_three`、`mixed` 为历史名单构成的期数，`six` 和 `three` 为累计类别数。`cost`、`gross`、`net`、`drawdown` 为历史模拟金额。`longest_miss`、`trailing_miss` 分别为最长和末尾未命中长度。`rate` 为命中率，`fair_mean`、`score_mean` 为参照比例和存档分数的均值。`fair_brier`、`brier` 分别相对同一名单的命中事件计算。旧版档案缺少可比分值，`score_mean` 和 `brier` 为空。

## 文件一致性

`python -m drawaudit verify 目录` 读取三个固定的本地文件，校验 SHA-256，并用当前版本内置模板从 JSON 重建网页，对比全部字节。不会执行收到的 HTML，也不会打开原始输入。不同工具版本请使用相应版本复核。

这一步不能验证文件作者。可同时修改数据和摘要的人仍可生成一致的报告。需要验证数据来源时，另行保留可信原件和独立的版本记录，再运行一次完整审计。请勿直接打开陌生来源的 HTML。

页面“保存 JSON”始终导出完整报告，包含所有窗口。网页会显示起止日期、统计值、输入摘要，历史模式还显示首尾期号。即使没有原始行，小样本也可能暴露结果。在取得授权且完成披露风险检查之前，保持本地存放。
