(() => {
  "use strict";
  const id = (name) => document.getElementById(name);
  const data = JSON.parse(id("payload").textContent);
  const isBinary = data.kind === "binary";
  const num = (v) => v.toLocaleString("en-US");
  const fixed = (n, digits = 4) => n == null ? "—" : n.toFixed(digits);
  const pct = (n, digits = 2) => n == null ? "—" :
    (Math.abs(n) > 1e5 ? (n * 100).toExponential(2) : (n * 100).toFixed(digits)) + "%";
  const pText = (n) => n == null ? "无差异对" : n === 0 ? "低于浮点精度" :
    (n < 0.0001 ? n.toExponential(2) : fixed(n));
  const interval = (w) => pct(w[0]) + " – " + pct(w[1]);
  const rateTitle = isBinary ? "事件发生率" : "新版历史命中率";
  const node = (tag, text, cls) => {
    const e = document.createElement(tag);
    if (text !== undefined) e.textContent = text;
    if (cls) e.className = cls;
    return e;
  };
  function group(cls, ...children) {
    const e = node("div", undefined, cls);
    e.append(...children);
    return e;
  }
  const note = (t) => node("p", t, "note");
  const info = (t) => node("p", t, "explain");
  const card = (title, value, detail, accent = false) => group("card" + (accent ? " highlight" : ""),
    node("div", title, "caption"), node("div", value, "metric"), note(detail));
  const panel = (title, subtitle) => group("panel", node("h2", title), note(subtitle));
  const keys = (labels) => group("legend", ...labels.map((label, i) =>
    group("key", node("span", "", ["dot", "dot alt", "dot neutral"][i]), node("span", label))));
  function rows(pairs) {
    return group("rows", ...pairs.map(([k, v]) =>
      group("between", node("span", k), node("strong", v))));
  }
  function table(title, columns, records) {
    const t = node("table");
    t.setAttribute("aria-label", title);
    const head = t.createTHead().insertRow();
    columns.forEach((name) => {
      const cell = node("th", name);
      cell.scope = "col";
      head.append(cell);
    });
    const body = t.createTBody();
    records.forEach((line) => {
      const r = body.insertRow();
      line.forEach((value) => {
        const field = r.insertCell();
        field.textContent = value;
        if (String(value).startsWith("-")) field.className = "negative";
      });
    });
    const wrapper = group("data", t);
    wrapper.tabIndex = 0;
    wrapper.setAttribute("role", "region");
    wrapper.setAttribute("aria-label", title + "，可横向滚动");
    return wrapper;
  }
  function pairedPanel(w) {
    const p = w.paired;
    const labels = isBinary ? ["模型误差较小", "基线误差较小", "两者相同"] :
      ["仅新版命中", "仅旧版命中", "两者结果相同"];
    const values = [p.wins, p.losses, p.ties];
    const box = panel("逐条配对比较", isBinary ? "同一事件上比较概率与实际结果的距离" :
      "在相同期次上比对新旧两份固定档案");
    const bars = group("bars");
    bars.setAttribute("aria-hidden", "true");
    values.forEach((count, i) => {
      const bar = group(["bar", "bar alt", "bar neutral"][i]);
      bar.style.width = pct(count / w.n, 6);
      bars.append(bar);
    });
    box.append(bars, keys(labels.map((key, i) => key + " " + num(values[i]))));
    const lines = [
      ["有差异的记录", num(p.wins + p.losses)],
      ["配对单侧 p 值", pText(p.p_one_sided)]
    ];
    if (!isBinary) lines.push(["同时命中 / 同时未中", num(w.both) + " / " + num(w.neither)],
      ["相对 6% 的单侧 p 值", pText(w.p_fair_one_sided)]);
    lines.push([rateTitle + " 95% 区间", interval(w.wilson95)]);
    box.append(rows(lines), info(isBinary ?
      "符号检验只计算哪一方误差更小，忽略平局和差值大小。Brier 分数反映平均误差，两者可能给出不同结论。" :
      "配对检验只用单方命中的期次。公平对照用每期 6% 的二项分布。结果依赖独立性等假设，不代表未来优势。"));
    return box;
  }
  function calibration(w) {
    const box = panel("概率校准", "横轴为分箱内平均概率，纵轴为实际发生率。越靠近虚线，二者越接近。");
    box.append(keys(["模型", "基线"]));
    const figure = node("figure");
    function shape(tag, props, text) {
      const e = document.createElementNS("http://www.w3.org/2000/svg", tag);
      Object.entries(props).forEach(([k, v]) => e.setAttribute(k, v));
      if (text !== undefined) e.textContent = text;
      return e;
    }
    const svg = shape("svg", {viewBox:"0 0 460 278", role:"img",
      "aria-label":"概率可靠性图，详细数值见下方可展开的分箱表"});
    const x = (v) => 49 + 377 * v;
    const y = (v) => 241 - 221 * v;
    for (let i = 0; i <= 5; i++) {
      const v = i / 5;
      const label = pct(v, 0);
      const grid = {stroke:"#e3eae7", "stroke-width":1};
      const style = {fill:"#4d6666", "font-size":12};
      svg.append(shape("line", {x1:x(0), x2:x(1), y1:y(v), y2:y(v), ...grid}),
        shape("line", {x1:x(v), x2:x(v), y1:y(0), y2:y(1), ...grid}),
        shape("text", {x:39,y:y(v)+4,"text-anchor":"end", ...style},label),
        shape("text", {x:x(v),y:264,"text-anchor":"middle", ...style},label));
    }
    svg.append(shape("line", {x1:x(0), y1:y(0), x2:x(1), y2:y(1),
      stroke:"#728181", "stroke-width":1.6, "stroke-dasharray":"5 5"}));
    const values = [];
    [w.model, w.baseline].forEach((s, i) => {
      const label = i === 0 ? "模型" : "基线";
      const color = i === 0 ? "#087566" : "#bb6329";
      s.calibration.forEach((b) => {
        const x0 = x(b.mean_probability);
        const y0 = y(b.observed);
        const bucket = b.bin * 10 + "–" + (b.bin + 1) * 10 + "%";
        const pos = i === 0 ? {cx:x0, cy:y0, r:5.5} : {x:x0-5, y:y0-5, width:10, height:10, rx:1.5};
        const dot = shape(i === 0 ? "circle" : "rect", {...pos, fill:color, stroke:"white", "stroke-width":1.3});
        dot.append(shape("title", {}, label + " · " + bucket + " · " + b.n + " 条 · 实际 " + pct(b.observed)));
        svg.append(dot);
        values.push([label, bucket, b.n, pct(b.mean_probability), pct(b.observed), interval(b.wilson95)]);
      });
    });
    figure.append(svg, node("figcaption", "每个点代表一个非空分箱，悬停或展开表格可查看样本量。"));
    const details = node("details");
    details.append(node("summary", "查看分箱数据与 95% 区间"), table("分箱数据",
      ["来源", "概率段", "样本", "平均值", "实际值", "Wilson 区间"], values));
    box.append(figure, details);
    return box;
  }
  function binaryView(w) {
    const loss = (m) => m.impossible ? "∞（" + m.impossible + " 条）" : fixed(m.log_loss, 5);
    const grid = group("grid",
      card("已核对事件", num(w.n), "实际发生 " + num(w.positives) + " 次", true),
      card("模型 Brier", fixed(w.model.brier, 5), "均方误差，越低越好"),
      card("基线 Brier", fixed(w.baseline.brier, 5), "同一批已结束的事件"),
      card("相对技能分数", pct(w.brier_skill), w.brier_skill == null ? "基线误差为零，未定义" : "正值表示误差低于基线"));
    const metrics = panel("评分明细", "对数损失使用自然对数。概率为零的事件实际发生时，损失为正无穷。");
    metrics.append(table("概率评分", ["来源", "平均概率", "实际发生率", "Brier", "对数损失", "校准误差 ECE₁₀"],
      [w.model, w.baseline].map((m, i) => [i === 0 ? "模型" : "基线", pct(m.mean_probability), pct(w.rate),
        fixed(m.brier, 6), loss(m), pct(m.ece10)])),
      info("时间戳检查能发现明显的先后错误，无法证明记录从未被事后修改。若样本有关联，或看过结果才挑选时间段，区间与 p 值仅供描述。"));
    return [grid, group("panels", calibration(w), pairedPanel(w)), metrics];
  }
  function historyView(w) {
    const m = w.ledgers["命中优先"];
    const b = w.ledgers["旧版10组六"];
    const grid = group("grid",
      card("已核对期数", num(w.n), "已排除 " + num(data.warmup) + " 期预热", true),
      card("新版命中记录", num(m.hits), "占比 " + pct(m.rate)),
      card("旧版命中记录", num(b.hits), "占比 " + pct(b.rate)),
      card("同场命中差", num(m.hits - b.hits), "新版减去旧版"));
    const distribution = panel("历史形态分布", "三个互斥类别覆盖全部已核对记录。");
    const expected = {"组六":0.72, "组三":0.27, "豹子":0.01};
    distribution.append(table("形态频数", ["形态","期数","历史占比","均匀参照"],
      Object.entries(w.shapes).map(([k,v]) => [k,num(v),pct(v/w.n),pct(expected[k])])),
      rows([["新版记录的 Brier", fixed(m.brier, 8)], ["对应的均匀参照 Brier", fixed(m.fair_brier, 8)]]),
      info("原表中的分值仅用于复核。不同名单所定义的事件不同，不能直接用各自的 Brier 大小评判优劣。"));
    const ledger = panel("历史账目复核", "保留来源表中的方案名。金额按历史规则模拟，单位为元。");
    ledger.append(table("历史账目", ["原表名称","命中期数","成本","返还","净额","最大回撤","最长未中"],
      Object.entries(w.ledgers).map(([k,v]) => [k,num(v.hits),num(v.cost),num(v.gross),num(v.net),
        num(v.drawdown),num(v.longest_miss)])),
      info("该报告仅核对已有记录。回放不证明记录在开奖前已冻结，也不代表实际交易、样本外表现或未来收益。"));
    return [grid, group("panels",distribution,pairedPanel(w)), ledger];
  }
  const windows = {all:"全部记录",through_2020:"截至 2020 年",y2021_2024:"2021 – 2024 年",since_2025:"2025 年起"};
  const picker = id("window");
  const windowKeys = Object.keys(data.windows).sort((a,b) => Number(/^[0-9]+$/.test(a))-Number(/^[0-9]+$/.test(b)));
  for (const key of windowKeys) {
    const text = windows[key] || (key.startsWith("last_") ? "最近 " + key.slice(5) + " 条" : key + " 年");
    picker.append(new Option(text, key));
  }
  picker.value = "all";
  function render() {
    const w = data.windows[picker.value];
    id("dates").textContent = w.start + " 至 " + w.end + (isBinary ? " · UTC 结果日期" :
      " · " + w.first_issue + " – " + w.last_issue + " 期");
    id("report").replaceChildren(...(isBinary ? binaryView(w) : historyView(w)));
  }
  const sample = data.sources.events === "737dd18cbef4e30835e5c82ea4bba96d95866da638ab831b445e2353bac0b4cb" ||
    data.sources.draws === "56df5856d2997b1999ec9d46d37702da02eaafeb939d241afb0e20b3182c66a0";
  id("tag").textContent = (sample ? "合成示例" : "历史记录") + (isBinary ? "   /   BINARY EVENTS" : "   /   PL3 ARCHIVE");
  id("title").textContent = isBinary ? "概率预测审计" : "排列三历史回测复核";
  document.title = "DrawAudit · " + id("title").textContent;
  const meta = id("meta");
  meta.append(info(isBinary ? "已检查唯一编号、概率范围、时间先后及结果排序。每条记录的共同时间应是两份预测都已固定的时间。"
    : "已比对开奖档案、表 03 的组六记录及表 27 的三个已完成方案。原始模型参数与训练过程不在本次核验范围。"));
  if (data.cross_check_rows) meta.append(note("已匹配汇总表 28 的 " + data.cross_check_rows["28"] +
    " 行及表 30 的 " + data.cross_check_rows["30"] + " 行。"));
  meta.append(node("h3","输入文件 SHA-256"));
  for (const [key, value] of Object.entries(data.sources)) meta.append(node("code",key + "  " + value));
  meta.append(note("摘要可用于对照输入版本。复核前请核对分享权限，少量样本的汇总或输入摘要也可能有识别风险。"));
  id("version").textContent = "DrawAudit  " + data.version + "  /  JSON v" + data.schema;
  id("json").addEventListener("click", () => {
    const blob = new Blob([id("payload").textContent], {type:"application/json"});
    const url = URL.createObjectURL(blob);
    const link = node("a");
    link.href = url;
    link.download = "report.json";
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 2000);
  });
  id("print").addEventListener("click", () => window.print());
  picker.addEventListener("change", render);
  render();
})();
