// Pure-JS multi-page PDF 1.4 & CSV generator for Sakthi Sugars Executive Dashboard reports.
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
    this.ensureSpace(40);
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

  toPdfUint8Array(footerPrefix = "Sakthi Sugars Dashboard") {
    this.pages.push(this.cmds);
    const totalPages = this.pages.length;

    // Add page footers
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

/**
 * Builds the PDF Blob for the active Executive Dashboard report.
 */
export function buildDashboardPdfBlob(reportData, options = {}) {
  const doc = new PdfDocBuilder();
  const f = reportData?.filters || {};
  const reportTitle = reportData?.report_title || "Executive Dashboard Report";
  const unitLbl = options?.unitLabel || f.unit || "All Units";
  const divLbl = f.division === "ALL" ? "All Divisions" : f.division || "All Divisions";
  const startLbl = `${options?.startMonthLabel || f.start_month || 1} ${f.start_year || ""}`.trim();
  const endLbl = `${options?.endMonthLabel || f.end_month || 12} ${f.end_year || ""}`.trim();
  const periodLbl = `${startLbl} – ${endLbl}`;

  // 1. Top Header Banner
  const bannerH = 56;
  doc.rectFill(MARGIN_X, doc.y, CONTENT_W, bannerH, [0.075, 0.114, 0.2]); // Deep navy
  doc.rectFill(MARGIN_X, doc.y, CONTENT_W, 3.5, [0.941, 0.353, 0.133]);  // Orange accent
  doc.text("SAKTHI SUGARS LIMITED — EXECUTIVE DASHBOARD", MARGIN_X + 14, doc.y - 22, {
    size: 13,
    bold: true,
    color: [1, 1, 1],
  });
  doc.text(
    `Report: ${reportTitle}  |  Unit: ${unitLbl}  |  Division: ${divLbl}  |  Period: ${periodLbl}`,
    MARGIN_X + 14,
    doc.y - 38,
    { size: 8.4, color: [0.8, 0.85, 0.92] }
  );
  const genStr = `Generated: ${new Date().toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" })}`;
  doc.text(genStr, MARGIN_X + 14, doc.y - 49, {
    size: 7.8,
    color: [0.64, 0.72, 0.82],
  });
  doc.y -= bannerH + 14;

  // 2. Executive KPIs (4 Cards in a 2x2 grid)
  const kpis =
    reportData.report_type === "cane_harvest"
      ? reportData.harvest_kpis || reportData.executive_kpis || []
      : reportData.executive_kpis || [];

  if (kpis.length > 0) {
    doc.sectionTitle("Executive Performance Indicators", "Operational highlights for selected period");

    const cardGap = 10;
    const cardW = (CONTENT_W - cardGap) / 2;
    const cardH = 50;
    const accentColors = [
      [0.859, 0.153, 0.467], // Pink (#db2777)
      [0.086, 0.639, 0.29],  // Green (#16a34a)
      [0.145, 0.388, 0.922], // Blue (#2563eb)
      [0.576, 0.2, 0.918],   // Purple (#9333ea)
    ];

    const top4 = kpis.slice(0, 4);
    for (let i = 0; i < top4.length; i += 2) {
      doc.ensureSpace(cardH + 10);
      const rowY = doc.y;

      // Card Left
      const kLeft = top4[i];
      const colLeft = accentColors[i % accentColors.length];
      doc.rectFill(MARGIN_X, rowY, cardW, cardH, [0.976, 0.984, 0.996]);
      doc.rectStroke(MARGIN_X, rowY, cardW, cardH, [0.88, 0.91, 0.94], 0.7);
      doc.rectFill(MARGIN_X, rowY, cardW, 2.5, colLeft); // Accent line top
      doc.text((kLeft.title || kLeft.label || "").toUpperCase(), MARGIN_X + 10, rowY - 14, {
        size: 7.8,
        bold: true,
        color: [0.39, 0.45, 0.55],
      });
      const valStrL = `${fmtNum(kLeft.value, kLeft.is_integer ? 0 : 2)} ${kLeft.unit || ""}`.trim();
      doc.text(valStrL, MARGIN_X + 10, rowY - 30, {
        size: 13,
        bold: true,
        color: [0.06, 0.09, 0.16],
      });
      if (kLeft.subtitle || kLeft.change) {
        const subL = fitText(kLeft.subtitle || kLeft.change || "", cardW - 20, 7.5);
        doc.text(subL, MARGIN_X + 10, rowY - 42, {
          size: 7.5,
          color: [0.45, 0.5, 0.6],
        });
      }

      // Card Right (if present)
      if (i + 1 < top4.length) {
        const kRight = top4[i + 1];
        const rx = MARGIN_X + cardW + cardGap;
        const colRight = accentColors[(i + 1) % accentColors.length];
        doc.rectFill(rx, rowY, cardW, cardH, [0.976, 0.984, 0.996]);
        doc.rectStroke(rx, rowY, cardW, cardH, [0.88, 0.91, 0.94], 0.7);
        doc.rectFill(rx, rowY, cardW, 2.5, colRight);
        doc.text((kRight.title || kRight.label || "").toUpperCase(), rx + 10, rowY - 14, {
          size: 7.8,
          bold: true,
          color: [0.39, 0.45, 0.55],
        });
        const valStrR = `${fmtNum(kRight.value, kRight.is_integer ? 0 : 2)} ${kRight.unit || ""}`.trim();
        doc.text(valStrR, rx + 10, rowY - 30, {
          size: 13,
          bold: true,
          color: [0.06, 0.09, 0.16],
        });
        if (kRight.subtitle || kRight.change) {
          const subR = fitText(kRight.subtitle || kRight.change || "", cardW - 20, 7.5);
          doc.text(subR, rx + 10, rowY - 42, {
            size: 7.5,
            color: [0.45, 0.5, 0.6],
          });
        }
      }

      doc.y -= cardH + 8;
    }
    doc.y -= 6;
  }

  // 3. Trend Highlights Summary Table (Crushing & Closing Balance)
  const execCharts = reportData.executive_charts;
  if (execCharts?.crushing?.points?.length > 0 || execCharts?.closing_balance?.points?.length > 0) {
    const crushPts = execCharts?.crushing?.points || [];
    const closePts = execCharts?.closing_balance?.points || [];

    // Map by label
    const ptLabels = [];
    const crushMap = {};
    const closeMap = {};
    for (const p of crushPts) {
      const lbl = p.label || p.period;
      if (lbl && !ptLabels.includes(lbl)) ptLabels.push(lbl);
      crushMap[lbl] = p.value;
    }
    for (const p of closePts) {
      const lbl = p.label || p.period;
      if (lbl && !ptLabels.includes(lbl)) ptLabels.push(lbl);
      closeMap[lbl] = p.value;
    }

    if (ptLabels.length > 0) {
      doc.sectionTitle("Monthly Trend Highlights", "Crushing Volume & Closing Balance Extent");
      doc.table(
        [
          { label: "Reporting Month", w: 173.28, bold: true },
          { label: "Cane Crushed (Tonnes)", w: 175, align: "right", bold: true },
          { label: "Closing Balance Area (Acres)", w: 175, align: "right" },
        ],
        ptLabels.slice(-12).map((lbl) => [
          lbl,
          crushMap[lbl] != null ? `${fmtNum(crushMap[lbl], 0)} MT` : "—",
          closeMap[lbl] != null ? `${fmtNum(closeMap[lbl], 2)} Acres` : "—",
        ])
      );
    }
  }

  // 4. Area Abstract Table (Database-Driven) & Calculated Table (Formula-Based)
  const abstractTablesToExport = [
    {
      data: reportData.area_abstract,
      fallbackTitle: "Area Abstract in Acres",
      subtitleSuffix: "Database-Driven",
    },
    {
      data: reportData.calculated_area_abstract,
      fallbackTitle: "Calculated Table",
      subtitleSuffix: "Formula-Based",
    },
  ];

  for (const tblSpec of abstractTablesToExport) {
    const tblData = tblSpec.data;
    if (tblData && Array.isArray(tblData.months) && tblData.months.length > 0) {
      const months = tblData.months;
      const abstractRows = tblData.rows || [];
      doc.sectionTitle(
        tblData.title || tblSpec.fallbackTitle,
        `${tblSpec.subtitleSuffix} • ${months.length} Months Tracked`
      );

      // Display the most recent 6 months cleanly in PDF table width
      const displayedMonths = months.slice(-6);
      const firstColW = 163.28;
      const colW = (CONTENT_W - firstColW) / displayedMonths.length;

      const cols = [
        { label: "Particulars", w: firstColW, bold: true },
        ...displayedMonths.map((m) => ({
          label: m.label || m.period,
          w: colW,
          align: "right",
        })),
      ];

      const tRows = abstractRows.map((row) => {
        const vals = row.values || [];
        const sliceVals = vals.slice(-displayedMonths.length);
        return [row.label, ...sliceVals.map((v) => fmtNum(v, 2))];
      });

      doc.table(cols, tRows);
    }
  }

  // 5. Registration Progress (Cane Review Report)
  const regProg = reportData.registration_progress;
  if (regProg && Array.isArray(regProg.tables) && regProg.tables.length > 0) {
    for (const tbl of regProg.tables) {
      doc.sectionTitle(tbl.title || "Registration Progress", regProg.fy_label || "");
      const pCols = [
        { label: "Month", w: 163.28, bold: true },
        { label: "Target (Acres)", w: 120, align: "right" },
        { label: "Registration (Acres)", w: 120, align: "right", bold: true },
        { label: "Achieved %", w: 120, align: "right" },
      ];
      const pRows = (tbl.rows || []).map((r) => [
        r.label,
        fmtNum(r.target, 2),
        fmtNum(r.registration, 2),
        `${fmtNum(r.achieved_pct, 1)}%`,
      ]);
      if (tbl.total) {
        pRows.push([
          tbl.total.label || "Total",
          fmtNum(tbl.total.target, 2),
          fmtNum(tbl.total.registration, 2),
          `${fmtNum(tbl.total.achieved_pct, 1)}%`,
        ]);
      }
      doc.table(pCols, pRows);
    }
  }

  // 6. Harvest Overview (Cane Harvest Report)
  const harvestOverview = reportData.harvest_overview;
  if (harvestOverview && Array.isArray(harvestOverview.categorisation_rows) && harvestOverview.categorisation_rows.length > 0) {
    doc.sectionTitle("Harvest Categorisation & Progress", harvestOverview.as_on || "");
    const hCols = [
      { label: "Particulars", w: 163.28, bold: true },
      { label: "Small (<2.5 Ac)", w: 90, align: "right" },
      { label: "Medium (2.5-5 Ac)", w: 90, align: "right" },
      { label: "Large (>5.0 Ac)", w: 90, align: "right" },
      { label: "Total", w: 90, align: "right", bold: true },
    ];
    const hRows = harvestOverview.categorisation_rows.map((r) => [
      r.label,
      fmtNum(r.small, 0),
      fmtNum(r.medium, 0),
      fmtNum(r.large, 0),
      fmtNum(r.total, 0),
    ]);
    doc.table(hCols, hRows);
  }

  // 7. Division Breakdown / Operational Records Table
  if (Array.isArray(reportData.rows) && reportData.rows.length > 0) {
    const rawRows = reportData.rows;
    doc.sectionTitle(
      `${reportTitle} — Operational Breakdown`,
      `${rawRows.length} ${rawRows.length === 1 ? "Record" : "Records"}`
    );

    // Pick top key columns to display cleanly in PDF table
    const sample = rawRows[0] || {};
    const candidateKeys = Object.keys(sample);
    const selectedCols = [];

    // Prioritize key analytical fields
    const priority = [
      "Unit",
      "Division",
      "TargetExtent_Acres",
      "TotalRegisteredExtent_Acres",
      "CrushedQty_Tonnes",
      "AvgYield_TonnesPerAcre",
      "HarvestedExtent_Acres",
      "AverageYield_TonnesPerAcre",
      "HarvestedPlots",
      "RegisteredPlots",
      "RegisteredFarmers",
    ];

    for (const p of priority) {
      if (candidateKeys.includes(p) && selectedCols.length < 6) {
        selectedCols.push(p);
      }
    }

    if (selectedCols.length < 3) {
      for (const k of candidateKeys) {
        if (!selectedCols.includes(k) && selectedCols.length < 6) {
          selectedCols.push(k);
        }
      }
    }

    if (selectedCols.length > 0) {
      const firstW = 133.28;
      const restW = (CONTENT_W - firstW) / (selectedCols.length - 1);
      const cols = selectedCols.map((c, idx) => ({
        label: c.replace(/_Acres|_Tonnes|PerAcre/g, "").replace(/([A-Z])/g, " $1").trim(),
        w: idx === 0 ? firstW : restW,
        align: idx <= 1 ? "left" : "right",
        bold: idx === 0,
      }));

      const rows = rawRows.slice(0, 50).map((r) =>
        selectedCols.map((c) => {
          const val = r[c];
          if (typeof val === "number") {
            return fmtNum(val, Number.isInteger(val) ? 0 : 2);
          }
          return String(val ?? "—");
        })
      );

      doc.table(cols, rows);
    }
  }

  const bytes = doc.toPdfUint8Array(
    `Sakthi Sugars Dashboard | ${reportTitle} | ${unitLbl}`
  );
  return new Blob([bytes], { type: "application/pdf" });
}

/**
 * Download Executive Dashboard Report as a PDF file.
 */
export function downloadDashboardPdf(reportData, options = {}) {
  const blob = buildDashboardPdfBlob(reportData, options);
  const f = reportData?.filters || {};
  const reportType = (reportData?.report_type || "dashboard").replace(/\s+/g, "_");
  const unit = f.unit || "ALL";
  const startYr = f.start_year || "";
  const endYr = f.end_year || "";
  const period = startYr && endYr ? `${startYr}_${endYr}` : "report";

  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `sakthi_${reportType}_${unit}_${period}.pdf`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

/**
 * Download Executive Dashboard Data as a CSV file.
 */
export function downloadDashboardCsv(reportData, options = {}) {
  const f = reportData?.filters || {};
  const reportTitle = reportData?.report_title || "Executive Dashboard Report";
  const unitLbl = options?.unitLabel || f.unit || "ALL";
  const divLbl = f.division === "ALL" ? "All Divisions" : f.division || "ALL";
  const periodLbl = `${options?.startMonthLabel || f.start_month || 1} ${f.start_year || ""} - ${options?.endMonthLabel || f.end_month || 12} ${f.end_year || ""}`.trim();

  const lines = [];

  // Metadata Header
  lines.push(`"SAKTHI SUGARS LIMITED - EXECUTIVE DASHBOARD REPORT"`);
  lines.push(`"Report Title","${reportTitle.replace(/"/g, '""')}"`);
  lines.push(`"Unit","${unitLbl.replace(/"/g, '""')}"`);
  lines.push(`"Division","${divLbl.replace(/"/g, '""')}"`);
  lines.push(`"Reporting Period","${periodLbl.replace(/"/g, '""')}"`);
  lines.push(`"Generated On","${new Date().toLocaleString("en-IN")}"`);
  lines.push("");

  // Executive KPIs
  const kpis =
    reportData.report_type === "cane_harvest"
      ? reportData.harvest_kpis || reportData.executive_kpis || []
      : reportData.executive_kpis || [];

  if (kpis.length > 0) {
    lines.push(`"--- EXECUTIVE KEY PERFORMANCE INDICATORS ---"`);
    lines.push(`"Metric","Value","Unit","Subtitle / Trend"`);
    for (const k of kpis) {
      const title = (k.title || k.label || "").replace(/"/g, '""');
      const val = k.value != null ? k.value : "";
      const unit = (k.unit || "").replace(/"/g, '""');
      const sub = (k.subtitle || k.change || "").replace(/"/g, '""');
      lines.push(`"${title}","${val}","${unit}","${sub}"`);
    }
    lines.push("");
  }

  // Monthly Crushing & Closing Balance Trend Highlights
  const execCharts = reportData.executive_charts;
  if (execCharts?.crushing?.points?.length > 0 || execCharts?.closing_balance?.points?.length > 0) {
    const crushPts = execCharts?.crushing?.points || [];
    const closePts = execCharts?.closing_balance?.points || [];
    const ptLabels = [];
    const crushMap = {};
    const closeMap = {};
    for (const p of crushPts) {
      const lbl = p.label || p.period;
      if (lbl && !ptLabels.includes(lbl)) ptLabels.push(lbl);
      crushMap[lbl] = p.value;
    }
    for (const p of closePts) {
      const lbl = p.label || p.period;
      if (lbl && !ptLabels.includes(lbl)) ptLabels.push(lbl);
      closeMap[lbl] = p.value;
    }

    if (ptLabels.length > 0) {
      lines.push(`"--- MONTHLY TREND HIGHLIGHTS ---"`);
      lines.push(`"Period / Month","Cane Crushed (Tonnes)","Closing Balance Area (Acres)"`);
      for (const lbl of ptLabels) {
        lines.push(`"${lbl}","${crushMap[lbl] ?? ""}","${closeMap[lbl] ?? ""}"`);
      }
      lines.push("");
    }
  }

  // Area Abstract (Database-Driven)
  const areaAbstract = reportData.area_abstract;
  if (areaAbstract && Array.isArray(areaAbstract.months) && areaAbstract.months.length > 0) {
    lines.push(`"--- AREA ABSTRACT IN ACRES (DATABASE-DRIVEN) ---"`);
    const months = areaAbstract.months;
    const headerCols = [`"Particulars"`, ...months.map((m) => `"${(m.label || m.period).replace(/"/g, '""')}"`)];
    lines.push(headerCols.join(","));
    for (const r of areaAbstract.rows || []) {
      const rowVals = [`"${r.label.replace(/"/g, '""')}"`, ...(r.values || []).map((v) => `"${v ?? ""}"`)];
      lines.push(rowVals.join(","));
    }
    lines.push("");
  }

  // Calculated Table (Formula-Based)
  const calculatedAreaAbstract = reportData.calculated_area_abstract;
  if (
    calculatedAreaAbstract &&
    Array.isArray(calculatedAreaAbstract.months) &&
    calculatedAreaAbstract.months.length > 0
  ) {
    lines.push(`"--- CALCULATED TABLE (FORMULA-BASED) ---"`);
    const months = calculatedAreaAbstract.months;
    const headerCols = [`"Particulars"`, ...months.map((m) => `"${(m.label || m.period).replace(/"/g, '""')}"`)];
    lines.push(headerCols.join(","));
    for (const r of calculatedAreaAbstract.rows || []) {
      const rowVals = [`"${r.label.replace(/"/g, '""')}"`, ...(r.values || []).map((v) => `"${v ?? ""}"`)];
      lines.push(rowVals.join(","));
    }
    lines.push("");
  }

  // Operational Records & Breakdown Rows
  if (Array.isArray(reportData.rows) && reportData.rows.length > 0) {
    lines.push(`"--- DIVISION BREAKDOWN / OPERATIONAL RECORDS ---"`);
    const cols = reportData.columns || Object.keys(reportData.rows[0] || {});
    lines.push(cols.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(","));
    for (const r of reportData.rows) {
      const vals = cols.map((c) => {
        const val = r[c];
        if (val === null || val === undefined) return `""`;
        return `"${String(val).replace(/"/g, '""')}"`;
      });
      lines.push(vals.join(","));
    }
    lines.push("");
  }

  // UTF-8 BOM for Microsoft Excel auto-detection
  const csvContent = "\uFEFF" + lines.join("\r\n");
  const blob = new Blob([csvContent], { type: "text/csv;charset=utf-8;" });

  const reportType = (reportData?.report_type || "dashboard").replace(/\s+/g, "_");
  const unit = f.unit || "ALL";
  const startYr = f.start_year || "";
  const endYr = f.end_year || "";
  const period = startYr && endYr ? `${startYr}_${endYr}` : "report";

  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `sakthi_${reportType}_${unit}_${period}.csv`;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

