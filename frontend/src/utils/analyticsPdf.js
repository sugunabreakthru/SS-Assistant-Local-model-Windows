// Pure-JS multi-page PDF 1.4 generator for Sakthi Sugars Analytics reports.
// Zero external dependencies; uses standard Type1 Helvetica / Helvetica-Bold fonts
// and pure printable ASCII streams so xref byte offsets are always exact.

const PAGE_W = 595.28; // A4 Portrait width (pt)
const PAGE_H = 841.89; // A4 Portrait height (pt)
const MARGIN_X = 36;
const MARGIN_TOP = 38;
const MARGIN_BOTTOM = 42;
const CONTENT_W = PAGE_W - MARGIN_X * 2;

function toPdfAscii(input) {
  return String(input ?? "")
    .replace(/[\u2013\u2014]/g, "-")
    .replace(/\u20B9/g, "Rs.")
    .replace(/\u25B2/g, "+")
    .replace(/\u25BC/g, "-")
    .replace(/\u2022/g, "|")
    .replace(/[\u2018\u2019]/g, "'")
    .replace(/[\u201C\u201D]/g, '"')
    .replace(/[^\x20-\x7E]/g, " ");
}

function pdfStr(input) {
  return `(${toPdfAscii(input)
    .replace(/\\/g, "\\\\")
    .replace(/\(/g, "\\(")
    .replace(/\)/g, "\\)")})`;
}

function fmtNum(val, decimals = 0) {
  const n = Number(val);
  if (!Number.isFinite(n)) return "0";
  return n.toLocaleString("en-IN", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

function measureTextWidth(text, fontSize, bold = false) {
  const s = toPdfAscii(text);
  let units = 0;
  for (let i = 0; i < s.length; i++) {
    const ch = s[i];
    if ("iIl1.,|!':; ".includes(ch)) units += 0.29;
    else if ("mwMW@%".includes(ch)) units += 0.83;
    else if (ch >= "0" && ch <= "9") units += 0.56;
    else if (ch >= "A" && ch <= "Z") units += 0.67;
    else units += 0.51;
  }
  return units * fontSize * (bold ? 1.05 : 1.0);
}

function fitText(text, maxWidth, fontSize, bold = false) {
  const clean = toPdfAscii(text).trim();
  if (!clean) return "";
  if (measureTextWidth(clean, fontSize, bold) <= maxWidth) return clean;
  let cut = clean;
  while (cut.length > 1 && measureTextWidth(`${cut}...`, fontSize, bold) > maxWidth) {
    cut = cut.slice(0, -1);
  }
  return `${cut}...`;
}

function wrapText(text, maxWidth, fontSize, bold = false) {
  const words = toPdfAscii(text).split(/\s+/).filter(Boolean);
  if (!words.length) return [""];
  const lines = [];
  let current = "";
  for (const word of words) {
    const candidate = current ? `${current} ${word}` : word;
    if (!current || measureTextWidth(candidate, fontSize, bold) <= maxWidth) {
      current = candidate;
    } else {
      lines.push(current);
      current = fitText(word, maxWidth, fontSize, bold);
    }
  }
  if (current) lines.push(current);
  return lines;
}

class PdfDocBuilder {
  constructor() {
    this.pages = [];
    this.cmds = [];
    this.y = PAGE_H - MARGIN_TOP;
    this.newPage();
  }

  newPage() {
    if (this.cmds.length) {
      this.pages.push(this.cmds);
    }
    this.cmds = [];
    this.y = PAGE_H - MARGIN_TOP;
  }

  ensureSpace(heightNeeded) {
    if (this.y - heightNeeded < MARGIN_BOTTOM) {
      this.newPage();
      return true;
    }
    return false;
  }

  rectFill(x, yTop, w, h, rgb) {
    const [r, g, b] = rgb;
    this.cmds.push(
      `${r.toFixed(3)} ${g.toFixed(3)} ${b.toFixed(3)} rg`,
      `${x.toFixed(2)} ${(yTop - h).toFixed(2)} ${w.toFixed(2)} ${h.toFixed(2)} re f`
    );
  }

  rectStroke(x, yTop, w, h, rgb, lineWidth = 0.75) {
    const [r, g, b] = rgb;
    this.cmds.push(
      `${lineWidth.toFixed(2)} w`,
      `${r.toFixed(3)} ${g.toFixed(3)} ${b.toFixed(3)} RG`,
      `${x.toFixed(2)} ${(yTop - h).toFixed(2)} ${w.toFixed(2)} ${h.toFixed(2)} re S`
    );
  }

  line(x1, y1, x2, y2, rgb, lineWidth = 0.6) {
    const [r, g, b] = rgb;
    this.cmds.push(
      `${lineWidth.toFixed(2)} w`,
      `${r.toFixed(3)} ${g.toFixed(3)} ${b.toFixed(3)} RG`,
      `${x1.toFixed(2)} ${y1.toFixed(2)} m ${x2.toFixed(2)} ${y2.toFixed(2)} l S`
    );
  }

  text(txt, x, yBaseline, { size = 9.5, bold = false, color = [0.06, 0.09, 0.16], align = "left", boxW = 0 } = {}) {
    const safe = toPdfAscii(txt);
    const fontRef = bold ? "/F2" : "/F1";
    const [r, g, b] = color;
    let drawX = x;
    if (align === "right" && boxW > 0) {
      drawX = x + boxW - measureTextWidth(safe, size, bold);
    } else if (align === "center" && boxW > 0) {
      drawX = x + (boxW - measureTextWidth(safe, size, bold)) / 2;
    }
    this.cmds.push(
      "BT",
      `${fontRef} ${size.toFixed(2)} Tf`,
      `${r.toFixed(3)} ${g.toFixed(3)} ${b.toFixed(3)} rg`,
      `1 0 0 1 ${drawX.toFixed(2)} ${yBaseline.toFixed(2)} Tm`,
      `${pdfStr(safe)} Tj`,
      "ET"
    );
  }

  sectionTitle(title, subtitle = "") {
    this.ensureSpace(44);
    this.y -= 6;
    this.rectFill(MARGIN_X, this.y, 3.5, 13, [0.941, 0.353, 0.133]); // #f05a22 accent bar
    this.text(title, MARGIN_X + 9, this.y - 10.5, {
      size: 11,
      bold: true,
      color: [0.059, 0.09, 0.165],
    });
    if (subtitle) {
      this.text(subtitle, MARGIN_X + 10, this.y - 10.5, {
        size: 8.5,
        bold: false,
        color: [0.39, 0.45, 0.55],
        align: "right",
        boxW: CONTENT_W - 12,
      });
    }
    this.y -= 18;
  }

  table(columns, rows) {
    const headerH = 20;
    const rowH = 17;
    const padX = 5;

    const drawHeader = () => {
      this.rectFill(MARGIN_X, this.y, CONTENT_W, headerH, [0.945, 0.961, 0.976]);
      this.rectStroke(MARGIN_X, this.y, CONTENT_W, headerH, [0.82, 0.85, 0.9], 0.6);
      let cx = MARGIN_X;
      for (const col of columns) {
        const label = fitText(col.label, col.w - padX * 2, 8.2, true);
        this.text(label, cx + padX, this.y - 13, {
          size: 8.2,
          bold: true,
          color: [0.2, 0.25, 0.33],
          align: col.align || "left",
          boxW: col.w - padX * 2,
        });
        cx += col.w;
      }
      this.y -= headerH;
    };

    this.ensureSpace(headerH + rowH);
    drawHeader();

    rows.forEach((row, idx) => {
      if (this.y - rowH < MARGIN_BOTTOM) {
        this.newPage();
        drawHeader();
      }
      if (idx % 2 === 1) {
        this.rectFill(MARGIN_X, this.y, CONTENT_W, rowH, [0.985, 0.99, 0.996]);
      }
      this.line(MARGIN_X, this.y - rowH, MARGIN_X + CONTENT_W, this.y - rowH, [0.89, 0.91, 0.94], 0.45);
      let cx = MARGIN_X;
      columns.forEach((col, ci) => {
        const val = row[ci] ?? "";
        const txt = fitText(val, col.w - padX * 2, 8.3, Boolean(col.bold));
        this.text(txt, cx + padX, this.y - 12, {
          size: 8.3,
          bold: Boolean(col.bold),
          color: [0.1, 0.14, 0.22],
          align: col.align || "left",
          boxW: col.w - padX * 2,
        });
        cx += col.w;
      });
      this.y -= rowH;
    });

    this.y -= 10;
  }

  toPdfUint8Array(footerPrefix = "Sakthi Sugars Performance Analytics") {
    this.pages.push(this.cmds);
    const totalPages = this.pages.length;

    // Add page footers after knowing total page count
    this.pages.forEach((pageCmds, idx) => {
      const saved = this.cmds;
      this.cmds = pageCmds;
      this.line(MARGIN_X, MARGIN_BOTTOM - 10, MARGIN_X + CONTENT_W, MARGIN_BOTTOM - 10, [0.84, 0.87, 0.91], 0.5);
      this.text(footerPrefix, MARGIN_X, MARGIN_BOTTOM - 22, {
        size: 8,
        color: [0.42, 0.48, 0.57],
      });
      this.text(`Page ${idx + 1} of ${totalPages}`, MARGIN_X, MARGIN_BOTTOM - 22, {
        size: 8,
        color: [0.42, 0.48, 0.57],
        align: "right",
        boxW: CONTENT_W,
      });
      this.cmds = saved;
    });

    // Assemble PDF objects cleanly in strict ASCII
    const objects = [];
    const pageObjIds = [];

    // 1: Catalog, 2: Pages, 3: Helvetica, 4: Helvetica-Bold
    objects.push("1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n");
    objects.push(""); // placeholder for object 2
    objects.push("3 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n");
    objects.push("4 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>\nendobj\n");

    let nextId = 5;
    for (const pageCmds of this.pages) {
      const streamBody = pageCmds.join("\n") + "\n";
      const contentId = nextId++;
      const pageId = nextId++;
      objects.push(
        `${contentId} 0 obj\n<< /Length ${streamBody.length} >>\nstream\n${streamBody}endstream\nendobj\n`
      );
      objects.push(
        `${pageId} 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${PAGE_W.toFixed(2)} ${PAGE_H.toFixed(2)}] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents ${contentId} 0 R >>\nendobj\n`
      );
      pageObjIds.push(pageId);
    }

    objects[1] = `2 0 obj\n<< /Type /Pages /Kids [${pageObjIds.map((id) => `${id} 0 R`).join(" ")}] /Count ${pageObjIds.length} >>\nendobj\n`;

    let pdf = "%PDF-1.4\n";
    const offsets = [0];
    for (const objStr of objects) {
      offsets.push(pdf.length);
      pdf += objStr;
    }

    const xrefStart = pdf.length;
    pdf += `xref\n0 ${objects.length + 1}\n`;
    pdf += "0000000000 65535 f \n";
    for (let i = 1; i <= objects.length; i++) {
      pdf += `${String(offsets[i]).padStart(10, "0")} 00000 n \n`;
    }
    pdf += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${xrefStart}\n%%EOF\n`;

    const bytes = new Uint8Array(pdf.length);
    for (let i = 0; i < pdf.length; i++) {
      bytes[i] = pdf.charCodeAt(i) & 0x7f;
    }
    return bytes;
  }
}

export function buildAnalyticsPdfBlob(data, options = {}) {
  const {
    trendGranularity = "monthly",
    trendMetric = "crushed",
    supportMode = "financing",
    filters = {},
  } = options;

  const doc = new PdfDocBuilder();
  const f = data?.filters || {};
  const isFy = f.calendar_mode === "fy" || filters.calendar_mode === "fy";
  const seasonLbl = f.season_label || filters.year || filters.season || "";
  const unitLbl = f.unit_label || "All Units";
  const divLbl = f.division && f.division !== "ALL" ? f.division : "All Divisions";
  const cycleLbl = isFy ? "Financial Year (Apr-Mar)" : "Season (Oct-Sep)";
  const quarterLbl = f.period_label || "All";
  const periodLbl = f.active_period_label || (isFy ? "Full FY" : "Full Season");

  // Top Header Banner
  const bannerH = 56;
  doc.rectFill(MARGIN_X, doc.y, CONTENT_W, bannerH, [0.075, 0.114, 0.2]);
  doc.rectFill(MARGIN_X, doc.y, CONTENT_W, 3.5, [0.941, 0.353, 0.133]);
  doc.text("SAKTHI SUGARS - PERFORMANCE ANALYTICS REPORT", MARGIN_X + 14, doc.y - 22, {
    size: 13.5,
    bold: true,
    color: [1, 1, 1],
  });
  doc.text(
    `${cycleLbl}: ${seasonLbl}  |  Quarter: ${quarterLbl}  |  Unit: ${unitLbl}  |  Division: ${divLbl}  |  Window: ${periodLbl}`,
    MARGIN_X + 14,
    doc.y - 38,
    { size: 8.1, color: [0.8, 0.85, 0.92] }
  );
  const generatedStr = `Generated ${new Date().toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}`;
  doc.text(generatedStr, MARGIN_X + 14, doc.y - 49, {
    size: 7.8,
    color: [0.64, 0.72, 0.82],
  });
  doc.y -= bannerH + 14;

  // Executive KPI Summary Pair (Season / FY Progress & Target Achievement)
  const sp = data?.season_progress || {};
  const ta = data?.target_achievement || {};
  const boxGap = 12;
  const boxW = (CONTENT_W - boxGap) / 2;
  const boxH = 58;

  doc.ensureSpace(boxH + 12);
  // Left Box: Season / FY Progress
  doc.rectFill(MARGIN_X, doc.y, boxW, boxH, [0.976, 0.984, 0.996]);
  doc.rectStroke(MARGIN_X, doc.y, boxW, boxH, [0.941, 0.353, 0.133], 1);
  doc.text(isFy ? "FINANCIAL YEAR PROGRESS" : "SEASON PROGRESS", MARGIN_X + 12, doc.y - 15, {
    size: 8.3,
    bold: true,
    color: [0.39, 0.45, 0.55],
  });
  doc.text(`${sp.elapsed_days || 0} / ${sp.total_days || 365} Days (${sp.progress_pct ?? 0}%)`, MARGIN_X + 12, doc.y - 33, {
    size: 13,
    bold: true,
    color: [0.06, 0.09, 0.16],
  });
  if (sp.subtitle) {
    doc.text(fitText(sp.subtitle, boxW - 24, 8.2), MARGIN_X + 12, doc.y - 47, {
      size: 8.2,
      color: [0.39, 0.45, 0.55],
    });
  }

  // Right Box: Target Achievement
  const rx = MARGIN_X + boxW + boxGap;
  doc.rectFill(rx, doc.y, boxW, boxH, [0.976, 0.984, 0.996]);
  doc.rectStroke(rx, doc.y, boxW, boxH, [0.82, 0.86, 0.91], 0.8);
  doc.text(fitText(`TARGET ACHIEVEMENT (${quarterLbl})`, boxW - 24, 8.3, true), rx + 12, doc.y - 15, {
    size: 8.3,
    bold: true,
    color: [0.39, 0.45, 0.55],
  });
  doc.text(`${Number(ta.achievement_pct || 0).toFixed(1)}%`, rx + 12, doc.y - 33, {
    size: 14,
    bold: true,
    color: [0.06, 0.09, 0.16],
  });
  const taDetail =
    ta.target_acres > 0
      ? `${fmtNum(ta.actual_acres, 0)} / ${fmtNum(ta.target_acres, 0)} Acres`
      : "";
  const taDelta =
    ta.delta_pct != null
      ? `  (${ta.delta_pct >= 0 ? "+" : ""}${Number(ta.delta_pct).toFixed(1)}% vs ${ta.prev_season_label})`
      : "";
  if (taDetail || taDelta) {
    doc.text(fitText(`${taDetail}${taDelta}`, boxW - 24, 8.2), rx + 12, doc.y - 47, {
      size: 8.2,
      color: [0.39, 0.45, 0.55],
    });
  }
  doc.y -= boxH + 14;

  // Quarter-wise Progress & Target Breakdown
  const quarterStats = sp.quarters || [];
  if (quarterStats.length) {
    doc.sectionTitle(
      isFy ? "Quarterly Financial Year Breakdown" : "Quarterly Season Breakdown",
      cycleLbl
    );
    doc.table(
      [
        { label: "Quarter", w: 68, bold: true },
        { label: "Months", w: 95 },
        { label: "Target (Acres)", w: 95, align: "right" },
        { label: "Registered (Acres)", w: 100, align: "right" },
        { label: "Achieved", w: 72, align: "right", bold: true },
        { label: "Crushed (MT)", w: 93.28, align: "right", bold: true },
      ],
      quarterStats.map((q) => [
        q.label,
        q.short,
        fmtNum(q.target_acres, 0),
        fmtNum(q.actual_acres, 0),
        `${Number(q.achievement_pct || 0).toFixed(1)}%`,
        fmtNum(q.crushed_mt, 0),
      ])
    );
  }

  // Key Insights
  const insights = data?.key_insights || [];
  if (insights.length) {
    doc.sectionTitle("Key Insights", `${insights.length} Highlights`);
    insights.forEach((ins) => {
      const prefix = ins.type === "up" ? "[+]" : ins.type === "down" ? "[-]" : "[i]";
      const fullLine = `${prefix} ${ins.headline}: ${ins.detail || ""}`;
      const wrapped = wrapText(fullLine, CONTENT_W - 14, 8.6);
      const blockH = wrapped.length * 12 + 4;
      doc.ensureSpace(blockH);
      wrapped.forEach((ln, li) => {
        doc.text(ln, MARGIN_X + 8, doc.y - 10, {
          size: 8.6,
          bold: li === 0,
          color: [0.15, 0.2, 0.3],
        });
        doc.y -= 12;
      });
      doc.y -= 2;
    });
    doc.y -= 6;
  }

  // Target vs Actual
  const tvaRows = data?.target_vs_actual?.rows || [];
  if (tvaRows.length) {
    doc.sectionTitle("Target vs Actual", `${data?.target_vs_actual?.season_label || seasonLbl} (Acres)`);
    doc.table(
      [
        { label: "Metric", w: 223.28, bold: true },
        { label: "Actual (Acres)", w: 105, align: "right" },
        { label: "Target (Acres)", w: 105, align: "right" },
        { label: "Achieved", w: 90, align: "right", bold: true },
      ],
      tvaRows.map((r) => [
        r.metric,
        fmtNum(r.actual, 0),
        fmtNum(r.target, 0),
        `${Number(r.achievement_pct || 0).toFixed(1)}%`,
      ])
    );
  }

  // Cane Conversion Funnel
  const funnelStages = data?.conversion_funnel?.stages || [];
  if (funnelStages.length) {
    doc.sectionTitle(
      "Cane Conversion Funnel",
      `${data?.conversion_funnel?.overall_crushed_vs_registered_pct ?? 0}% Crushed`
    );
    doc.table(
      [
        { label: "Conversion Stage", w: 155, bold: true },
        { label: "Area (Acres)", w: 105, align: "right", bold: true },
        { label: "Step Conv.", w: 80, align: "right" },
        { label: "Stage Detail", w: 183.28 },
      ],
      funnelStages.map((s) => [
        s.label,
        `${fmtNum(s.value, 0)} Acres`,
        s.conversion_pct != null ? `${s.conversion_pct}%` : "Base",
        s.sub_detail || "",
      ])
    );
  }

  // Unit / Division Performance
  const divPerf = data?.division_performance || {};
  const isUnitMode = divPerf.mode === "unit";
  const allRows = divPerf.all_divisions || [];
  const bottomRows = divPerf.bottom_5 || [];
  if (allRows.length) {
    const showLimit = 40;
    const rowsToPrint = isUnitMode ? (divPerf.top_3 || allRows.slice(0, 3)) : allRows.slice(0, showLimit);
    const perfColumns = [
      { label: "#", w: 28, align: "center" },
      { label: isUnitMode ? "Code" : "Unit", w: 48 },
      { label: isUnitMode ? "Unit Name" : "Division", w: 149.28, bold: true },
      { label: "Reg. (Acres)", w: 72, align: "right" },
      { label: "Farmers", w: 58, align: "right" },
      { label: "Crushed (MT)", w: 92, align: "right", bold: true },
      { label: "Yield (T/Acre)", w: 76, align: "right" },
    ];
    const mapPerfRow = (d) => [
      d.rank,
      d.unit_code,
      d.division,
      fmtNum(d.registered_area, 0),
      fmtNum(d.farmers, 0),
      fmtNum(d.cane_crushed_mt, 0),
      Number(d.yield_ta || 0).toFixed(1),
    ];
    doc.sectionTitle(
      isUnitMode ? "Unit Performance - Top 3" : "Division Performance",
      isUnitMode
        ? `${rowsToPrint.length} Units`
        : `${allRows.length} Total${allRows.length > showLimit ? ` (Showing Top ${showLimit})` : ""}`
    );
    doc.table(perfColumns, rowsToPrint.map(mapPerfRow));

    if (!isUnitMode && bottomRows.length > 0 && allRows.length > 5) {
      doc.sectionTitle("Division Performance - Bottom 5 Least Performing", "Ranked Lowest First");
      doc.table(perfColumns, bottomRows.map(mapPerfRow));
    }
  }

  // Balance Area / Disposal Type
  const dispItems = data?.balance_disposal?.items || [];
  if (dispItems.length) {
    doc.sectionTitle(
      "Balance Area / Disposal Type",
      `Total ${fmtNum(data?.balance_disposal?.total_acres || 0, 0)} Acres`
    );
    doc.table(
      [
        { label: "Disposal / Area Status", w: 263.28, bold: true },
        { label: "Area (Acres)", w: 145, align: "right", bold: true },
        { label: "Share %", w: 115, align: "right" },
      ],
      dispItems.map((it) => [it.name, `${fmtNum(it.acres, 0)} Acres`, `${it.pct}%`])
    );
  }

  // Season Performance Comparison
  const compSeasons = data?.season_comparison?.seasons || [];
  const compMetrics = data?.season_comparison?.metrics || [];
  if (compMetrics.length && compSeasons.length) {
    const fixedFirst = 213.28;
    const seasonColW = (CONTENT_W - fixedFirst) / compSeasons.length;
    doc.sectionTitle("Season Performance Comparison");
    doc.table(
      [
        { label: "Metric", w: fixedFirst, bold: true },
        ...compSeasons.map((s) => ({ label: s.label, w: seasonColW, align: "right" })),
      ],
      compMetrics.map((m) => {
        const dec = m.decimals || 0;
        return [
          m.metric,
          ...(m.values || []).map((v) => fmtNum(v, dec)),
        ];
      })
    );
  }

  // Variety Performance
  const varietyRows = data?.variety_performance?.rows || [];
  if (varietyRows.length) {
    doc.sectionTitle(
      "Variety Performance",
      `${data?.variety_performance?.total_varieties || varietyRows.length} Varieties`
    );
    doc.table(
      [
        { label: "Variety", w: 148.28, bold: true },
        { label: "Area (Acres)", w: 105, align: "right" },
        { label: "Crushed (MT)", w: 110, align: "right", bold: true },
        { label: "Yield (T/Acre)", w: 85, align: "right" },
        { label: "Share", w: 75, align: "right" },
      ],
      varietyRows.map((v) => [
        v.variety,
        fmtNum(v.area_acres, 0),
        v.crushed_mt > 0 ? fmtNum(v.crushed_mt, 0) : "-",
        v.yield_ta > 0 ? v.yield_ta.toFixed(1) : "-",
        `${Number(v.share_pct || 0).toFixed(1)}%`,
      ])
    );
  }

  // Crop Loan & Support / Ops Spend Overview
  const isFin = supportMode === "financing";
  const supportBlock = isFin
    ? data?.support_overview?.financing
    : data?.support_overview?.ops_spend;
  const supportItems = supportBlock?.items || [];
  if (supportItems.length) {
    doc.sectionTitle(
      isFin ? "Crop Loan & Support Overview" : "Operational Spend Overview",
      isFin
        ? `Total ${fmtNum(supportBlock.total_acres || 0, 0)} Acres`
        : `Total Rs. ${Number(supportBlock.total_cr || 0).toFixed(1)} Cr`
    );
    doc.table(
      [
        { label: "Category", w: 263.28, bold: true },
        { label: isFin ? "Area (Acres)" : "Spend (Rs. Cr)", w: 145, align: "right", bold: true },
        { label: "Share %", w: 115, align: "right" },
      ],
      supportItems.map((it) => [
        it.name,
        isFin
          ? `${fmtNum(it.acres, 0)} Acres`
          : `Rs. ${Number(it.amount_cr || 0).toFixed(2)} Cr`,
        `${it.pct}%`,
      ])
    );
  }

  // Cane Crushing Trend Table (Active Metric & Granularity)
  const trendPoints = getTrendPoints(data?.crushing_trend, trendMetric, trendGranularity);
  if (trendPoints.length) {
    const metricLabelMap = {
      crushed: "Cane Crushed (MT)",
      supply: "Cane Supply (MT)",
      recovery: "Sugar Recovery (%)",
      yield: "Plot Yield (T/Acre)",
    };
    const metricTitle = metricLabelMap[trendMetric] || "Cane Crushed (MT)";
    doc.sectionTitle(
      "Cane Crushing Trend",
      `${trendGranularity.charAt(0).toUpperCase() + trendGranularity.slice(1)} | ${metricTitle}`
    );
    doc.table(
      [
        { label: "Period", w: 273.28, bold: true },
        { label: metricTitle, w: 250, align: "right", bold: true },
      ],
      trendPoints.map((pt) => {
        let valStr = "-";
        if (trendMetric === "recovery") {
          valStr = pt.recovery_pct != null ? `${Number(pt.recovery_pct).toFixed(2)}%` : "-";
        } else if (trendMetric === "yield") {
          valStr = pt.yield_ta != null ? `${Number(pt.yield_ta).toFixed(1)} T/Acre` : "-";
        } else if (trendMetric === "supply") {
          valStr = `${fmtNum(pt.supply_mt || 0, 0)} MT`;
        } else {
          valStr = `${fmtNum(pt.crushed_mt || 0, 0)} MT`;
        }
        return [pt.full_label || pt.label, valStr];
      })
    );
  }

  const bytes = doc.toPdfUint8Array(
    `Sakthi Sugars Performance Analytics | Season ${seasonLbl} | ${unitLbl}`
  );
  return new Blob([bytes], { type: "application/pdf" });
}

/**
 * Return the active trend points for a given metric and granularity.
 * For Monthly/Weekly views, aligns all metrics to the active crushing (weighment) span
 * when weighments exist, falling back to metric-specific active bounds otherwise.
 */
export function getTrendPoints(ct, metric, granularity) {
  if (!ct) return [];
  if (metric === "recovery") {
    if (granularity !== "yearly") return [];
    const recPts = (ct.yearly || []).filter((p) => p.recovery_pct != null);
    return recPts.length ? recPts : ct.recovery_annual || [];
  }
  const raw = ct[granularity] || [];
  if (!raw.length) return [];
  const isActive = (pt) => {
    if (metric === "supply") return Number(pt?.supply_mt || 0) > 0;
    if (metric === "yield") return pt?.yield_ta != null && Number(pt.yield_ta) > 0;
    return Number(pt?.crushed_mt || 0) > 0;
  };
  if (granularity === "yearly") {
    return raw.filter(isActive);
  }
  const hasWeighment = raw.some((pt) => Number(pt?.crushed_mt || 0) > 0);
  const inBounds = hasWeighment ? (pt) => Number(pt?.crushed_mt || 0) > 0 : isActive;
  const firstIdx = raw.findIndex(inBounds);
  if (firstIdx === -1) return [];
  let lastIdx = raw.length - 1;
  while (lastIdx >= firstIdx && !inBounds(raw[lastIdx])) {
    lastIdx -= 1;
  }
  const sliced = raw.slice(firstIdx, lastIdx + 1);
  return sliced.some(isActive) ? sliced : [];
}

export function downloadAnalyticsPdf(data, options = {}) {
  const blob = buildAnalyticsPdfBlob(data, options);
  const f = data?.filters || {};
  const seasonTag = f.season || options?.filters?.season || "season";
  const unitTag = f.unit || options?.filters?.unit || "ALL";
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `sakthi_performance_analytics_season_${seasonTag}_${unitTag}.pdf`;
  a.click();
  URL.revokeObjectURL(url);
}
