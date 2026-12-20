(function () {
  "use strict";

  const state = {
    questions: [],
    current: null,
    student: localStorage.getItem("geodoctor.student") || "web-demo",
    health: { llm: false, model: "", base_url: "" },
    diagnosis: null,
    tabCache: {},
    busy: false,
    choice: "",
    pdImage: "",
  };

  const $ = (sel) => document.querySelector(sel);

  // 四个一级入口；原来 9 项功能合并到分组下的标签页
  const GROUPS = {
    home: { label: "首页", views: [] },
    diagnose: { label: "诊断", views: [["paperdiagnose", "我的试卷"], ["diagnose", "题库选一道"]] },
    bank: { label: "题库", views: [["bank", "浏览"], ["paper", "组卷"], ["case", "案例生题"]] },
    mine: { label: "我的", views: [["mastery", "学情"], ["wrongbook", "错题本"], ["history", "记录"]] },
  };
  const VIEW_GROUP = {};
  Object.entries(GROUPS).forEach(([group, cfg]) => {
    cfg.views.forEach(([view]) => {
      VIEW_GROUP[view] = group;
    });
  });
  const els = {
    subnav: $("#subnav"),
    views: {
      home: $("#view-home"),
      paperdiagnose: $("#view-paperdiagnose"),
      diagnose: $("#view-diagnose"),
      similar: $("#view-similar"),
      paper: $("#view-paper"),
      mastery: $("#view-mastery"),
      wrongbook: $("#view-wrongbook"),
      history: $("#view-history"),
      bank: $("#view-bank"),
      case: $("#view-case"),
    },
    homeForm: $("#homeForm"),
    homeInput: $("#homeInput"),
    fileInput: $("#fileInput"),
    questionSelect: $("#questionSelect"),
    sampleBtn: $("#sampleBtn"),
    qmeta: $("#qmeta"),
    material: $("#material"),
    prompt: $("#prompt"),
    answer: $("#answer"),
    answerArea: $("#answerArea"),
    choiceOptions: $("#choiceOptions"),
    charCount: $("#charCount"),
    diagnoseBtn: $("#diagnoseBtn"),
    clearBtn: $("#clearBtn"),
    report: $("#report"),
    tabs: $("#tabs"),
    tabPanel: $("#tabPanel"),
    similarSelect: $("#similarSelect"),
    similarText: $("#similarText"),
    similarRun: $("#similarRun"),
    similarResult: $("#similarResult"),
    paperCount: $("#paperCount"),
    paperMinutes: $("#paperMinutes"),
    paperRegion: $("#paperRegion"),
    paperKind: $("#paperKind"),
    paperOrigin: $("#paperOrigin"),
    paperRun: $("#paperRun"),
    paperResult: $("#paperResult"),
    masteryStudent: $("#masteryStudent"),
    masteryRun: $("#masteryRun"),
    wrongStudent: $("#wrongStudent"),
    wrongRun: $("#wrongRun"),
    wrongResult: $("#wrongResult"),
    masteryResult: $("#masteryResult"),
    historyStudent: $("#historyStudent"),
    historyKind: $("#historyKind"),
    historyRun: $("#historyRun"),
    historyResult: $("#historyResult"),
    bankList: $("#bankList"),
    bankRegion: $("#bankRegion"),
    bankKind: $("#bankKind"),
    bankOrigin: $("#bankOrigin"),
    bankSearch: $("#bankSearch"),
    bankReset: $("#bankReset"),
    bankSummary: $("#bankSummary"),
    pdQuestion: $("#pdQuestion"),
    pdAnswer: $("#pdAnswer"),
    pdFile: $("#pdFile"),
    pdPick: $("#pdPick"),
    pdSplit: $("#pdSplit"),
    pdCamera: $("#pdCamera"),
    pdHint: $("#pdHint"),
    pdPreview: $("#pdPreview"),
    pdImage: $("#pdImage"),
    pdClearImage: $("#pdClearImage"),
    pdRun: $("#pdRun"),
    pdFullQuestion: $("#pdFullQuestion"),
    pdDiag: $("#pdDiag"),
    pdDiagResult: $("#pdDiagResult"),
    pdResult: $("#pdResult"),
    caseInput: $("#caseInput"),
    caseTotal: $("#caseTotal"),
    caseSample: $("#caseSample"),
    caseRun: $("#caseRun"),
    caseResult: $("#caseResult"),
    reportActions: $("#reportActions"),
    printReport: $("#printReport"),
    copyReport: $("#copyReport"),
    followup: $("#followup"),
    followupLog: $("#followupLog"),
    followupForm: $("#followupForm"),
    followupInput: $("#followupInput"),
    cameraModal: $("#cameraModal"),
    cameraVideo: $("#cameraVideo"),
    cameraCanvas: $("#cameraCanvas"),
    cameraClose: $("#cameraClose"),
    cameraCancel: $("#cameraCancel"),
    cameraCapture: $("#cameraCapture"),
    recentList: $("#recentList"),
    modelBtn: $("#modelBtn"),
    modelLabel: $("#modelLabel"),
    settingsModal: $("#settingsModal"),
    closeSettings: $("#closeSettings"),
    cfgBase: $("#cfgBase"),
    cfgModel: $("#cfgModel"),
    cfgKey: $("#cfgKey"),
    cfgStatus: $("#cfgStatus"),
    presetDeepSeek: $("#presetDeepSeek"),
    saveConfig: $("#saveConfig"),
    toast: $("#toast"),
  };

  // ---------- utils ----------
  function esc(value) {
    return String(value == null ? "" : value)
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;")
      .replaceAll("'", "&#39;");
  }

  function pct(value) { return Math.round((Number(value) || 0) * 100); }
  function num(value) {
    const n = Number(value) || 0;
    return Number.isInteger(n) ? String(n) : n.toFixed(1);
  }

  function toast(message, kind) {
    if (!message) return;
    els.toast.textContent = message;
    els.toast.className = "toast show" + (kind ? " " + kind : "");
    clearTimeout(toast._timer);
    toast._timer = setTimeout(() => { els.toast.className = "toast"; }, 4200);
  }

  async function api(path, body) {
    const options = { method: body === undefined ? "GET" : "POST", headers: {} };
    if (body !== undefined) {
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(body);
    }
    const response = await fetch(path, options);
    let data = null;
    try { data = await response.json(); } catch (err) { throw new Error("服务返回格式异常"); }
    if (!response.ok) throw new Error((data && data.error) || "请求失败");
    return data;
  }

  function setBusy(button, label, busy) {
    if (!button) return;
    if (busy) {
      button.dataset.html = button.innerHTML;
      button.textContent = label;
      button.disabled = true;
    } else {
      if (button.dataset.html) button.innerHTML = button.dataset.html;
      button.disabled = false;
    }
  }

  function updateCharCount() {
    els.charCount.textContent = `${els.answer.value.trim().length} 字`;
  }

  function renderModelStatus() {
    if (state.health.llm) {
      els.modelLabel.textContent = state.health.model || "模型已连接";
      els.modelBtn.querySelector(".dot").classList.add("ok");
      els.modelBtn.title = `模型：${state.health.model}｜${state.health.base_url}`;
    } else {
      els.modelLabel.textContent = "规则模式";
      els.modelBtn.querySelector(".dot").classList.remove("ok");
      els.modelBtn.title = "未连接模型；点击设置 base_url / 模型 / Key";
    }
  }

  // ---------- views ----------
  function renderSubnav(name) {
    const group = VIEW_GROUP[name];
    const cfg = group ? GROUPS[group] : null;
    if (!els.subnav || !cfg || !cfg.views.length) {
      if (els.subnav) els.subnav.classList.add("hidden");
      return;
    }
    els.subnav.classList.remove("hidden");
    els.subnav.innerHTML = cfg.views
      .map(([view, label]) => {
        const active = view === name ? " active" : "";
        return `<button type="button" data-view="${view}" class="${active}">${label}</button>`;
      })
      .join("");
  }

  function showView(name) {
    Object.entries(els.views).forEach(([key, node]) => {
      if (node) node.classList.toggle("hidden", key !== name);
    });
    // 深链接：#bank / #case 等
    try {
      if (location.hash !== "#" + name) history.replaceState(null, "", "#" + name);
    } catch (e) {
      /* file:// 下可能不支持，忽略 */
    }
    document.querySelectorAll(".side-nav button").forEach((button) => {
      const group = button.dataset.group || button.dataset.view;
      button.classList.toggle("active", group === (VIEW_GROUP[name] || name));
    });
    renderSubnav(name);
    if (name === "diagnose" && !state.current && state.questions.length) {
      selectQuestion(state.questions[0].id, false);
    }
    if (name === "bank") renderBank();
    if (name === "paper" && els.paperRegion) {
      const regions = [...new Set(state.questions.map((q) => q.region).filter(Boolean))];
      const keep = els.paperRegion.value;
      els.paperRegion.innerHTML =
        `<option value="">全部</option>` +
        regions
          .map((r) => {
            const c = state.questions.filter((q) => q.region === r).length;
            return `<option value="${esc(r)}">${esc(r)}（${c}）</option>`;
          })
          .join("");
      if ([...els.paperRegion.options].some((o) => o.value === keep)) els.paperRegion.value = keep;
    }
    if (name === "similar") populateSimilarSelect();
    if (name === "wrongbook") {
      if (els.wrongStudent) els.wrongStudent.value = state.student;
      runWrongbook(false);
    }
    if (name === "mastery") {
      els.masteryStudent.value = state.student;
      runMastery(false);
    }
    if (name === "history") {
      els.historyStudent.value = state.student;
      runHistory(false);
    }
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  // ---------- questions ----------
  function populateSelects() {
    const options = state.questions
      .map((q) => `<option value="${esc(q.id)}">${esc(q.title)}</option>`)
      .join("");
    els.questionSelect.innerHTML = options;
    els.similarSelect.innerHTML = options;
    if (state.current) {
      els.questionSelect.value = state.current.id;
      els.similarSelect.value = state.current.id;
    }
  }

  function populateSimilarSelect() {
    if (state.current) els.similarSelect.value = state.current.id;
  }

  function renderQuestion() {
    const q = state.current;
    if (!q) return;
    if (els.followup) els.followup.classList.add("hidden");
    state.followupTurns = [];
    const isChoice = q.kind === "choice";
    els.qmeta.innerHTML = [
      q.region ? `<span class="tag region">${esc(q.region)}${q.year ? " · " + q.year : ""}</span>` : "",
      `<span class="qid">${esc(q.id)}</span>`,
      `<span>${esc(q.module_names.join(" / "))}</span>`,
      `<span>${isChoice ? "选择题" : "综合题"}</span>`,
      `<span>${esc(q.type)}</span>`,
      `<span>难度 ${q.difficulty}/5</span>`,
      `<span class="meta-strong">${q.score} 分 · ${q.minutes} 分钟</span>`,
    ].join("");
    els.material.textContent = q.material || "";
    els.material.classList.toggle("hidden", !q.material);
    els.prompt.textContent = q.prompt;
    els.sampleBtn.classList.toggle("hidden", isChoice);
    els.answerArea.classList.toggle("choice-mode", isChoice);
    els.choiceOptions.classList.toggle("hidden", !isChoice);
    if (isChoice) {
      els.choiceOptions.innerHTML = q.options.map((option) => `
        <button class="choice-option${state.choice === option.key ? " selected" : ""}"
                type="button" data-choice="${esc(option.key)}">
          <span class="key">${esc(option.key)}</span>
          <span class="text">${esc(option.text)}</span>
        </button>`).join("");
    } else {
      els.choiceOptions.innerHTML = "";
    }
  }

  function resetOutput() {
    state.diagnosis = null;
    state.tabCache = {};
    els.report.classList.add("hidden");
    els.report.innerHTML = "";
    els.tabs.classList.add("hidden");
    els.tabPanel.innerHTML = "";
  }

  function selectQuestion(qid, switchView = true) {
    const question = state.questions.find((q) => q.id === qid);
    if (!question) return;
    state.current = question;
    state.choice = "";
    els.questionSelect.value = question.id;
    els.similarSelect.value = question.id;
    els.answer.value = "";
    updateCharCount();
    renderQuestion();
    resetOutput();
    if (switchView) showView("diagnose");
  }

  // ---------- report ----------
  function statusLabel(point) {
    if (point.status === "hit") return "命中";
    if (point.status === "partial") return "半中";
    return "遗漏";
  }

  function groupByDimension(points) {
    const map = new Map();
    points.forEach((p) => {
      const row = map.get(p.dimension) || { dimension: p.dimension, total: 0, earned: 0 };
      row.total += p.weight;
      row.earned += p.weight * p.credit;
      map.set(p.dimension, row);
    });
    return [...map.values()]
      .map((row) => ({
        ...row,
        earned: Math.round(row.earned * 10) / 10,
        status: row.earned <= 0 ? "miss" : row.earned + 1e-6 < row.total ? "partial" : "hit",
      }))
      .sort((a, b) => b.total - a.total);
  }

  function verdictText(d) {
    const misses = (d.points || []).filter((p) => p.status === "miss");
    if (d.misreads && d.misreads.length) {
      const base = d.misreads[0].detail;
      const missDims = [...new Set(misses.map((p) => p.dimension))];
      return missDims.length ? `${base}；另有 ${missDims.length} 个采分维度未覆盖。` : base;
    }
    const missDims = [...new Set(misses.map((p) => p.dimension))];
    if (missDims.length) {
      const natural = d.points.filter((p) => p.dimension.startsWith("自然"));
      const social = d.points.filter((p) => !p.dimension.startsWith("自然"));
      const sum = (arr) => arr.reduce((s, p) => s + p.weight * p.credit, 0);
      const total = (arr) => arr.reduce((s, p) => s + p.weight, 0);
      return `「${missDims.slice(0, 2).join("」「")}」整条缺失：自然维度 ${num(sum(natural))}/${num(total(natural))} 分，社科维度 ${num(sum(social))}/${num(total(social))} 分。`;
    }
    if (d.term_issues && d.term_issues.length) {
      return `采分维度基本命中，但有 ${d.term_issues.length} 处表述未达术语要求，分数被压在“半中”。`;
    }
    return "本题采分维度已覆盖。建议做一道同维度变式，确认不是只记住了这道题。";
  }

  function anatomy(points) {
    return points.map((p) => {
      const fill = Math.max(0, Math.min(100, pct(p.credit)));
      const title = `${p.dimension}｜${p.weight} 分｜${statusLabel(p)}`;
      const name = p.dimension.replace(/^(自然|社科)-/, "");
      return `<div class="seg ${p.status}" style="flex:${p.weight};--fill:${fill}%" title="${esc(title)}"><span>${esc(name)}</span><b>${p.weight}</b></div>`;
    }).join("");
  }

  function dimensionBoard(points) {
    const groups = [
      { name: "自然维度", filter: (p) => p.dimension.startsWith("自然") },
      { name: "社科维度", filter: (p) => !p.dimension.startsWith("自然") },
    ];
    return `<div class="dim-board">${groups.map((group) => {
      const rows = groupByDimension(points.filter(group.filter));
      const body = rows.length
        ? `<div class="dim-tiles">${rows.map((row) => `
            <div class="dim-tile ${row.status}" style="--fill:${pct(row.total ? row.earned / row.total : 0)}%">
              <span class="dt-name">${esc(row.dimension.replace(/^(自然|社科)-/, ""))}</span>
              <span class="dt-score">${num(row.earned)} / ${num(row.total)} 分</span>
            </div>`).join("")}</div>`
        : `<p class="dim-empty">本题未设该组采分维度</p>`;
      return `<div class="dim-col"><div class="dim-col-head"><span>${group.name}</span><span>得分 / 满分</span></div>${body}</div>`;
    }).join("")}</div>`;
  }

  function evidenceRow(point) {
    const mark = point.status === "hit" ? "✓" : point.status === "partial" ? "◐" : "✗";
    const evidence = (point.evidence || [])[0];
    const quote = evidence
      ? `<span class="ev-quote">“${esc(evidence.clause)}”</span>`
      : `<span class="ev-quote muted">未出现相关表述</span>`;
    return `<div class="ev-row ${point.status}">
      <div class="ev-mark">${mark}</div>
      <div class="ev-dim">${esc(point.dimension)}<small>${point.weight} 分 · ${statusLabel(point)}</small></div>
      <div class="ev-body">${quote}<span class="ev-note">${esc(point.statement)}</span></div>
    </div>`;
  }

  function setTabsForKind(kind) {
    const variants = document.querySelector('.tabbar button[data-tab="variants"]');
    if (variants) variants.classList.toggle("hidden", kind === "choice");
  }

  function renderChoiceReport(data) {
    const d = data.diagnosis;
    const q = data.question;
    const choice = data.choice;
    const correct = Boolean(choice && choice.correct);
    const rate = pct(d.rate);
    const selectedText = choice ? `${choice.selected}：${choice.options.find((o) => o.key === choice.selected)?.text || ""}` : "";
    const correctText = choice ? `${choice.correct_key}：${choice.options.find((o) => o.key === choice.correct_key)?.text || ""}` : "";

    els.report.innerHTML = `
      <div class="report-kicker">
        <span>GEO DOCTOR · 选择题诊断</span>
        <span>${esc(q.id)} · ${new Date().toLocaleDateString("zh-CN")}</span>
      </div>
      <div class="report-top">
        <div>
          <div class="score-block">
            <span class="score" style="color:${correct ? "var(--green)" : "var(--red)"}">${num(d.earned)}</span>
            <span class="total">/ ${num(d.total)}</span>
          </div>
          <div class="score-caption">${correct ? "判断正确" : "判断错误"} · 采分维度 ${q.dimensions.map(esc).join(" / ")}</div>
          <div class="tag-row">
            ${q.module_names.map((m) => `<span class="tag">${esc(m)}</span>`).join("")}
            <span class="tag">选择题</span>
            <span class="tag">${esc(q.type)}</span>
          </div>
        </div>
        <div class="verdict">
          <div class="stamp" style="color:${correct ? "var(--green)" : "var(--red)"};border-color:${correct ? "var(--green)" : "var(--red)"}">${correct ? "正确" : "错选"}</div>
          <h2>${correct ? `判断正确：${esc(choice.correct_key)} 是正确项` : `你选了 ${esc(choice.selected)}，正确项是 ${esc(choice.correct_key)}`}</h2>
          <p>${correct ? esc(correctText) : `你的选项：${esc(selectedText)}；正确项：${esc(correctText)}`}</p>
        </div>
      </div>

      <div class="report-section">
        <div class="section-head"><h3>选项拆解</h3><span class="section-note">正确项与干扰项分别为什么成立 / 不成立</span></div>
        <div class="choice-result">${choice.options.map((option) => `
          <div class="choice-row ${option.is_correct ? "correct" : ""} ${option.is_selected && !option.is_correct ? "selected-wrong" : ""}">
            <div class="key">${esc(option.key)}</div>
            <div>
              <div>${esc(option.text)}</div>
              <div class="badges">
                ${option.is_correct ? `<span class="badge">正确项</span>` : ""}
                ${option.is_selected ? `<span class="badge">你的选择</span>` : ""}
              </div>
              <div class="analysis">${esc(option.analysis || "暂无解析")}</div>
            </div>
          </div>`).join("")}</div>
      </div>

      <div class="report-section">
        <div class="section-head"><h3>下一步</h3><span class="section-note">选择题的关键是判据，不是背选项</span></div>
        <div class="next-list">${(d.next_actions || []).slice(0, 3).map((action) => `<div class="next-item">${esc(action)}</div>`).join("")}</div>
      </div>

      <details class="reference">
        <summary>展开正确判据</summary>
        <p>${esc(data.model_answer || "")}</p>
      </details>

      <div class="report-tools">
        <button class="ghost-btn" type="button" data-ai="1">AI 讲评</button>
        <button class="ghost-btn" type="button" data-tab-jump="similar">本题同类题</button>
        <button class="ghost-btn" type="button" data-tab-jump="mastery">看学情</button>
      </div>
      <div id="aiFeedback"></div>
    `;
    els.report.classList.remove("hidden");
    els.tabs.classList.remove("hidden");
    els.tabPanel.innerHTML = "";
    setActiveTab("");
    setTabsForKind("choice");
    els.report.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  // 整道大题：按小问分别给结果
  function renderPartsReport(data) {
    if (els.tabs) els.tabs.classList.add("hidden");
    if (els.followup) els.followup.classList.add("hidden");
    const parts = data.parts || [];
    const rate = data.total ? Math.round((data.earned / data.total) * 100) : 0;

    const partHtml = parts
      .map((part, index) => {
        const r = part.total ? Math.round((part.earned / part.total) * 100) : 0;
        const rows = (part.points || [])
          .map((p) => {
            const mark = p.status === "hit" ? "✓" : p.status === "partial" ? "◐" : "✗";
            const cls = p.status === "hit" ? "ok" : p.status === "partial" ? "half" : "miss";
            return (
              `<li class="point ${cls}"><span class="mark">${mark}</span>` +
              `<span class="pt">${esc(p.statement || p.dimension)}</span>` +
              `<span class="pw">${num(p.credit * p.weight)} / ${num(p.weight)}</span></li>`
            );
          })
          .join("");
        return (
          `<div class="part-card">` +
          `<div class="part-head"><b>${esc(part.label || "第" + (index + 1) + "问")}</b>` +
          `<span class="part-score">${num(part.earned)} / ${num(part.total)}　${r}%</span></div>` +
          `<p class="part-prompt">${esc(part.prompt || "")}</p>` +
          `<ul class="point-list">${rows}</ul>` +
          (part.answer
            ? `<details class="reveal"><summary>我的作答</summary><p class="answer-text">${esc(part.answer)}</p></details>`
            : `<p class="composer-hint">这一问没有识别到作答</p>`) +
          (part.model_answer
            ? `<details class="reveal"><summary>这一问的参考答案</summary><p>${esc(part.model_answer)}</p></details>`
            : "") +
          `</div>`
        );
      })
      .join("");

    els.report.innerHTML =
      `<div class="report-kicker"><span>GEO DOCTOR · 整题诊断</span>` +
      `<span>${parts.length} 个小问</span></div>` +
      `<div class="report-top"><div class="score-block">` +
      `<span class="score">${num(data.earned)}</span><span class="total">/ ${num(data.total)}</span></div>` +
      `<div class="score-caption">总分 ${rate}%　按小问分别判，每问用自己的采分点</div></div>` +
      `<p class="parts-note">下面逐问列；每个采分点写的是"答到什么才给分"，右侧是你的得分。</p>` +
      `<div class="parts-wrap">${partHtml}</div>`;
    els.report.classList.remove("hidden");
    showReportActions();
  }

  function showReportActions() {
    if (els.reportActions) els.reportActions.classList.remove("hidden");
  }

  function reportSummaryText() {
    const q = state.current || {};
    const d = state.diagnosis || {};
    const lines = [`GeoDoctor 诊断单 · ${q.title || ""}`, `得分 ${d.earned ?? "-"} / ${d.total ?? "-"}`];
    const misses = (d.points || []).filter((p) => p.status !== "hit");
    if (misses.length) {
      lines.push("丢分点：");
      misses.slice(0, 6).forEach((p) => lines.push(`· ${p.dimension}：${p.statement || ""}（${p.score}/${p.weight}）`));
    }
    const next = (d.next_actions || []).slice(0, 3);
    if (next.length) {
      lines.push("下一步：");
      next.forEach((x) => lines.push(`· ${x}`));
    }
    return lines.join("\n");
  }

  function renderReport(data) {
    if (data.multi) {
      renderPartsReport(data);
      return;
    }
    if (data.choice) {
      renderChoiceReport(data);
      return;
    }
    setTabsForKind("constructed");
    const d = data.diagnosis;
    const q = data.question;
    const rate = pct(d.rate);
    const low = rate < 50;
    const scoreColor = rate >= 70 ? "var(--green)" : rate >= 50 ? "var(--ink)" : "var(--red)";
    const ordered = [
      ...d.points.filter((p) => p.status === "miss"),
      ...d.points.filter((p) => p.status === "partial"),
      ...d.points.filter((p) => p.status === "hit"),
    ];
    const misses = d.points.filter((p) => p.status === "miss");
    const visible = ordered.slice(0, 6);
    const rest = ordered.slice(6);
    const next = (d.next_actions || []).slice(0, 3);
    const missDims = [...new Set(misses.map((p) => p.dimension))];
    const termCount = (d.term_issues || []).length;
    const natural = d.points.filter((p) => p.dimension.startsWith("自然"));
    const social = d.points.filter((p) => !p.dimension.startsWith("自然"));
    const sum = (arr) => arr.reduce((s, p) => s + p.weight * p.credit, 0);

    els.report.innerHTML = `
      <div class="report-kicker">
        <span>GEO DOCTOR · 诊断单</span>
        <span>${esc(q.id)} · ${new Date().toLocaleDateString("zh-CN")}</span>
      </div>
      <div class="report-top">
        <div>
          <div class="score-block">
            <span class="score" style="color:${scoreColor}">${num(d.earned)}</span>
            <span class="total">/ ${num(d.total)}</span>
          </div>
          <div class="score-caption">得分率 <b>${rate}%</b> · 采分覆盖率 <b>${pct(d.coverage)}%</b></div>
          <div class="tag-row">
            ${q.module_names.map((m) => `<span class="tag">${esc(m)}</span>`).join("")}
            <span class="tag">${esc(q.type)}</span>
            ${missDims.slice(0, 3).map((m) => `<span class="tag miss">${esc(m)}</span>`).join("")}
          </div>
        </div>
        <div class="verdict">
          <div class="stamp" style="color:${low ? "var(--red)" : "var(--green)"};border-color:${low ? "var(--red)" : "var(--green)"}">${esc(d.grade)}</div>
          <h2>${esc(verdictText(d))}</h2>
          <p>自然维度与社科维度分开看：自然 ${num(sum(natural))} 分，社科 ${num(sum(social))} 分；术语待规范 ${termCount} 处。</p>
        </div>
      </div>

      <div class="report-section">
        <div class="section-head"><h3>分数解剖</h3><span class="section-note">每一格 = 一个采分点的分值</span></div>
        <div class="anatomy">${anatomy(d.points)}</div>
        <div class="legend">
          <span><i class="l-hit"></i>命中</span>
          <span><i class="l-partial"></i>半中（按比例给分）</span>
          <span><i class="l-miss"></i>遗漏</span>
        </div>
      </div>

      <div class="report-section">
        <div class="section-head"><h3>采分维度板</h3><span class="section-note">先看哪一列空，再看句子</span></div>
        ${dimensionBoard(d.points)}
      </div>

      <div class="report-section">
        <div class="section-head"><h3>证据链</h3><span class="section-note">先看遗漏和半中，命中放最后</span></div>
        <div class="evidence-list">${visible.map(evidenceRow).join("")}</div>
        ${rest.length ? `<details class="evidence-more"><summary>查看其余 ${rest.length} 个采分点</summary><div class="evidence-list">${rest.map(evidenceRow).join("")}</div></details>` : ""}
      </div>

      <div class="report-section">
        <div class="section-head"><h3>下一步</h3><span class="section-note">只做这三件事</span></div>
        <div class="next-list">${next.map((action) => `<div class="next-item">${esc(action)}</div>`).join("")}</div>
      </div>

      <details class="reference">
        <summary>诊断完成，展开参考答案</summary>
        <p>${esc(data.model_answer || "")}</p>
      </details>

      <div class="report-tools">
        <button class="ghost-btn" type="button" data-ai="1">AI 讲评</button>
        <button class="ghost-btn" type="button" data-tab-jump="similar">本题同类题</button>
        <button class="ghost-btn" type="button" data-tab-jump="variants">同维度变式</button>
        <button class="ghost-btn" type="button" data-tab-jump="paper">按学情组卷</button>
      </div>
      <div id="aiFeedback"></div>
    `;

    els.report.classList.remove("hidden");
    els.tabs.classList.remove("hidden");
    els.tabPanel.innerHTML = "";
    setActiveTab("");
  }

  function addRecent(question, diagnosis) {
    const list = JSON.parse(localStorage.getItem("geodoctor.recent") || "[]");
    const item = {
      qid: question.id,
      title: question.title,
      score: diagnosis.earned,
      total: diagnosis.total,
      time: Date.now(),
    };
    const next = [item, ...list.filter((row) => row.qid !== item.qid)].slice(0, 6);
    localStorage.setItem("geodoctor.recent", JSON.stringify(next));
    renderRecent();
  }

  function renderRecent() {
    const list = JSON.parse(localStorage.getItem("geodoctor.recent") || "[]");
    if (!list.length) {
      els.recentList.innerHTML = `<p class="side-empty">还没有记录</p>`;
      return;
    }
    els.recentList.innerHTML = list.map((row) => `
      <button class="recent-item" type="button" data-open-qid="${esc(row.qid)}">
        ${esc(row.title)}
        <small>${num(row.score)} / ${num(row.total)} 分</small>
      </button>`).join("");
  }

  async function diagnose() {
    if (!state.current) return;
    const isChoice = state.current.kind === "choice";
    const answer = els.answer.value.trim();
    if (isChoice && !state.choice) {
      toast("先选一个选项。", "error");
      return;
    }
    if (!isChoice && answer.length < 4) {
      toast("先把你的作答写进来，至少写一两句话。", "error");
      els.answer.focus();
      return;
    }
    if (state.busy) return;
    state.busy = true;
    setBusy(els.diagnoseBtn, isChoice ? "判题中…" : "诊断中…", true);
    try {
      const payload = {
        qid: state.current.id,
        student: state.student,
      };
      if (isChoice) payload.choice = state.choice;
      else payload.answer = answer;
      const data = await api("/api/diagnose", payload);
      state.diagnosis = data.diagnosis;
      renderReport(data);
      showReportActions();
      if (!data.multi) setupFollowup();
      addRecent(data.question, data.diagnosis);
      toast(`诊断完成：${data.diagnosis.earned} / ${data.diagnosis.total} 分`, "ok");
    } catch (err) {
      toast(err.message || "诊断失败", "error");
    } finally {
      state.busy = false;
      setBusy(els.diagnoseBtn, "", false);
    }
  }

  // ---------- tool results ----------
  function similarHtml(data) {
    const hits = data.hits || [];
    if (!hits.length) return `<p class="item-note">题库里暂时没有采分结构相近的题。可以先用同维度变式。</p>`;
    return `<div class="similar-list">${hits.map((hit) => `
      <div class="similar-item">
        <div class="item-top">
          <span class="item-title"><span class="qid">${esc(hit.question.id)}</span>${esc(hit.question.title)}</span>
          <span class="item-meta">结构匹配 ${pct(hit.structure_score)}% · 综合 ${pct(hit.score)}%</span>
        </div>
        <div class="match-bar"><i style="width:${pct(hit.structure_score)}%"></i></div>
        <div class="tag-row">${hit.shared_dimensions.map((d) => `<span class="tag ${d.startsWith("自然") ? "natural" : "social"}">${esc(d)}</span>`).join("")}</div>
        <div class="item-note">${hit.reasons.map(esc).join("；")}</div>
        ${hit.extra_dimensions.length ? `<div class="item-note">额外覆盖：${hit.extra_dimensions.map(esc).join("、")}</div>` : ""}
        <div class="item-actions"><button class="mini-btn" type="button" data-open-qid="${esc(hit.question.id)}">打开这道题</button></div>
      </div>`).join("")}</div>`;
  }

  function variantsHtml(data) {
    const variants = data.variants || [];
    if (!variants.length) return `<p class="item-note">这道题还没有配置变式模板。</p>`;
    return `<div class="variant-list">${variants.map((variant) => {
      const checks = Object.entries(variant.validation.checks || {});
      return `<div class="variant-item">
        <div class="item-top">
          <span class="item-title">${esc(variant.title)}</span>
          <span class="item-meta">${variant.validation.passed ? "六项校验通过" : "校验未通过"}</span>
        </div>
        <div class="variant-material">${esc(variant.material)}</div>
        <div class="variant-prompt">${esc(variant.prompt)}</div>
        <div class="check-grid">${checks.map(([name, check]) => `<span class="check ${check.passed ? "ok" : "bad"}" title="${esc(check.detail)}">${check.passed ? "✓" : "✗"} ${esc(name)}</span>`).join("")}</div>
        <div class="item-note">${esc(variant.transfer_note)}</div>
      </div>`;
    }).join("")}</div>`;
  }

  function paperHtml(data) {
    const paper = data.paper;
    const s = paper.summary;
    return `<p class="item-note">${s.questions} 题 · ${s.total_score} 分 · 预计 ${s.total_minutes} 分钟 ·
        待补维度覆盖 ${s.weak_covered}/${s.weak_dimensions}（${pct(s.weak_coverage_rate)}%）</p>
      <div class="paper-list" style="margin-top:10px">${paper.items.map((item, index) => `
        <div class="paper-item">
          <div class="item-top">
            <span class="item-title"><span class="qid">${index + 1}.</span>${esc(item.title)}</span>
            <span class="item-meta">${item.score} 分 · ${item.minutes} 分钟</span>
          </div>
          <div class="item-note">${esc(item.type)} · ${esc(item.module.join("、"))}</div>
          <div class="item-note">${esc(item.reason)}</div>
          <div class="item-actions"><button class="mini-btn" type="button" data-open-qid="${esc(item.question_id)}">打开这道题</button></div>
        </div>`).join("")}</div>`;
  }

  function masteryHtml(data) {
    const dims = data.dimensions || [];
    if (!dims.length) return `<p class="item-note">还没有作答记录。做完一次诊断后，这里会出现细粒度掌握度。</p>`;
    const stats = data.stats || {};
    const modules = (data.modules || []).filter((m) => m.mastery != null).slice(0, 6);
    return `<div class="mastery-wrap">
      <div class="mastery-list">${dims.map((row) => {
        const m = pct(row.mastery);
        const cls = m < 45 ? "weak" : m < 70 ? "mid" : "";
        return `<div class="mrow">
          <span>${esc(row.dimension)}</span>
          <span class="mval">${m}% · ${esc(row.status)}</span>
          <div class="mbar"><i class="${cls}" style="width:${m}%"></i></div>
        </div>`;
      }).join("")}</div>
      <aside class="mastery-side">
        <h4>本机累计</h4>
        <div class="mastery-stat">${stats.attempts || 0} 次作答 · ${num(stats.earned || 0)}/${num(stats.total || 0)} 分</div>
        <h4>模块掌握度</h4>
        <div class="module-tags">${modules.map((m) => `<span class="tag">${esc(m.module)} ${pct(m.mastery)}%</span>`).join("") || `<span class="item-note">暂无</span>`}</div>
      </aside>
    </div>`;
  }

  // ---------- tabs (in diagnosis) ----------
  function setActiveTab(name) {
    document.querySelectorAll(".tabbar button").forEach((button) => {
      button.classList.toggle("active", button.dataset.tab === name);
    });
  }

  function renderByName(name, data, target) {
    const html = name === "similar" ? similarHtml(data)
      : name === "variants" ? variantsHtml(data)
      : name === "paper" ? paperHtml(data)
      : name === "mastery" ? masteryHtml(data)
      : "";
    target.innerHTML = html;
  }

  async function loadTab(name) {
    if (!state.current) return;
    els.tabs.classList.remove("hidden");
    setActiveTab(name);
    if (state.tabCache[name]) {
      renderByName(name, state.tabCache[name], els.tabPanel);
      return;
    }
    const button = document.querySelector(`.tabbar button[data-tab="${name}"]`);
    setBusy(button, "加载中…", true);
    els.tabPanel.innerHTML = `<p class="item-note">加载中…</p>`;
    try {
      let data;
      if (name === "similar") data = await api("/api/similar", { qid: state.current.id, n: 4 });
      else if (name === "variants") data = await api("/api/variant", { qid: state.current.id, n: 3, llm: state.health.llm });
      else if (name === "paper") data = await api("/api/paper", { student: state.student, n: 6, minutes: 45 });
      else if (name === "mastery") data = await api(`/api/mastery?student=${encodeURIComponent(state.student)}`);
      state.tabCache[name] = data;
      renderByName(name, data, els.tabPanel);
    } catch (err) {
      els.tabPanel.innerHTML = `<p class="item-note" style="color:var(--red)">${esc(err.message)}</p>`;
      toast(err.message || "加载失败", "error");
    } finally {
      setBusy(button, "", false);
    }
  }

  // ---------- standalone tools ----------
  async function runSimilar() {
    const text = els.similarText.value.trim();
    const qid = els.similarSelect.value;
    if (!text && !qid) {
      toast("先选一道题，或贴一段题干。", "error");
      return;
    }
    setBusy(els.similarRun, "检索中…", true);
    try {
      const data = await api("/api/similar", text ? { text, n: 4 } : { qid, n: 4 });
      els.similarResult.innerHTML = similarHtml(data);
    } catch (err) {
      toast(err.message || "检索失败", "error");
    } finally {
      setBusy(els.similarRun, "", false);
    }
  }

  async function runPaper() {
    const n = Number(els.paperCount.value) || 6;
    const minutes = Number(els.paperMinutes.value) || 45;
    const region = els.paperRegion ? els.paperRegion.value : "";
    const kind = els.paperKind ? els.paperKind.value : "";
    setBusy(els.paperRun, "组卷中…", true);
    try {
      const payload = { student: state.student, n, minutes };
      if (region) payload.regions = [region];
      if (kind) payload.kinds = [kind];
      const origin = els.paperOrigin ? els.paperOrigin.value : "exam";
      payload.origins = origin === "all" ? null : [origin];
      const data = await api("/api/paper", payload);
      els.paperResult.innerHTML = paperHtml(data);
    } catch (err) {
      toast(err.message || "组卷失败", "error");
    } finally {
      setBusy(els.paperRun, "", false);
    }
  }

  async function runMastery(showLoading = true) {
    const student = (els.masteryStudent.value || "").trim() || state.student;
    state.student = student;
    localStorage.setItem("geodoctor.student", student);
    if (showLoading) setBusy(els.masteryRun, "加载中…", true);
    try {
      const data = await api(`/api/mastery?student=${encodeURIComponent(student)}`);
      els.masteryResult.innerHTML = masteryHtml(data);
    } catch (err) {
      toast(err.message || "学情加载失败", "error");
    } finally {
      if (showLoading) setBusy(els.masteryRun, "", false);
    }
  }

  function historyHtml(data) {
    const kind = els.historyKind.value;
    const items = (data.items || []).filter((item) => !kind || item.kind === kind);
    if (!items.length) return `<p class="item-note">还没有符合条件的记录。</p>`;
    return `<div class="paper-list">${items.map((item) => {
      const kindLabel = item.kind === "choice" ? "选择题" : "综合题";
      const weak = (item.weak_dimensions || []).filter(Boolean);
      return `<div class="paper-item">
        <div class="item-top">
          <span class="item-title">${esc(item.title)}</span>
          <span class="item-meta">${esc((item.created_at || "").replace("T", " ").slice(0, 16))} · ${num(item.earned)} / ${num(item.total)} 分</span>
        </div>
        <div class="tag-row">
          <span class="tag">${kindLabel}</span>
          <span class="tag">${esc(item.type)}</span>
          ${(item.modules || []).map((m) => `<span class="tag">${esc(m)}</span>`).join("")}
        </div>
        <div class="item-note">${weak.length ? "薄弱维度：" + weak.map(esc).join("、") : "本次没有遗漏采分维度"}</div>
        ${item.answer
          ? `<details class="reveal"><summary>我的作答（${(item.answer || "").length} 字）</summary><p class="answer-text">${esc(item.answer)}</p></details>`
          : `<div class="item-note">这次没有留下作答文字</div>`}
        ${(item.turns || []).length
          ? `<details class="reveal"><summary>追问 ${(item.turns || []).length} 条</summary><div class="turn-list">${(item.turns || [])
              .map(
                (t) =>
                  `<p class="turn ${t.role === "user" ? "mine" : "ai"}"><b>${t.role === "user" ? "我" : "老师"}</b>：${esc(
                    t.content
                  )}</p>`
              )
              .join("")}</div></details>`
          : ""}
        <div class="item-actions">
          <button class="mini-btn" type="button" data-open-qid="${esc(item.question_id)}">打开这道题</button>
        </div>
      </div>`;
    }).join("")}</div>`;
  }

  function wrongbookHtml(data) {
    if (!data.total_misses) return `<p class="item-note">还没有错题——先做几道题吧。</p>`;
    const cards = (data.dimensions || [])
      .map((d) => {
        const rows = (d.points || [])
          .slice(0, 4)
          .map((pt) => {
            const miss = pt.status === "miss";
            const times = pt.times > 1 ? `<span class="tag">×${pt.times}</span>` : "";
            return `<li class="point ${miss ? "miss" : "half"}"><span class="mark">${miss ? "✗" : "◐"}</span><span class="pt">${esc(pt.statement || "")}${times}</span><span class="pw">${num(pt.score)}/${num(pt.weight)}</span></li>`;
          })
          .join("");
        const buttons = (d.questions || [])
          .slice(0, 2)
          .map((q) => `<button class="mini-btn" type="button" data-open-qid="${esc(q.id)}">再做：${esc((q.title || "").slice(0, 12))}</button>`)
          .join("");
        return `<div class="bank-card">
          <div class="bank-tags">
            <span class="tag miss">${esc(d.dimension)}</span>
            <span class="tag">错 ${d.count} 次</span>
            <span class="tag">丢 ${num(d.lost)} 分</span>
          </div>
          <ul class="point-list">${rows}</ul>
          <div class="actions">${buttons}</div>
        </div>`;
      })
      .join("");
    return `<div class="card">
        <div class="report-kicker"><span>错题本</span><span>${data.attempts} 次作答</span></div>
        <h3>共 ${data.total_misses} 个丢分点，合计丢 ${num(data.total_lost)} 分</h3>
        <p class="composer-hint">按维度从多到少排。点「再做」回到那道题重做。</p>
      </div>
      <p class="composer-hint" style="margin:14px 0 8px">薄弱维度：</p>${cards}
      <button class="primary-btn" id="wrongPaper" type="button" style="margin-top:14px">按这些弱项组一份卷</button>`;
  }

  async function runWrongbook(showLoading = true) {
    const student = (els.wrongStudent.value || "").trim() || state.student;
    state.student = student;
    localStorage.setItem("geodoctor.student", student);
    if (showLoading) setBusy(els.wrongRun, "加载中…", true);
    try {
      const data = await api(`/api/wrongbook?student=${encodeURIComponent(student)}`);
      els.wrongResult.innerHTML = wrongbookHtml(data);
      els.wrongResult.querySelectorAll("[data-open-qid]").forEach((btn) => {
        btn.addEventListener("click", () => {
          selectQuestion(btn.getAttribute("data-open-qid"), true);
          showView("diagnose");
        });
      });
      const paperBtn = document.getElementById("wrongPaper");
      if (paperBtn) {
        paperBtn.addEventListener("click", () => {
          showView("paper");
          setTimeout(() => els.paperRun && els.paperRun.click(), 150);
        });
      }
    } catch (err) {
      toast(err.message || "错题本加载失败", "error");
    } finally {
      if (showLoading) setBusy(els.wrongRun, "", false);
    }
  }

  async function runHistory(showLoading = true) {
    const student = (els.historyStudent.value || "").trim() || state.student;
    state.student = student;
    localStorage.setItem("geodoctor.student", student);
    if (showLoading) setBusy(els.historyRun, "加载中…", true);
    try {
      const data = await api(`/api/history?student=${encodeURIComponent(student)}`);
      els.historyResult.innerHTML = historyHtml(data);
    } catch (err) {
      toast(err.message || "记录加载失败", "error");
    } finally {
      if (showLoading) setBusy(els.historyRun, "", false);
    }
  }

  // ---------- paper / camera ----------
  let cameraStream = null;

  function setPdImage(dataUrl) {
    state.pdImage = dataUrl;
    els.pdImage.src = dataUrl;
    els.pdPreview.classList.remove("hidden");
    els.pdHint.textContent = "图片已收到，正在用本机 OCR 识别…";
    ocrImage(dataUrl);
  }

  function clearPdImage() {
    state.pdImage = "";
    els.pdImage.removeAttribute("src");
    els.pdPreview.classList.add("hidden");
  }

  // 把一整段识别文字拆成「题目 / 作答」。
  // Windows OCR 经常把两段粘成一行，所以不能只靠换行，要用标记词。
  const ANSWER_MARKERS = /(?:^|[\n。；;！!？?，,])\s*(【作答】|【答案】|【解答】|作答[:：]|答案[:：]|答[:：]|解[:：])/;

  function splitQuestionAnswer(text) {
    const raw = String(text || "").trim();
    if (!raw) return { question: "", answer: "" };
    const tagged = raw.match(/【题目】([\s\S]*?)(?=【作答】|$)/);
    const taggedAns = raw.match(/【作答】([\s\S]*)$/);
    if (tagged || taggedAns) {
      return {
        question: (tagged && tagged[1].trim()) || "",
        answer: (taggedAns && taggedAns[1].trim()) || "",
      };
    }
    const hit = ANSWER_MARKERS.exec(raw);
    if (hit && hit.index >= 8) {
      // hit[0] = 标点 + 标记词；标记词后面的内容才是作答
      const markerEnd = hit.index + hit[0].length;
      return {
        question: raw.slice(0, hit.index).trim(),
        answer: raw.slice(markerEnd).trim(),
      };
    }
    return { question: raw, answer: "" };
  }

  function applySplitToForm() {
    const whole = (els.pdQuestion.value || "").trim();
    if (!whole) return false;
    const parts = splitQuestionAnswer(whole);
    if (!parts.answer) return false;
    els.pdQuestion.value = parts.question;
    els.pdAnswer.value = parts.answer;
    els.pdHint.textContent = "已按“答：”把文字拆成题目与作答，请核对后再诊断。";
    return true;
  }

  async function ocrImage(dataUrl) {
    try {
      const data = await api("/api/ocr", { image: dataUrl });
      const text = (data.text || "").trim();
      if (!text) throw new Error("没有识别到文字");
      // 只用来「找题」：识别错字不影响匹配，不用在这里拆题目/作答
      els.pdQuestion.value = text;
      els.pdHint.textContent = "已识别文字。点下面的「在题库里找这道题」，认出是哪道题后用真题细则判分。";
      toast("识别完成，正在题库里比对…", "ok");
      runFind();
    } catch (err) {
      els.pdHint.textContent = "图片识别失败；可以把题干粘到上面的框里。";
      toast(err.message || "图片识别失败", "error");
    }
  }

  async function openCamera() {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      toast("当前浏览器不支持摄像头，请用“上传图片”。", "error");
      return;
    }
    try {
      cameraStream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: { ideal: "environment" } },
        audio: false,
      });
      els.cameraVideo.srcObject = cameraStream;
      els.cameraModal.classList.remove("hidden");
    } catch (err) {
      toast("没有拿到摄像头权限，请用“上传图片”。", "error");
    }
  }

  function closeCamera() {
    if (cameraStream) {
      cameraStream.getTracks().forEach((track) => track.stop());
      cameraStream = null;
    }
    els.cameraVideo.srcObject = null;
    els.cameraModal.classList.add("hidden");
  }

  function captureCamera() {
    const video = els.cameraVideo;
    const canvas = els.cameraCanvas;
    const width = video.videoWidth || 1280;
    const height = video.videoHeight || 720;
    canvas.width = width;
    canvas.height = height;
    canvas.getContext("2d").drawImage(video, 0, 0, width, height);
    const dataUrl = canvas.toDataURL("image/jpeg", 0.86);
    closeCamera();
    setPdImage(dataUrl);
  }

  async function runPaperDiagnose() {
    const questionText = (els.pdFullQuestion.value || "").trim();
    const answer = els.pdAnswer.value.trim();
    if (!questionText) {
      toast("先把整道题粘进来。", "error");
      els.pdFullQuestion.focus();
      return;
    }
    if (!answer) {
      toast("先填写你的作答。", "error");
      els.pdAnswer.focus();
      return;
    }
    setBusy(els.pdDiag, "诊断中…", true);
    const stopProgress = startProgress(els.pdDiagResult, "正在拆解小问");
    try {
      const data = await api("/api/paper_diagnose", {
        question_text: questionText,
        answer,
        student: state.student,
      });
      stopProgress();
      stopProgress();
      els.pdDiagResult.innerHTML = "";
      state.current = data.question;
      state.choice = "";
      state.diagnosis = data.diagnosis;
      state.tabCache = {};
      els.answer.value = answer;
      updateCharCount();
      if (![...els.questionSelect.options].some((option) => option.value === data.question.id)) {
        const option = document.createElement("option");
        option.value = data.question.id;
        option.textContent = data.question.title;
        els.questionSelect.appendChild(option);
      }
      els.questionSelect.value = data.question.id;
      showView("diagnose");
      renderQuestion();
      renderReport(data);
      showReportActions();
      if (!data.multi) setupFollowup();
      addRecent(data.question, data.diagnosis);
      if (data.question.id.startsWith("CUSTOM-")) {
        els.tabs.classList.add("hidden");
        els.report.querySelectorAll("[data-tab-jump]").forEach((button) => button.remove());
      }
      toast(data.match && data.match.mode === "llm" ? "已由 AI 拆解评分细则；建议教师复核" : "已完成诊断", "ok");
    } catch (err) {
      stopProgress();
      els.pdDiagResult.innerHTML =
        `<div class="card warn-card"><h3>诊断失败</h3><p>${esc(err.message || "")}</p></div>`;
      toast(err.message || "试卷诊断失败", "error");
    } finally {
      stopProgress();
      setBusy(els.pdDiag, "AI 拆小问并诊断", false);
    }
  }

  function renderBank() {
    const regions = [...new Set(state.questions.map((q) => q.region).filter(Boolean))];
    const keep = els.bankRegion.value;
    els.bankRegion.innerHTML =
      `<option value="">全部（${state.questions.length}）</option>` +
      regions
        .map((r) => {
          const n = state.questions.filter((q) => q.region === r).length;
          return `<option value="${esc(r)}">${esc(r)}（${n}）</option>`;
        })
        .join("");
    if ([...els.bankRegion.options].some((o) => o.value === keep)) els.bankRegion.value = keep;

    const region = els.bankRegion.value;
    const kind = els.bankKind.value;
    const origin = els.bankOrigin ? els.bankOrigin.value : "";
    const kw = (els.bankSearch.value || "").trim();
    const list = state.questions.filter((q) => {
      if (origin && (q.origin || "exam") !== origin) return false;
      if (region && q.region !== region) return false;
      if (kind && q.kind !== kind) return false;
      if (kw && !(q.title + q.material + q.prompt + q.id).includes(kw)) return false;
      return true;
    });
    if (els.bankSummary) {
      els.bankSummary.textContent =
        `共 ${state.questions.length} 道，当前显示 ${list.length} 道` +
        (origin ? (origin === "generated" ? " · 案例生题" : " · 真题") : "") +
        (region ? ` · ${region}` : "") +
        (kind ? (kind === "choice" ? " · 选择题" : " · 综合题") : "") +
        (kw ? ` · “${kw}”` : "");
    }
    if (!list.length) {
      els.bankList.innerHTML = `<p class="composer-hint">没有符合条件的题目，换个筛选条件试试。</p>`;
      return;
    }
    els.bankList.innerHTML = list
      .map(
        (q) => `
      <div class="bank-card">
        <div class="bank-tags">
          ${q.origin === "generated"
            ? `<span class="tag origin">案例生题</span>`
            : `<span class="tag exam">真题</span>`}
          ${q.region && q.region !== "原创" ? `<span class="tag region">${esc(q.region)}${q.year ? " · " + q.year : ""}</span>` : ""}
          <span class="tag">${q.kind === "choice" ? "选择题" : "综合题"}</span>
          <span class="tag">${esc(q.type)}</span>
          ${(q.dimensions || []).slice(0, 2).map((d) => `<span class="tag dim">${esc(d)}</span>`).join("")}
        </div>
        <h3>${esc(q.title)}</h3>
        <div class="meta">${esc(q.id)} · ${esc(q.module_names.join(" / "))} · ${q.score} 分</div>
        <div class="material-preview">${esc((q.material || q.prompt || "").slice(0, 90))}</div>
        <div class="actions">
          <button class="mini-btn" type="button" data-open-qid="${esc(q.id)}">诊断这道题</button>
          <button class="mini-btn" type="button" data-open-similar="${esc(q.id)}">找同类题</button>
        </div>
      </div>`
      )
      .join("");
  }

  // ---------- AI feedback ----------
  async function aiFeedback() {
    if (!state.current) return;
    const answer = els.answer.value.trim();
    if (answer.length < 4) {
      toast("先写作答，再让 AI 讲评。", "error");
      return;
    }
    const button = els.report.querySelector("[data-ai]");
    if (!button || state.busy) return;
    state.busy = true;
    setBusy(button, "讲评中…", true);
    try {
      const data = await api("/api/feedback", {
        qid: state.current.id,
        answer,
        student: state.student,
      });
      const target = els.report.querySelector("#aiFeedback");
      if (target) {
        const label = data.source === "llm" ? "AI 讲评" : "规则讲评";
        target.innerHTML = `<div class="ai-feedback">
          <div class="section-head"><h3>${label}</h3><span class="section-note">${data.source === "llm" ? "基于诊断结果" : "模型未启用"}</span></div>
          <p>${esc(data.feedback)}</p>
          ${data.warning ? `<p class="item-note">${esc(data.warning)}</p>` : ""}
        </div>`;
        target.scrollIntoView({ behavior: "smooth", block: "start" });
      }
      toast(data.source === "llm" ? "AI 讲评已生成" : "已使用规则讲评", data.source === "llm" ? "ok" : "");
    } catch (err) {
      toast(err.message || "讲评失败", "error");
    } finally {
      state.busy = false;
      setBusy(button, "", false);
    }
  }

  // ---------- settings ----------
  function openSettings() {
    els.cfgBase.value = state.health.base_url || "https://api.deepseek.com/v1";
    els.cfgModel.value = state.health.model || "deepseek-v4-flash";
    els.cfgKey.value = "";
    els.cfgStatus.textContent = state.health.llm
      ? `当前已连接：${state.health.model}`
      : "当前是规则模式。填入平台网关、模型名和 Key 后可启用 AI 讲评与变式改写。";
    els.cfgStatus.style.color = "var(--muted)";
    els.settingsModal.classList.remove("hidden");
  }

  async function saveConfig() {
    const base_url = els.cfgBase.value.trim();
    const model = els.cfgModel.value.trim();
    const api_key = els.cfgKey.value.trim();
    if (!base_url || !model || !api_key) {
      els.cfgStatus.textContent = "base_url、模型名、Key 都需要填写。";
      els.cfgStatus.style.color = "var(--red)";
      return;
    }
    setBusy(els.saveConfig, "测试中…", true);
    els.cfgStatus.textContent = "正在向模型发一条测试消息…";
    els.cfgStatus.style.color = "var(--muted)";
    try {
      const data = await api("/api/config", { base_url, model, api_key });
      state.health = { ...state.health, llm: true, model: data.model, base_url: data.base_url };
      renderModelStatus();
      els.cfgStatus.textContent = `连接成功：${data.reply || "可用"}`;
      els.cfgStatus.style.color = "var(--green)";
      toast("模型连接成功", "ok");
      setTimeout(() => els.settingsModal.classList.add("hidden"), 700);
    } catch (err) {
      els.cfgStatus.textContent = err.message || "连接失败";
      els.cfgStatus.style.color = "var(--red)";
    } finally {
      setBusy(els.saveConfig, "", false);
    }
  }

  // ---------- home routing ----------
  function routeHome(text) {
    if (!text) {
      toast("先写点什么：题目、作答，或一句需求。", "error");
      els.homeInput.focus();
      return;
    }
    if (/同类|相似题|找.*题/.test(text)) {
      showView("similar");
      els.similarText.value = text;
      runSimilar();
      return;
    }
    if (/组卷|诊断卷|试卷/.test(text) && !/我的作答|我的答案/.test(text)) {
      showView("paper");
      runPaper();
      return;
    }
    if (/学情|掌握度|薄弱/.test(text)) {
      showView("mastery");
      return;
    }
    showView("diagnose");
    els.answer.value = text;
    updateCharCount();
    toast("已切到诊断。如果这段是“题目 + 你的答案”，请选一道同结构的题，或先找同类题。", "ok");
  }

  // ---------- boot / events ----------
  async function boot() {
    try {
      const [questions, health] = await Promise.all([api("/api/questions"), api("/api/health")]);
      state.questions = questions.questions || [];
      state.health = health;
      renderModelStatus();
      renderRecent();
      if (!state.questions.length) {
        toast("题库为空，请先运行 python -m geodoctor init", "error");
        return;
      }
      populateSelects();
      state.current = state.questions[0];
      renderQuestion();
      const startView = (location.hash || "").replace("#", "");
      showView(startView && els.views[startView] ? startView : "home");
    } catch (err) {
      toast(`初始化失败：${err.message}`, "error");
    }
  }

  document.addEventListener("click", (event) => {
    const openQid = event.target.closest("[data-open-qid]");
    if (openQid) {
      selectQuestion(openQid.dataset.openQid);
      return;
    }
    const openSimilar = event.target.closest("[data-open-similar]");
    if (openSimilar) {
      showView("similar");
      els.similarSelect.value = openSimilar.dataset.openSimilar;
      els.similarText.value = "";
      runSimilar();
      return;
    }
    const tab = event.target.closest("[data-tab]");
    if (tab) {
      loadTab(tab.dataset.tab);
      return;
    }
    const jump = event.target.closest("[data-tab-jump]");
    if (jump) {
      loadTab(jump.dataset.tabJump);
      els.tabs.scrollIntoView({ behavior: "smooth", block: "start" });
      return;
    }
    const ai = event.target.closest("[data-ai]");
    if (ai) {
      aiFeedback();
      return;
    }
    const groupBtn = event.target.closest("[data-group]");
    if (groupBtn) {
      event.preventDefault();
      const cfg = GROUPS[groupBtn.dataset.group];
      showView(cfg && cfg.views.length ? cfg.views[0][0] : groupBtn.dataset.group);
      return;
    }
    const view = event.target.closest("[data-view]");
    if (view) {
      event.preventDefault();
      showView(view.dataset.view);
    }
  });

  els.homeForm.addEventListener("submit", (event) => {
    event.preventDefault();
    const text = els.homeInput.value.trim();
    routeHome(text);
    if (text) els.homeInput.value = "";
  });

  els.fileInput.addEventListener("change", async () => {
    const file = els.fileInput.files && els.fileInput.files[0];
    els.fileInput.value = "";
    if (!file) return;
    if (file.type.startsWith("image/")) {
      toast("图片识别需要多模态模型；当前请先粘贴文字，或配置视觉模型后扩展。", "error");
      return;
    }
    try {
      const text = await file.text();
      els.homeInput.value = text.slice(0, 8000);
      toast(`已读入 ${file.name}，可以直接发送或修改。`, "ok");
    } catch (err) {
      toast("文件读取失败", "error");
    }
  });

  els.questionSelect.addEventListener("change", (event) => selectQuestion(event.target.value, false));
  els.choiceOptions.addEventListener("click", (event) => {
    const button = event.target.closest("[data-choice]");
    if (!button) return;
    state.choice = button.dataset.choice;
    renderQuestion();
  });
  els.answer.addEventListener("input", updateCharCount);
  els.diagnoseBtn.addEventListener("click", diagnose);
  els.clearBtn.addEventListener("click", () => {
    els.answer.value = "";
    updateCharCount();
    els.answer.focus();
  });
  els.sampleBtn.addEventListener("click", () => {
    if (!state.current) return;
    if (!state.current.sample_answer) {
      toast("这道题暂时没有示例作答。", "error");
      return;
    }
    els.answer.value = state.current.sample_answer;
    updateCharCount();
    toast("已填入示例作答，可以直接点“开始诊断”。", "ok");
  });

  els.similarRun.addEventListener("click", runSimilar);
  els.paperRun.addEventListener("click", runPaper);
  els.masteryRun.addEventListener("click", () => runMastery(true));
  els.historyRun.addEventListener("click", () => runHistory(true));
  els.historyKind.addEventListener("change", () => runHistory(false));
  els.wrongRun.addEventListener("click", () => runWrongbook());

  if (els.printReport) els.printReport.addEventListener("click", () => window.print());
  if (els.copyReport)
    els.copyReport.addEventListener("click", async () => {
      try {
        await navigator.clipboard.writeText(reportSummaryText());
        toast("要点已复制，可直接粘到微信", "ok");
      } catch (e) {
        toast("复制失败，请手动选择文本", "error");
      }
    });

  els.pdRun.addEventListener("click", runFind);
  if (els.pdDiag) els.pdDiag.addEventListener("click", runPaperDiagnose);

  // ---------- 找题：题干片段 → 题库候选 ----------
  async function runFind() {
    const text = (els.pdQuestion.value || "").trim();
    if (text.length < 8) {
      toast("粘一句题干，或先上传/拍一张照片。", "error");
      els.pdQuestion.focus();
      return;
    }
    setBusy(els.pdRun, "识题中…", true);
    const stopProgress = startProgress(els.pdResult, "正在判断这道题考什么");
    try {
      const data = await api("/api/analyze_question", { text });
      stopProgress();
      const dims = (data.dimensions || [])
        .map((d) => `<span class="tag dim">${esc(d)}</span>`)
        .join("");
      const recs = (data.recommendations || [])
        .map(
          (it) => `
        <div class="bank-card">
          <div class="bank-tags">
            <span class="tag region">${esc(it.region || "原创")}${it.year ? " · " + it.year : ""}</span>
            <span class="tag">${it.kind === "choice" ? "选择题" : "综合题"}</span>
            <span class="tag">${esc(it.reason || "")}</span>
          </div>
          <h3>${esc(it.title)}</h3>
          <div class="item-note">${(it.shared_dimensions || []).map(esc).join("、")}</div>
          <div class="actions"><button class="mini-btn" type="button" data-pick-qid="${esc(it.id)}">练这道</button></div>
        </div>`
        )
        .join("");
      els.pdResult.innerHTML =
        `<div class="card"><div class="report-kicker"><span>这道题考什么</span></div>` +
        `<h3>${esc(data.summary || "（模型没给出概括）")}</h3>` +
        `<div class="tag-row">${data.type ? `<span class="tag">${esc(data.type)}</span>` : ""}${dims}</div>` +
        `<p class="composer-hint">题库里没有原题很正常——下面按这些维度，从真题里挑了同类的。</p></div>` +
        (recs
          ? `<p class="composer-hint" style="margin:14px 0 8px">同维度真题：</p>${recs}`
          : `<p class="composer-hint">题库里暂时没有同维度的题。</p>`);
      els.pdResult.querySelectorAll("[data-pick-qid]").forEach((btn) => {
        btn.addEventListener("click", () => {
          selectQuestion(btn.getAttribute("data-pick-qid"), true);
          showView("diagnose");
          toast("已选好题，写下你的作答再诊断", "ok");
        });
      });
    } finally {
      setBusy(els.pdRun, "识别考点并推荐真题", false);
    }
  }

  function handlePdFile(file) {
    if (!file) return;
    const isImage =
      (file.type && file.type.startsWith("image/")) ||
      /\.(jpe?g|png|webp|bmp|gif)$/i.test(file.name || "");
    if (!isImage) {
      toast("请选择图片文件；文字内容可以直接贴到题目/作答框。", "error");
      return;
    }
    const reader = new FileReader();
    reader.onload = () => setPdImage(String(reader.result || ""));
    reader.onerror = () => toast("图片读取失败", "error");
    reader.readAsDataURL(file);
  }

  els.pdFile.addEventListener("change", () => {
    const file = els.pdFile.files && els.pdFile.files[0];
    els.pdFile.value = "";
    handlePdFile(file);
  });

  // 通道二：显式按钮（部分浏览器对 label+hidden 的触发不灵）
  if (els.pdPick) {
    els.pdPick.addEventListener("click", () => els.pdFile.click());
  }

  // 手动拆分：整段贴进来后可一键切开
  if (els.pdSplit) {
    els.pdSplit.addEventListener("click", () => {
      if (!applySplitToForm()) {
        toast("没找到“答：”之类的标记；请手动把作答剪到下面的框。", "warn");
        els.pdAnswer.focus();
      }
    });
  }

  // 通道三：Ctrl+V 直接粘贴截图
  document.addEventListener("paste", (event) => {
    const view = els.views && els.views.paperdiagnose;
    if (!view || view.classList.contains("hidden")) return;
    const items = (event.clipboardData && event.clipboardData.items) || [];
    for (let i = 0; i < items.length; i += 1) {
      const item = items[i];
      if (item.kind === "file" && item.type && item.type.startsWith("image/")) {
        const file = item.getAsFile();
        if (file) {
          event.preventDefault();
          handlePdFile(file);
          return;
        }
      }
    }
  });

  // 通道四：拖拽入框
  const pdDrop = $("#pdDrop");
  if (pdDrop) {
    ["dragenter", "dragover"].forEach((type) => {
      pdDrop.addEventListener(type, (e) => {
        e.preventDefault();
        pdDrop.classList.add("dropping");
      });
    });
    ["dragleave", "drop"].forEach((type) => {
      pdDrop.addEventListener(type, () => pdDrop.classList.remove("dropping"));
    });
    pdDrop.addEventListener("drop", (e) => {
      e.preventDefault();
      const file = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
      handlePdFile(file);
    });
  }

  els.pdCamera.addEventListener("click", openCamera);
  els.pdClearImage.addEventListener("click", clearPdImage);
  els.cameraClose.addEventListener("click", closeCamera);
  els.cameraCancel.addEventListener("click", closeCamera);
  els.cameraCapture.addEventListener("click", captureCamera);

  els.modelBtn.addEventListener("click", openSettings);
  els.closeSettings.addEventListener("click", () => els.settingsModal.classList.add("hidden"));
  els.settingsModal.addEventListener("click", (event) => {
    if (event.target === els.settingsModal) els.settingsModal.classList.add("hidden");
  });
  els.presetDeepSeek.addEventListener("click", () => {
    els.cfgBase.value = "https://api.deepseek.com/v1";
    els.cfgModel.value = "deepseek-v4-flash";
    els.cfgStatus.textContent = "已填入 DeepSeek 预设；仍 401 说明 Key 不属于该平台或已失效。";
    els.cfgStatus.style.color = "var(--muted)";
  });
  els.saveConfig.addEventListener("click", saveConfig);

  // ---------- 进度提示 ----------
  // 长任务（拆细则 / 出题）没有真实进度可拿，就老实显示已等待秒数和当前阶段。
  function startProgress(host, label) {
    if (!host) return () => {};
    const started = Date.now();
    host.innerHTML =
      `<div class="progress"><div class="progress-bar"><i></i></div>` +
      `<p class="progress-text" id="progText">${esc(label)}（已等待 0 秒）</p></div>`;
    const text = host.querySelector("#progText");
    const timer = setInterval(() => {
      const sec = Math.round((Date.now() - started) / 1000);
      let stage = label;
      if (sec >= 20) stage = label.replace("正在", "仍在").replace("…", "") + "，比平时慢";
      if (sec >= 60) stage = "平台响应较慢，超过 60 秒会自动切备用通道";
      if (text) text.textContent = `${stage}（已等待 ${sec} 秒）`;
    }, 500);
    return () => clearInterval(timer);
  }

  // ---------- 案例生题 ----------
  const CASE_SAMPLE =
    "2026年夏季，上海遭遇连续强降雨，中心城区多处道路积水、地铁站进水；市区硬化路面比例超过80%，苏州河沿线低洼小区积水深达半米。市水务部门启动泵站抢排，并推进海绵城市改造，在公园和小区铺设透水铺装、增设雨水花园。";

  function renderCase(data) {
    const q = data.question || {};
    const v = data.validation || {};
    if (!data.ok) {
      const errs = (v.errors || []).map((e) => `<li>${esc(e)}</li>`).join("");
      els.caseResult.innerHTML =
        `<div class="card warn-card"><h3>生成未通过校验</h3>` +
        `<p>${esc(data.note || "")}</p>${errs ? `<ul>${errs}</ul>` : ""}</div>`;
      return;
    }
    const rows = (q.rubric || [])
      .map(
        (p) =>
          `<tr><td>${esc(p.dimension || "")}</td><td>${esc(String(p.weight || ""))}</td>` +
          `<td>${esc(p.statement || "")}</td><td>${esc((p.terms || []).join("、"))}</td></tr>`
      )
      .join("");
    els.caseResult.innerHTML =
      `<div class="card">` +
      `<div class="qmeta"><span class="qid">候选题</span><span>${esc(q.module || "")}</span>` +
      `<span>${esc(q.type || "")}</span><span>${esc(String(q.total_score || ""))} 分</span></div>` +
      `<h3>${esc(q.title || "")}</h3>` +
      `<p class="case-material">${esc(q.material || "")}</p>` +
      `<p><strong>设问：</strong>${esc(q.prompt || "")}</p>` +
      `<label class="field"><span>先自己写一遍（不写也可以直接看解析）</span>` +
      `<textarea id="caseAnswer" rows="5" placeholder="按要点分条写，例如：①…②…"></textarea></label>` +
      `<button id="caseDiagnose" class="primary-btn" type="button">诊断我的作答</button>` +
      `<div id="caseDiag" class="tool-result"></div>` +
      `<details class="reveal"><summary>展开评分细则（采分点）</summary>` +
      `<table class="rubric-table"><thead><tr><th>维度</th><th>权重</th><th>采分点</th><th>术语</th></tr></thead>` +
      `<tbody>${rows}</tbody></table></details>` +
      `<details class="reveal"><summary>展开参考答案</summary><p>${esc(q.reference_answer || "")}</p></details>` +
      `<div class="actions" style="margin-top:10px"><button id="caseAdopt" class="primary-btn" type="button">加入案例题库</button>` +
      `<span class="composer-hint" style="margin-left:8px">存到 questions_generated.json，不会混进真题库</span></div>` +
      `<p class="composer-hint">校验通过：维度均已登记、权重和 ${esc(String(v.weight_sum || ""))}、与题库不重复。` +
      `通道：${esc(data.channel === "fallback" ? "备用（主通道超时）" : "主通道")}。这是候选题，请核对后再采用。</p>` +
      `</div>`;

    const diagBtn = $("#caseDiagnose");
    const adoptBtn = $("#caseAdopt");
    if (adoptBtn) {
      adoptBtn.addEventListener("click", async () => {
        setBusy(adoptBtn, "入库中…", true);
        try {
          const res = await api("/api/case_adopt", { question: q });
          adoptBtn.textContent = `已入库 ${res.id}`;
          adoptBtn.disabled = true;
          toast(`已加入案例题库（共 ${res.generated} 道），真题库不变`, "ok");
        } catch (err) {
          toast(err.message || "入库失败", "error");
          setBusy(adoptBtn, "加入案例题库", false);
        }
      });
    }
    if (diagBtn) {
      diagBtn.addEventListener("click", async () => {
        const answer = ($("#caseAnswer").value || "").trim();
        if (!answer) {
          toast("先写一点你的作答，再点诊断。", "error");
          return;
        }
        setBusy(diagBtn, "诊断中…", true);
        try {
          const res = await api("/api/case_diagnose", { question: q, answer, student: state.student });
          const d = res.diagnosis || {};
          const items = (d.points || [])
            .map((p) => {
              const tag = p.status === "hit" ? "命中" : p.status === "partial" ? "部分" : "未答";
              return `<li><b>${esc(p.dimension)}</b>　${tag}　${(p.credit || 0).toFixed(2)}/${p.weight}　${esc(p.statement || "")}</li>`;
            })
            .join("");
          $("#caseDiag").innerHTML =
            `<div class="card"><h3>得分 ${(d.earned || 0).toFixed(2)} / ${d.total}　覆盖率 ${Math.round((d.coverage || 0) * 100)}%</h3>` +
            `<ul class="diag-list">${items}</ul>` +
            `${d.term_issues && d.term_issues.length ? `<p class="composer-hint">术语不达标 ${d.term_issues.length} 处，建议对照“评分细则”改写成学科表述。</p>` : ""}` +
            `<details class="reveal"><summary>展开参考答案</summary><p>${esc(res.model_answer || "")}</p></details></div>`;
        } catch (err) {
          toast(err.message || "诊断失败", "error");
        } finally {
          setBusy(diagBtn, "诊断我的作答", false);
        }
      });
    }
  }

  async function runCase() {
    const caseText = els.caseInput.value.trim();
    if (caseText.length < 12) {
      toast("案例太短，至少给一两句背景（时间、地点、发生了什么）。", "error");
      els.caseInput.focus();
      return;
    }
    setBusy(els.caseRun, "生成中…", true);
    const stopProgress = startProgress(els.caseResult, "正在按已登记的采分维度出题");
    try {
      const data = await api("/api/case", {
        case: caseText,
        total_score: Number(els.caseTotal.value) || 10,
      });
      stopProgress();
      renderCase(data);
      toast(data.ok ? "候选题已生成，请核对采分点" : "未通过校验，已拒绝", data.ok ? "ok" : "warn");
    } catch (err) {
      stopProgress();
      els.caseResult.innerHTML =
        `<div class="card warn-card"><h3>生成失败</h3><p>${esc(err.message || "")}</p></div>`;
      toast(err.message || "生成失败", "error");
    } finally {
      stopProgress();
      setBusy(els.caseRun, "生成候选题", false);
    }
  }

  if (els.caseRun) els.caseRun.addEventListener("click", runCase);
  if (els.caseSample) {
    els.caseSample.addEventListener("click", () => {
      els.caseInput.value = CASE_SAMPLE;
    });
  }

  if (els.bankRegion) els.bankRegion.addEventListener("change", renderBank);
  if (els.bankKind) els.bankKind.addEventListener("change", renderBank);
  if (els.bankSearch) els.bankSearch.addEventListener("input", renderBank);
  if (els.bankReset) {
    els.bankReset.addEventListener("click", () => {
      els.bankRegion.value = "";
      els.bankKind.value = "";
      if (els.bankOrigin) els.bankOrigin.value = "";
      els.bankSearch.value = "";
      renderBank();
    });
  }

  // ---------- 诊断后追问 ----------
  function appendTurn(role, content) {
    if (!els.followupLog) return;
    const p = document.createElement("p");
    p.className = "turn " + (role === "user" ? "mine" : "ai");
    p.innerHTML = `<b>${role === "user" ? "我" : "老师"}</b>：${esc(content)}`;
    els.followupLog.appendChild(p);
    els.followupLog.scrollTop = els.followupLog.scrollHeight;
  }

  function setupFollowup() {
    if (!els.followup) return;
    state.followupTurns = [];
    els.followup.classList.remove("hidden");
    els.followupLog.innerHTML =
      `<p class="composer-hint">可以问「这一段为什么没得分」「我的说法算不算术语」之类。</p>`;
  }

  if (els.followupForm) {
    els.followupForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      const message = (els.followupInput.value || "").trim();
      const qid = state.current && state.current.id;
      if (!message || !qid) return;
      els.followupInput.value = "";
      appendTurn("user", message);
      state.followupTurns.push({ role: "user", content: message });
      const btn = els.followupForm.querySelector("button");
      setBusy(btn, "…", true);
      try {
        const res = await api("/api/followup", {
          qid,
          message,
          student: state.student,
          history: state.followupTurns.slice(0, -1),
        });
        appendTurn("assistant", res.reply);
        state.followupTurns.push({ role: "assistant", content: res.reply });
      } catch (err) {
        toast(err.message || "对话失败", "error");
      } finally {
        setBusy(btn, "发送", false);
      }
    });
  }

  // 手机上通过 http:// 局域网访问时拿不到摄像头（需要 HTTPS），
  // 所以把「拍摄」换成提示：用「上传图片」一样能调起系统相机。
  if (!window.isSecureContext) {
    const camBtn = document.getElementById("pdCamera");
    if (camBtn) {
      camBtn.textContent = "拍照（用上传图片）";
      camBtn.addEventListener("click", (event) => {
        event.preventDefault();
        event.stopImmediatePropagation();
        const fileInput = document.getElementById("pdFile");
        if (fileInput) fileInput.click();
      }, true);
    }
  }

  boot();

  window.addEventListener("hashchange", () => {
    const name = (location.hash || "").replace("#", "");
    if (name && els.views[name]) showView(name);
  });
})();
