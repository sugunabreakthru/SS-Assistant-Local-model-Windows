import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import ReactECharts from "echarts-for-react";
import {
  ArrowRight,
  ArrowUpDown,
  BarChart3,
  Download,
  Info,
  Maximize2,
  RefreshCw,
  Search,
  Sparkles,
  Sprout,
  TrendingDown,
  TrendingUp,
  Wallet,
  X,
} from "lucide-react";
import { downloadAnalyticsPdf, getTrendPoints } from "../../utils/analyticsPdf";

const TREND_GRANULARITIES = [
  { key: "monthly", label: "Monthly" },
  { key: "weekly", label: "Weekly" },
  { key: "yearly", label: "Yearly" },
];

const TREND_METRICS = [
  { key: "crushed", label: "Crushed" },
  { key: "supply", label: "Supply" },
  { key: "recovery", label: "Recovery" },
  { key: "yield", label: "Yield" },
];

// Dashboard replica palette (.exec-kpi-* Pink / Green / Blue / Purple)
const DISPOSAL_COLORS = {
  crushing: "#16a34a", // Dashboard Green
  balance: "#2563eb",  // Dashboard Blue
  perished: "#db2777", // Dashboard Pink
  others: "#9333ea",   // Dashboard Purple
};

const SUPPORT_COLORS = ["#2563eb", "#16a34a", "#9333ea", "#db2777"];

const FUNNEL_PALETTE_LIGHT = [
  { fill: "#fdf2f8", stroke: "#9d174d", text: "#9d174d" },
  { fill: "#eff6ff", stroke: "#1e40af", text: "#1e40af" },
  { fill: "#faf5ff", stroke: "#6b21a8", text: "#6b21a8" },
  { fill: "#f0fdf4", stroke: "#15803d", text: "#166534" },
  { fill: "#dcfce7", stroke: "#14532d", text: "#14532d" },
];

const QUARTER_FALLBACK = {
  season: [
    { key: "FULL", label: "All", short: "Oct–Sep", full_label: "Full Season (Oct–Sep)" },
    { key: "Q1", label: "Q1", short: "Oct–Dec", full_label: "Q1 (Oct–Dec)" },
    { key: "Q2", label: "Q2", short: "Jan–Mar", full_label: "Q2 (Jan–Mar)" },
    { key: "Q3", label: "Q3", short: "Apr–Jun", full_label: "Q3 (Apr–Jun)" },
    { key: "Q4", label: "Q4", short: "Jul–Sep", full_label: "Q4 (Jul–Sep)" },
  ],
  fy: [
    { key: "FULL", label: "All", short: "Apr–Mar", full_label: "Full FY (Apr–Mar)" },
    { key: "Q1", label: "Q1", short: "Apr–Jun", full_label: "Q1 (Apr–Jun)" },
    { key: "Q2", label: "Q2", short: "Jul–Sep", full_label: "Q2 (Jul–Sep)" },
    { key: "Q3", label: "Q3", short: "Oct–Dec", full_label: "Q3 (Oct–Dec)" },
    { key: "Q4", label: "Q4", short: "Jan–Mar", full_label: "Q4 (Jan–Mar)" },
  ],
};

const FUNNEL_PALETTE_DARK = [
  { fill: "rgba(219, 39, 119, 0.16)", stroke: "#ec4899", text: "#fbcfe8" },
  { fill: "rgba(37, 99, 235, 0.16)", stroke: "#3b82f6", text: "#bfdbfe" },
  { fill: "rgba(147, 51, 234, 0.18)", stroke: "#a855f7", text: "#e9d5ff" },
  { fill: "rgba(22, 163, 74, 0.16)", stroke: "#22c55e", text: "#bbf7d0" },
  { fill: "rgba(22, 101, 52, 0.32)", stroke: "#4ade80", text: "#dcfce7" },
];

function useThemeDark() {
  const [isDark, setIsDark] = useState(
    () => typeof document !== "undefined" && document.documentElement.getAttribute("data-theme") === "dark"
  );

  useEffect(() => {
    const target = document.documentElement;
    const sync = () => setIsDark(target.getAttribute("data-theme") === "dark");
    sync();
    const observer = new MutationObserver(sync);
    observer.observe(target, { attributes: true, attributeFilter: ["data-theme"] });
    return () => observer.disconnect();
  }, []);

  return isDark;
}

function fmtNum(val, decimals = 0) {
  const n = Number(val);
  if (!Number.isFinite(n)) return "0";
  return n.toLocaleString("en-IN", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

function fmtCompactMT(val) {
  const n = Number(val);
  if (!Number.isFinite(n) || n === 0) return "0";
  if (Math.abs(n) >= 100000) return `${(n / 100000).toFixed(2)}L`;
  if (Math.abs(n) >= 1000) return `${(n / 1000).toFixed(0)}K`;
  return n.toFixed(0);
}

function fmtCompactTableCell(val, decimals = 0) {
  const n = Number(val);
  if (!Number.isFinite(n)) return "0";
  if (decimals > 0) return n.toFixed(decimals);
  if (Math.abs(n) >= 100000) return `${(n / 100000).toFixed(2)}L`;
  return fmtNum(n, 0);
}

function achievementTone(pct) {
  const n = Number(pct);
  if (!Number.isFinite(n)) return "neutral";
  if (n >= 92) return "good";
  if (n >= 75) return "warn";
  return "low";
}

function formatQuarterProgressPct(pct) {
  const n = Number(pct || 0);
  if (!Number.isFinite(n) || n <= 0) return "0%";
  if (n >= 100) return "100%";
  return Number.isInteger(n) ? `${n}%` : `${n.toFixed(1)}%`;
}

function getCompYoYChange(metricRow) {
  if (metricRow?.yoy_change_pct != null) return Number(metricRow.yoy_change_pct);
  const vals = metricRow?.values || [];
  if (vals.length < 2) return null;
  const prev = Number(vals[vals.length - 2]);
  const curr = Number(vals[vals.length - 1]);
  if (!Number.isFinite(prev) || prev === 0 || !Number.isFinite(curr)) return null;
  return Number((((curr - prev) / prev) * 100).toFixed(1));
}

function TargetArrowIcon({ size = 28 }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M21 12a9 9 0 1 1-9-9" />
      <path d="M17.5 12a5.5 5.5 0 1 1-5.5-5.5" />
      <circle cx="12" cy="12" r="2" fill="currentColor" stroke="none" />
      <line x1="21" y1="3" x2="12" y2="12" />
      <polyline points="17 3 21 3 21 7" />
      <polyline points="16.5 12 12 12 12 7.5" />
    </svg>
  );
}

/**
 * Razor-sharp geometric SVG trapezoid funnel so all 5 conversion stages taper
 * cleanly with crisp sharp vertices and step-to-step conversion connectors.
 */
function FunnelSvgChart({ stages, isDark, expanded = false }) {
  if (!stages?.length) {
    return <div className="an-empty-box compact">No conversion stages available</div>;
  }

  const palette = isDark ? FUNNEL_PALETTE_DARK : FUNNEL_PALETTE_LIGHT;
  const cx = 150;
  const rowH = 44;
  const gapY = 5;
  const startY = 4;
  // Geometric linear taper from 248px top down to 124px bottom with symmetric 26px left/right margins
  const topWidths = [248, 222, 196, 170, 144];
  const botWidths = [226, 200, 174, 148, 124];

  const badgeBg = isDark ? "#0f172a" : "#ffffff";
  const badgeStroke = isDark ? "#475569" : "#334155";
  const badgeText = isDark ? "#e2e8f0" : "#0f172a";
  const arrowStroke = isDark ? "#94a3b8" : "#334155";

  return (
    <div className={`an-funnel-svg-wrap${expanded ? " is-expanded" : ""}`}>
      <svg
        viewBox="0 0 370 248"
        preserveAspectRatio="xMidYMid meet"
        className="an-funnel-svg"
        role="img"
        aria-label="Cane Conversion Funnel"
      >
        {stages.slice(0, 5).map((stage, idx) => {
          const y1 = startY + idx * (rowH + gapY);
          const y2 = y1 + rowH;
          const tw = topWidths[idx] ?? 144;
          const bw = botWidths[idx] ?? 124;
          const x1L = cx - tw / 2;
          const x1R = cx + tw / 2;
          const x2L = cx - bw / 2;
          const x2R = cx + bw / 2;
          const clr = palette[idx % palette.length];
          const midY = (y1 + y2) / 2;

          // Connector to previous stage's right edge
          const prevYMid = idx > 0 ? startY + (idx - 1) * (rowH + gapY) + rowH / 2 : null;
          const prevRight = idx > 0 ? cx + ((topWidths[idx - 1] + botWidths[idx - 1]) / 4) : null;
          const curRight = (x1R + x2R) / 2;
          const curveCtrlX = Math.max(prevRight ?? 0, curRight) + 20;

          return (
            <g key={stage.key}>
              <title>{`${stage.label}: ${fmtNum(stage.value, 0)} Acres (${stage.sub_detail})`}</title>
              <polygon
                points={`${x1L},${y1} ${x1R},${y1} ${x2R},${y2} ${x2L},${y2}`}
                fill={clr.fill}
                stroke={clr.stroke}
                strokeWidth="1.8"
                strokeLinejoin="miter"
              />
              <text
                x={cx}
                y={y1 + 17}
                textAnchor="middle"
                fill={clr.text}
                fontSize="10.2"
                fontWeight="600"
                opacity="0.9"
              >
                {stage.label}
              </text>
              <text
                x={cx}
                y={y1 + 33}
                textAnchor="middle"
                fill={clr.text}
                fontSize="11.2"
                fontWeight="700"
              >
                {fmtNum(stage.value, 0)} Acres
              </text>

              {idx > 0 && prevYMid !== null && prevRight !== null && (
                <g>
                  <path
                    d={`M ${prevRight + 4} ${prevYMid} C ${curveCtrlX} ${prevYMid}, ${curveCtrlX} ${midY}, ${curRight + 5} ${midY}`}
                    fill="none"
                    stroke={arrowStroke}
                    strokeWidth="1.25"
                  />
                  <polygon
                    points={`${curRight + 9},${midY - 3} ${curRight + 3},${midY} ${curRight + 9},${midY + 3}`}
                    fill={arrowStroke}
                  />
                  <rect
                    x="292"
                    y={(prevYMid + midY) / 2 - 10}
                    width="52"
                    height="20"
                    rx="4"
                    fill={badgeBg}
                    stroke={badgeStroke}
                    strokeWidth="1.1"
                  />
                  <text
                    x="318"
                    y={(prevYMid + midY) / 2 + 3.5}
                    textAnchor="middle"
                    fill={badgeText}
                    fontSize="10"
                    fontWeight="700"
                  >
                    {stage.conversion_pct != null ? `${stage.conversion_pct}%` : "Base"}
                  </text>
                </g>
              )}
            </g>
          );
        })}
      </svg>
    </div>
  );
}

function AnalyticsView({ apiBaseUrl = "", onRunPrompt }) {
  const isDark = useThemeDark();
  const baseUrl = useMemo(() => (apiBaseUrl || "").replace(/\/+$/, ""), [apiBaseUrl]);

  const [filterMeta, setFilterMeta] = useState(null);
  const [filters, setFilters] = useState({
    calendar_mode: "season",
    year: 2025,
    unit: "ALL",
    division: "ALL",
    period: "FULL",
  });

  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [filtersLoading, setFiltersLoading] = useState(true);
  const [error, setError] = useState("");

  const [trendGranularity, setTrendGranularity] = useState("monthly");
  const [trendMetric, setTrendMetric] = useState("crushed");
  const [supportMode, setSupportMode] = useState("financing");
  const [divPerfTab, setDivPerfTab] = useState("top");
  const [divModalOpen, setDivModalOpen] = useState(false);
  const [expandedCard, setExpandedCard] = useState(null);
  const [divSearch, setDivSearch] = useState("");
  const [divSort, setDivSort] = useState({ key: "cane_crushed_mt", dir: "desc" });
  const [revealedCompMetrics, setRevealedCompMetrics] = useState({});

  const toggleCompMetricPct = useCallback((metricName) => {
    setRevealedCompMetrics((prev) => ({
      ...prev,
      [metricName]: !prev[metricName],
    }));
  }, []);

  useEffect(() => {
    if (!expandedCard && !divModalOpen) return undefined;
    const onKeyDown = (e) => {
      if (e.key === "Escape") {
        setExpandedCard(null);
        setDivModalOpen(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [expandedCard, divModalOpen]);

  const requestSeqRef = useRef(0);

  const loadOverview = useCallback(
    async (reqFilters) => {
      if (!reqFilters) return;
      const seq = ++requestSeqRef.current;
      setLoading(true);
      setError("");
      try {
        const mode = reqFilters.calendar_mode || "season";
        const yr = Number(reqFilters.year);
        const body = {
          calendar_mode: mode,
          year: yr,
          season: yr,
          financial_year: mode === "fy" ? String(yr) : "ALL",
          unit: reqFilters.unit || "ALL",
          division: reqFilters.division || "ALL",
          period: reqFilters.period || "FULL",
        };

        const resp = await fetch(`${baseUrl}/api/analytics/overview`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
        });
        const payload = await resp.json();
        if (seq !== requestSeqRef.current) return;
        if (!resp.ok) {
          throw new Error(payload?.detail || `Performance Analytics request failed (${resp.status})`);
        }
        setData(payload);
      } catch (err) {
        if (seq !== requestSeqRef.current) return;
        setError(err?.message || "Failed to load performance analytics data.");
      } finally {
        if (seq === requestSeqRef.current) {
          setLoading(false);
        }
      }
    },
    [baseUrl]
  );

  useEffect(() => {
    let active = true;
    async function bootstrap() {
      setFiltersLoading(true);
      try {
        const resp = await fetch(`${baseUrl}/api/analytics/filters`);
        const meta = await resp.json();
        if (!active) return;
        if (!resp.ok) {
          throw new Error(meta?.detail || "Unable to fetch performance analytics filters");
        }
        setFilterMeta(meta);
        const defSeason = meta.default_season || 2025;
        const initialFilters = {
          calendar_mode: "season",
          year: defSeason,
          unit: "ALL",
          division: "ALL",
          period: "FULL",
        };
        setFilters(initialFilters);
        loadOverview(initialFilters);
      } catch (err) {
        if (active) {
          setError(err?.message || "Failed to connect to Performance Analytics API.");
          setLoading(false);
        }
      } finally {
        if (active) setFiltersLoading(false);
      }
    }
    bootstrap();
    return () => {
      active = false;
    };
  }, [baseUrl, loadOverview]);

  const yearOptions = useMemo(() => {
    if (filters.calendar_mode === "fy") {
      const fyItems =
        filterMeta?.financial_year_items ||
        (filterMeta?.financial_years || []).filter((fy) => fy.value !== "ALL");
      const mapped = fyItems.map((fy) => ({ value: Number(fy.value), label: fy.label }));
      return mapped.length ? mapped : [{ value: 2025, label: "2025–26" }];
    }
    return filterMeta?.seasons || [{ value: 2025, label: "2025–26" }];
  }, [filterMeta, filters.calendar_mode]);

  const handleFilterChange = (field, value) => {
    setFilters((prev) => {
      const next = { ...prev, [field]: value };
      if (field === "calendar_mode") {
        if (value === prev.calendar_mode) return prev;
        const candidateList =
          value === "fy"
            ? filterMeta?.financial_year_items ||
              (filterMeta?.financial_years || []).filter((fy) => fy.value !== "ALL")
            : filterMeta?.seasons || [];
        const hasCurrentYr = candidateList.some((opt) => Number(opt.value) === Number(prev.year));
        const fallbackYr =
          value === "season"
            ? filterMeta?.default_season || 2025
            : Number(candidateList[0]?.value || 2025);
        next.year = hasCurrentYr ? Number(prev.year) : fallbackYr;
        next.period = "FULL";
      }
      if (field === "unit" && value !== "ALL") {
        const allowed = (filterMeta?.divisions || []).some(
          (d) => !d.is_all && d.unit_code === value && d.value === prev.division
        );
        if (!allowed) next.division = "ALL";
      }
      loadOverview(next);
      return next;
    });
  };

  const handleTrendMetricChange = (metricKey) => {
    setTrendMetric(metricKey);
    if (metricKey === "recovery") {
      setTrendGranularity("yearly");
    }
  };

  const groupedDivisions = useMemo(() => {
    const raw = (filterMeta?.divisions || []).filter((d) => !d.is_all);
    const filtered = filters.unit === "ALL" ? raw : raw.filter((d) => d.unit_code === filters.unit);
    const groups = new Map();
    for (const d of filtered) {
      const grp = d.unit_name || d.unit_code || "Other";
      if (!groups.has(grp)) groups.set(grp, []);
      groups.get(grp).push(d);
    }
    return Array.from(groups.entries());
  }, [filterMeta, filters.unit]);

  // ECharts option builder for Cane Crushing Trend (Single-Line Area Graph for Selected Metric)
  const buildTrendChartOption = useCallback(
    (isExpanded = false) => {
      const ct = data?.crushing_trend;
      if (!ct) return null;

      const textColor = isDark ? "#cbd5e1" : "#334155";
      const mutedColor = isDark ? "#94a3b8" : "#64748b";
      const gridLineColor = isDark ? "rgba(148,163,184,0.14)" : "#eef2f6";
      const tooltipBg = isDark ? "#0f172a" : "#ffffff";
      const tooltipBorder = isDark ? "#334155" : "#e2e8f0";
      const axisFont = isExpanded ? 11.5 : 10;

      if (trendMetric === "recovery") {
        if (trendGranularity !== "yearly") return null;
        const recPts = (ct.yearly || []).filter((p) => p.recovery_pct != null);
        const fallbackAnnual = recPts.length ? recPts : ct.recovery_annual || [];
        if (!fallbackAnnual.length) return null;
        return {
          animationDuration: 420,
          tooltip: {
            trigger: "axis",
            backgroundColor: tooltipBg,
            borderColor: tooltipBorder,
            textStyle: { color: textColor, fontSize: 12 },
            formatter: (items) => {
              const p = items?.[0];
              if (!p) return "";
              const pt = fallbackAnnual[p.dataIndex];
              return `<strong>${pt?.full_label || p.axisValue}</strong><br/>${p.marker} Sugar Recovery: <b>${Number(pt?.recovery_pct ?? p.value).toFixed(2)}%</b>`;
            },
          },
          grid: { left: 48, right: 18, top: 22, bottom: 44 },
          xAxis: {
            type: "category",
            boundaryGap: false,
            data: fallbackAnnual.map((p) => p.label),
            axisLine: { lineStyle: { color: gridLineColor } },
            axisLabel: { color: mutedColor, fontSize: axisFont },
          },
          yAxis: {
            type: "value",
            min: (v) => Math.max(6, Math.floor(v.min - 0.5)),
            max: (v) => Math.ceil(v.max + 0.5),
            splitLine: { lineStyle: { color: gridLineColor } },
            axisLabel: { color: mutedColor, fontSize: axisFont, formatter: "{value}%" },
          },
          legend: {
            bottom: 0,
            textStyle: { color: mutedColor, fontSize: isExpanded ? 12 : 10.5 },
            data: ["Sugar Recovery (%)"],
          },
          series: [
            {
              name: "Sugar Recovery (%)",
              type: "line",
              smooth: true,
              symbol: "circle",
              symbolSize: isExpanded ? 8 : 7,
              connectNulls: true,
              data: fallbackAnnual.map((p) => p.recovery_pct),
              itemStyle: { color: "#9333ea" },
              lineStyle: { width: isExpanded ? 3 : 2.5, color: "#9333ea" },
              areaStyle: {
                color: {
                  type: "linear",
                  x: 0, y: 0, x2: 0, y2: 1,
                  colorStops: [
                    { offset: 0, color: isDark ? "rgba(168,85,247,0.28)" : "rgba(147,51,234,0.18)" },
                    { offset: 1, color: "rgba(147,51,234,0.01)" },
                  ],
                },
              },
            },
          ],
        };
      }

      const points = getTrendPoints(ct, trendMetric, trendGranularity);
      if (!points.length) return null;

      let seriesName = "Cane Crushed (MT)";
      let seriesData = points.map((p) => p.crushed_mt);
      let areaColor = isDark ? "rgba(219,39,119,0.26)" : "rgba(219,39,119,0.18)";
      let lineColor = "#db2777";
      let yAxisLabel = "MT";
      let yAxisFormatter = fmtCompactMT;
      let yAxisMin;

      if (trendMetric === "supply") {
        seriesName = "Cane Supply (MT)";
        seriesData = points.map((p) => p.supply_mt);
        areaColor = isDark ? "rgba(37,99,235,0.26)" : "rgba(37,99,235,0.18)";
        lineColor = "#2563eb";
      } else if (trendMetric === "yield") {
        seriesName = "Plot Yield (T/Acre)";
        seriesData = points.map((p) => p.yield_ta);
        areaColor = isDark ? "rgba(22,163,74,0.26)" : "rgba(22,163,74,0.18)";
        lineColor = "#16a34a";
        yAxisLabel = "T/Acre";
        yAxisFormatter = (v) => `${Number(v).toFixed(0)}`;
        yAxisMin = (v) => Math.max(0, Math.floor(v.min - 5));
      }

      return {
        animationDuration: 420,
        tooltip: {
          trigger: "axis",
          backgroundColor: tooltipBg,
          borderColor: tooltipBorder,
          textStyle: { color: textColor, fontSize: 12 },
          formatter: (items) => {
            const item = items?.[0];
            if (!item || item.value == null) return "";
            const pt = points[item.dataIndex];
            const formatted =
              trendMetric === "yield"
                ? `${Number(item.value).toFixed(1)} T/Acre`
                : `${fmtNum(item.value, 0)} MT`;
            return `<strong>${pt?.full_label || item.axisValue}</strong><br/>${item.marker} ${item.seriesName}: <b>${formatted}</b>`;
          },
        },
        grid: {
          left: isExpanded ? 54 : 48,
          right: 20,
          top: isExpanded ? 32 : 30,
          bottom: 44,
        },
        xAxis: {
          type: "category",
          boundaryGap: false,
          data: points.map((p) => p.label),
          axisLine: { lineStyle: { color: gridLineColor } },
          axisLabel: {
            color: mutedColor,
            fontSize: axisFont,
            interval:
              trendGranularity === "weekly"
                ? Math.max(0, Math.floor(points.length / (isExpanded ? 12 : 7)) - 1)
                : 0,
          },
        },
        yAxis: {
          type: "value",
          ...(yAxisMin ? { min: yAxisMin } : {}),
          splitLine: { lineStyle: { color: gridLineColor } },
          axisLabel: { color: mutedColor, fontSize: axisFont, formatter: yAxisFormatter },
          name: yAxisLabel,
          nameTextStyle: { color: mutedColor, fontSize: 9.5, padding: [0, 0, 0, -16] },
        },
        legend: {
          bottom: 0,
          itemWidth: 12,
          itemHeight: 7,
          textStyle: { color: mutedColor, fontSize: isExpanded ? 12 : 10.5 },
          data: [seriesName],
        },
        series: [
          {
            name: seriesName,
            type: "line",
            smooth: true,
            symbol: "circle",
            symbolSize: trendGranularity === "weekly" ? (isExpanded ? 5 : 4) : isExpanded ? 7 : 6,
            connectNulls: true,
            data: seriesData,
            itemStyle: { color: lineColor },
            lineStyle: { width: isExpanded ? 3 : 2.5, color: lineColor },
            areaStyle: {
              color: {
                type: "linear",
                x: 0, y: 0, x2: 0, y2: 1,
                colorStops: [
                  { offset: 0, color: areaColor },
                  { offset: 1, color: "rgba(0,0,0,0)" },
                ],
              },
            },
          },
        ],
      };
    },
    [data, isDark, trendGranularity, trendMetric]
  );

  const trendChartOption = useMemo(() => buildTrendChartOption(false), [buildTrendChartOption]);
  const trendExpandedChartOption = useMemo(() => buildTrendChartOption(true), [buildTrendChartOption]);

  const disposalDonutOption = useMemo(() => {
    const bd = data?.balance_disposal;
    if (!bd?.items?.length) return null;
    const textColor = isDark ? "#f8fafc" : "#0f172a";
    const mutedColor = isDark ? "#94a3b8" : "#64748b";
    const tooltipBg = isDark ? "#0f172a" : "#ffffff";
    const tooltipBorder = isDark ? "#334155" : "#e2e8f0";

    return {
      tooltip: {
        trigger: "item",
        backgroundColor: tooltipBg,
        borderColor: tooltipBorder,
        textStyle: { color: textColor, fontSize: 12 },
        formatter: (p) => `<b>${p.name}</b><br/>${fmtNum(p.value, 0)} Acres (${p.percent}%)`,
      },
      series: [
        {
          name: "Area Disposal",
          type: "pie",
          radius: ["58%", "84%"],
          center: ["50%", "50%"],
          avoidLabelOverlap: false,
          itemStyle: {
            borderColor: isDark ? "#151d2f" : "#ffffff",
            borderWidth: 2,
          },
          label: {
            show: true,
            position: "center",
            formatter: `{val|${fmtNum(bd.total_acres, 0)}}\n{lbl|Acres}`,
            rich: {
              val: { fontSize: 15, fontWeight: 700, color: textColor, lineHeight: 20 },
              lbl: { fontSize: 10.5, color: mutedColor, lineHeight: 14 },
            },
          },
          data: bd.items.map((it) => ({
            name: it.name,
            value: it.acres,
            itemStyle: { color: DISPOSAL_COLORS[it.key] || "#94a3b8" },
          })),
        },
      ],
    };
  }, [data, isDark]);

  const supportDonutOption = useMemo(() => {
    const so = data?.support_overview;
    if (!so) return null;
    const isFin = supportMode === "financing";
    const block = isFin ? so.financing : so.ops_spend;
    const items = block?.items || [];
    if (!items.length) return null;

    const textColor = isDark ? "#f8fafc" : "#0f172a";
    const mutedColor = isDark ? "#94a3b8" : "#64748b";
    const tooltipBg = isDark ? "#0f172a" : "#ffffff";
    const tooltipBorder = isDark ? "#334155" : "#e2e8f0";

    const centerVal = isFin ? fmtNum(block.total_acres, 0) : `₹ ${Number(block.total_cr || 0).toFixed(1)} Cr`;
    const centerLbl = isFin ? "Total Acres" : "Total Spend";

    return {
      tooltip: {
        trigger: "item",
        backgroundColor: tooltipBg,
        borderColor: tooltipBorder,
        textStyle: { color: textColor, fontSize: 12 },
        formatter: (p) =>
          isFin
            ? `<b>${p.name}</b><br/>${fmtNum(p.value, 0)} Acres (${p.percent}%)`
            : `<b>${p.name}</b><br/>₹ ${Number(p.value).toFixed(2)} Cr (${p.percent}%)`,
      },
      series: [
        {
          name: isFin ? "Farmer Support" : "Ops Spend",
          type: "pie",
          radius: ["58%", "84%"],
          center: ["50%", "50%"],
          itemStyle: {
            borderColor: isDark ? "#151d2f" : "#ffffff",
            borderWidth: 2,
          },
          label: {
            show: true,
            position: "center",
            formatter: `{val|${centerVal}}\n{lbl|${centerLbl}}`,
            rich: {
              val: { fontSize: isFin ? 15 : 13.5, fontWeight: 700, color: textColor, lineHeight: 20 },
              lbl: { fontSize: 10.5, color: mutedColor, lineHeight: 14 },
            },
          },
          data: items.map((it, idx) => ({
            name: it.name,
            value: isFin ? it.acres : it.amount_cr,
            itemStyle: { color: SUPPORT_COLORS[idx % SUPPORT_COLORS.length] },
          })),
        },
      ],
    };
  }, [data, isDark, supportMode]);

  const sortedModalDivisions = useMemo(() => {
    const all = data?.division_performance?.all_divisions || [];
    const q = divSearch.trim().toLowerCase();
    const filtered = q
      ? all.filter(
          (d) =>
            d.division.toLowerCase().includes(q) ||
            d.unit_code.toLowerCase().includes(q) ||
            d.unit_short.toLowerCase().includes(q)
        )
      : [...all];

    filtered.sort((a, b) => {
      const av = a[divSort.key];
      const bv = b[divSort.key];
      if (typeof av === "string") {
        return divSort.dir === "asc" ? av.localeCompare(bv) : bv.localeCompare(av);
      }
      return divSort.dir === "asc" ? (av || 0) - (bv || 0) : (bv || 0) - (av || 0);
    });
    return filtered;
  }, [data, divSearch, divSort]);

  const toggleDivSort = (key) => {
    setDivSort((prev) =>
      prev.key === key
        ? { key, dir: prev.dir === "desc" ? "asc" : "desc" }
        : { key, dir: key === "division" ? "asc" : "desc" }
    );
  };

  const handleExportPdf = () => {
    if (!data) return;
    downloadAnalyticsPdf(data, {
      trendGranularity,
      trendMetric,
      supportMode,
      filters,
    });
  };

  const sp = data?.season_progress;
  const ta = data?.target_achievement;
  const funnelStages = data?.conversion_funnel?.stages || [];
  const insights = data?.key_insights || [];
  const tvaRows = data?.target_vs_actual?.rows || [];
  const divPerf = data?.division_performance;
  const isUnitMode = divPerf?.mode === "unit";
  const displayedPerfRows = isUnitMode
    ? divPerf?.top_3 || []
    : divPerfTab === "bottom"
      ? divPerf?.bottom_5 || []
      : divPerf?.top_5 || [];
  const dispItems = data?.balance_disposal?.items || [];
  const compSeasons = data?.season_comparison?.seasons || [];
  const compMetrics = data?.season_comparison?.metrics || [];
  const varietyRows = data?.variety_performance?.rows || [];
  const supportBlock =
    supportMode === "financing" ? data?.support_overview?.financing : data?.support_overview?.ops_spend;
  const supportItems = supportBlock?.items || [];

  const isFyMode = filters.calendar_mode === "fy";
  const quarterTabs =
    data?.filters?.quarters ||
    filterMeta?.quarters?.[filters.calendar_mode] ||
    QUARTER_FALLBACK[filters.calendar_mode] ||
    QUARTER_FALLBACK.season;
  const quarterStats = sp?.quarters || [];

  const activeTrendPoints = useMemo(
    () => getTrendPoints(data?.crushing_trend, trendMetric, trendGranularity),
    [data, trendMetric, trendGranularity]
  );

  return (
    <div className="an-page">
      <div className="an-content-wrap">
      {/* Unified Filter Bar Card */}
      <section className="an-filter-card" aria-label="Performance Analytics Filters">
        <div className="an-filter-bar">
          <div className="an-filter-field an-mode-field">
            <span className="an-field-label">Calendar Cycle</span>
            <div className="an-seg-group an-cycle-toggle" role="tablist" aria-label="Season or Financial Year">
              <button
                type="button"
                role="tab"
                aria-selected={!isFyMode}
                className={!isFyMode ? "active" : ""}
                onClick={() => handleFilterChange("calendar_mode", "season")}
                disabled={filtersLoading}
                title="Sugar Season: October to September"
              >
                Season (Oct–Sep)
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={isFyMode}
                className={isFyMode ? "active" : ""}
                onClick={() => handleFilterChange("calendar_mode", "fy")}
                disabled={filtersLoading}
                title="Financial Year: April to March"
              >
                Financial Year (Apr–Mar)
              </button>
            </div>
          </div>

          <div className="an-filter-field">
            <label htmlFor="an-year">{isFyMode ? "Financial Year" : "Season Year"}</label>
            <select
              id="an-year"
              value={filters.year}
              disabled={filtersLoading}
              onChange={(e) => handleFilterChange("year", Number(e.target.value))}
            >
              {yearOptions.map((y) => (
                <option key={y.value} value={y.value}>
                  {y.label}
                </option>
              ))}
            </select>
          </div>

          <div className="an-filter-field">
            <label htmlFor="an-unit">Unit</label>
            <select
              id="an-unit"
              value={filters.unit}
              disabled={filtersLoading}
              onChange={(e) => handleFilterChange("unit", e.target.value)}
            >
              {(filterMeta?.units || [{ value: "ALL", label: "All Units" }]).map((u) => (
                <option key={u.value} value={u.value}>
                  {u.label}
                </option>
              ))}
            </select>
          </div>

          <div className="an-filter-field">
            <label htmlFor="an-division">Division</label>
            <select
              id="an-division"
              value={filters.division}
              disabled={filtersLoading}
              onChange={(e) => handleFilterChange("division", e.target.value)}
            >
              <option value="ALL">All Divisions</option>
              {groupedDivisions.map(([groupName, items]) => (
                <optgroup key={groupName} label={groupName}>
                  {items.map((d) => (
                    <option key={`${d.unit_code}-${d.value}`} value={d.value}>
                      {d.label}
                    </option>
                  ))}
                </optgroup>
              ))}
            </select>
          </div>

          <div className="an-filter-actions">
            <button
              type="button"
              className="an-export-btn"
              onClick={handleExportPdf}
              disabled={!data || loading}
              title="Download Performance Analytics Report as PDF"
            >
              <Download size={15} />
              <span>Download</span>
            </button>
          </div>
        </div>
      </section>

      {error && (
        <div className="an-error-banner" role="alert">
          <span>{error}</span>
          <button type="button" onClick={() => loadOverview(filters)}>
            <RefreshCw size={14} /> Retry
          </button>
        </div>
      )}

      {loading && !data ? (
        <div className="an-loading-skeleton">
          <div className="an-skel an-skel-banner" />
          <div className="an-skel-row3">
            <div className="an-skel an-skel-card" />
            <div className="an-skel an-skel-card" />
            <div className="an-skel an-skel-card" />
          </div>
          <div className="an-skel-row3">
            <div className="an-skel an-skel-card" />
            <div className="an-skel an-skel-card" />
            <div className="an-skel an-skel-card" />
          </div>
        </div>
      ) : (
        <div className={`an-content ${loading ? "is-refreshing" : ""}`}>
          {/* ROW 1: Wide Banner — Season Progress + Target Achievement */}
          <section className="an-card an-tone-blue an-banner-card">
            <button
              type="button"
              className="an-expand-btn an-banner-expand-btn"
              onClick={() => setExpandedCard("banner")}
              title="Expand Season Progress & Target Achievement"
              aria-label="Expand Season Progress & Target Achievement"
            >
              <Maximize2 size={14} />
            </button>
            <div className="an-progress-col">
              <div className="an-progress-head">
                <div className="an-card-title">
                  <span>{isFyMode ? "Financial Year Progress" : "Season Progress"}</span>
                  <span className="an-cycle-badge">
                    {quarterTabs[0]?.short || (isFyMode ? "Apr–Mar" : "Oct–Sep")}
                  </span>
                  {sp?.subtitle && <span className="an-sub-inline">{sp.subtitle}</span>}
                </div>
                <div className="an-progress-right-controls">
                  {filters.period !== "FULL" && (
                    <button
                      type="button"
                      className="an-period-reset-pill"
                      onClick={() => handleFilterChange("period", "FULL")}
                      title="Clear quarter filter and view full cycle"
                    >
                      All Quarters ×
                    </button>
                  )}
                  <span className="an-progress-badge">
                    {sp?.elapsed_days || 0} / {sp?.total_days || 365} Days ({sp?.progress_pct ?? 0}%)
                  </span>
                </div>
              </div>

              <div className="an-progress-track-wrap">
                <div className="an-progress-track">
                  <div
                    className="an-progress-fill"
                    style={{ width: `${Math.max(2, Math.min(100, sp?.progress_pct || 0))}%` }}
                  >
                    <span className="an-progress-knob" />
                  </div>
                </div>
                <div className="an-progress-ticks">
                  <span>0%</span>
                  <span>25%</span>
                  <span>50%</span>
                  <span>75%</span>
                  <span>100%</span>
                </div>
              </div>

              {quarterStats.length > 0 && (
                <div className="an-quarter-strip an-quarter-strip-progress" role="group" aria-label="Quarterly Progress">
                  {quarterStats.map((qs) => {
                    const isSelected = filters.period === qs.key;
                    const qPct = Number(qs.progress_pct || 0);
                    const isCurrent = filters.period === "FULL" && qPct > 0 && qPct < 100;
                    return (
                      <button
                        key={qs.key}
                        type="button"
                        aria-pressed={isSelected}
                        className={`an-q-card an-q-progress-card${isSelected || isCurrent ? " is-active" : ""}${isSelected ? " is-selected" : ""}`}
                        onClick={() => handleFilterChange("period", isSelected ? "FULL" : qs.key)}
                        title={`${qs.full_label}: ${qs.active_days ?? 0} active days • ${fmtCompactMT(qs.crushed_mt)} MT (${formatQuarterProgressPct(qPct)})`}
                      >
                        <div className="an-q-card-head">
                          <span className="an-q-card-title">
                            <strong>{qs.label}</strong>
                            <span>{qs.short}</span>
                          </span>
                          <span className="an-q-progress-pct">{formatQuarterProgressPct(qPct)}</span>
                        </div>
                        <div className="an-q-mini-track" aria-hidden="true">
                          <span
                            className="an-q-mini-fill"
                            style={{ width: `${Math.max(0, Math.min(100, qPct))}%` }}
                          />
                        </div>
                        <div className="an-q-card-meta">
                          {qs.active_days ?? 0}d • {fmtCompactMT(qs.crushed_mt)} MT
                        </div>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            <div className="an-banner-divider" aria-hidden="true" />

            <div className="an-target-col">
              <div className="an-target-top">
                <div className="an-target-icon">
                  <TargetArrowIcon size={26} />
                </div>
                <div className="an-target-metrics">
                  <div className="an-target-label">
                    <span>Target Achievement</span>
                    {filters.period !== "FULL" && ta?.period_label && (
                      <span className="an-target-period-pill">{ta.period_label}</span>
                    )}
                    {ta?.target_acres > 0 && (
                      <small>
                        {fmtNum(ta.actual_acres, 0)} / {fmtNum(ta.target_acres, 0)} Acres
                      </small>
                    )}
                  </div>
                  <div className="an-target-value-row">
                    <strong>{Number(ta?.achievement_pct || 0).toFixed(1)}%</strong>
                    {ta?.delta_pct != null && (
                      <span className={`an-delta ${ta.delta_pct >= 0 ? "up" : "down"}`}>
                        {ta.delta_pct >= 0 ? "▲" : "▼"} {ta.delta_pct >= 0 ? "+" : ""}
                        {Number(ta.delta_pct).toFixed(1)}%
                        <small>vs {ta.prev_season_label}</small>
                      </span>
                    )}
                  </div>
                </div>
              </div>

              {quarterStats.length > 0 && (
                <div className="an-quarter-strip an-quarter-strip-target" role="group" aria-label="Quarterly Target Achievement">
                  {quarterStats.map((qs) => {
                    const isSelected = filters.period === qs.key;
                    const qAch = Number(qs.achievement_pct || 0);
                    return (
                      <button
                        key={qs.key}
                        type="button"
                        aria-pressed={isSelected}
                        className={`an-q-card an-q-target-card${isSelected ? " is-selected" : ""}`}
                        onClick={() => handleFilterChange("period", isSelected ? "FULL" : qs.key)}
                        title={`${qs.full_label}: ${fmtNum(qs.actual_acres, 0)} / ${fmtNum(qs.target_acres, 0)} Acres (${qAch.toFixed(1)}%)`}
                      >
                        <div className="an-q-card-head">
                          <span className="an-q-card-title">
                            <strong>{qs.label}</strong>
                            <span>{qs.short}</span>
                          </span>
                          <span className={`an-ach-pill an-q-ach-pill ${achievementTone(qAch)}`}>
                            {Math.round(qAch)}%
                          </span>
                        </div>
                        <div className="an-q-card-meta">
                          {fmtNum(qs.actual_acres, 0)} / {fmtNum(qs.target_acres, 0)} Ac
                        </div>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          </section>

          {/* ROW 2: Uniform 3-Column Grid */}
          <div className="an-grid-3 an-row-2">
            {/* Cane Crushing Trend */}
            <section className="an-card an-tone-pink an-card-row2">
              <div className="an-card-head">
                <div className="an-card-title">
                  <span>Cane Crushing Trend</span>
                </div>
                <div className="an-card-controls">
                  <div className="an-seg-group compact an-granularity-pill" role="tablist" aria-label="Granularity">
                    {TREND_GRANULARITIES.map((g) => {
                      const isDisabled = trendMetric === "recovery" && g.key !== "yearly";
                      return (
                        <button
                          key={g.key}
                          type="button"
                          disabled={isDisabled}
                          title={isDisabled ? "Sugar Recovery is available at Yearly level only" : g.label}
                          className={trendGranularity === g.key ? "active" : ""}
                          onClick={() => setTrendGranularity(g.key)}
                        >
                          {g.label}
                        </button>
                      );
                    })}
                  </div>
                  <button
                    type="button"
                    className="an-expand-btn"
                    onClick={() => setExpandedCard("trend")}
                    title="Expand Cane Crushing Trend"
                    aria-label="Expand Cane Crushing Trend"
                  >
                    <Maximize2 size={14} />
                  </button>
                </div>
              </div>

              <div className="an-trend-toolbar">
                <div className="an-seg-group" role="tablist" aria-label="Metric">
                  {TREND_METRICS.map((m) => (
                    <button
                      key={m.key}
                      type="button"
                      className={trendMetric === m.key ? "active" : ""}
                      onClick={() => handleTrendMetricChange(m.key)}
                    >
                      {m.label}
                    </button>
                  ))}
                </div>
              </div>

              {trendMetric === "recovery" && (
                <div className="an-recovery-banner">
                  Company-wide Annual Report benchmark (Sugar_Data.xlsx)
                </div>
              )}

              {activeTrendPoints.length > 0 && trendChartOption ? (
                <div className="an-chart-box an-trend-chart">
                  <ReactECharts
                    option={trendChartOption}
                    notMerge
                    style={{ height: 252, width: "100%" }}
                  />
                </div>
              ) : (
                <div className="an-empty-box">
                  <p>No weighments for Season {data?.filters?.season_label} in this window.</p>
                  {trendGranularity !== "yearly" && (
                    <button
                      type="button"
                      className="an-inline-action"
                      onClick={() => setTrendGranularity("yearly")}
                    >
                      View Yearly Comparison
                    </button>
                  )}
                </div>
              )}
            </section>

            {/* Cane Conversion Funnel — Sharp-Edged SVG Funnel */}
            <section className="an-card an-tone-green an-card-row2">
              <div className="an-card-head">
                <div className="an-card-title">
                  <span>Cane Conversion Funnel</span>
                </div>
                <div className="an-card-controls">
                  <span className="an-pill-highlight green">
                    {data?.conversion_funnel?.overall_crushed_vs_registered_pct ?? 0}% Crushed
                  </span>
                  <button
                    type="button"
                    className="an-expand-btn"
                    onClick={() => setExpandedCard("funnel")}
                    title="Expand Cane Conversion Funnel"
                    aria-label="Expand Cane Conversion Funnel"
                  >
                    <Maximize2 size={14} />
                  </button>
                </div>
              </div>

              <FunnelSvgChart stages={funnelStages} isDark={isDark} />
            </section>

            {/* Key Insights */}
            <section className="an-card an-tone-purple an-card-row2 an-insights-card">
              <div className="an-card-head">
                <div className="an-card-title">
                  <Sparkles size={15} className="an-icon-purple" />
                  <span>Key Insights</span>
                  <span className="an-ai-badge">AI</span>
                </div>
                <button
                  type="button"
                  className="an-expand-btn"
                  onClick={() => setExpandedCard("insights")}
                  title="Expand Key Insights"
                  aria-label="Expand Key Insights"
                >
                  <Maximize2 size={14} />
                </button>
              </div>

              <div className="an-insights-list">
                {insights.map((ins, idx) => (
                  <div key={idx} className={`an-insight-item tone-${ins.type || "info"}`}>
                    <div className={`an-insight-icon tone-${ins.type || "info"}`}>
                      {ins.type === "up" ? (
                        <TrendingUp size={14} />
                      ) : ins.type === "down" ? (
                        <TrendingDown size={14} />
                      ) : (
                        <Info size={14} />
                      )}
                    </div>
                    <div className="an-insight-copy">
                      <strong>{ins.headline}</strong>
                      <span>{ins.detail}</span>
                    </div>
                  </div>
                ))}
              </div>

              {onRunPrompt && (
                <button
                  type="button"
                  className="an-ask-ai-link"
                  onClick={() =>
                    onRunPrompt(
                      `Give a detailed breakdown for ${isFyMode ? "financial year" : "season"} ${data?.filters?.season_label || filters.year}` +
                        (filters.unit !== "ALL" ? ` in unit ${filters.unit}` : "") +
                        (filters.division !== "ALL" ? ` for division ${filters.division}` : "") +
                        " covering target gap, yield drivers, and standing balance area."
                    )
                  }
                >
                  <span>Explore deeper in AI Chat</span>
                  <ArrowRight size={13} />
                </button>
              )}
            </section>
          </div>

          {/* ROW 3: Uniform 3-Column Grid (Identical Structure & Shape) */}
          <div className="an-grid-3 an-row-3">
            {/* Target vs Actual */}
            <section className="an-card an-tone-green an-card-row3">
              <div className="an-card-head">
                <div className="an-card-title">
                  <span>Target vs Actual</span>
                </div>
                <div className="an-card-controls">
                  <span className="an-pill-highlight green">{data?.target_vs_actual?.season_label} (Acres)</span>
                  <button
                    type="button"
                    className="an-expand-btn"
                    onClick={() => setExpandedCard("target_vs_actual")}
                    title="Expand Target vs Actual"
                    aria-label="Expand Target vs Actual"
                  >
                    <Maximize2 size={14} />
                  </button>
                </div>
              </div>

              <div className="an-table-frame">
                <table className="an-table">
                  <thead>
                    <tr>
                      <th>Metric</th>
                      <th className="num">Actual</th>
                      <th className="num">Target</th>
                      <th className="num">Achieved</th>
                    </tr>
                  </thead>
                  <tbody>
                    {tvaRows.map((row) => (
                      <tr key={row.metric}>
                        <td className="strong-cell">{row.metric}</td>
                        <td className="num">{fmtNum(row.actual, 0)}</td>
                        <td className="num">{fmtNum(row.target, 0)}</td>
                        <td className="num">
                          <span className={`an-ach-pill ${achievementTone(row.achievement_pct)}`}>
                            {Number(row.achievement_pct || 0).toFixed(1)}%
                          </span>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            {/* Unit Performance (Top 3) / Division Performance (Top 5 & Bottom 5 Tabs) */}
            <section className="an-card an-tone-blue an-card-row3">
              <div className="an-card-head">
                <div className="an-card-title">
                  <span>
                    {isUnitMode
                      ? "Unit Performance – Top 3"
                      : `Division Performance – ${divPerfTab === "bottom" ? "Bottom 5" : "Top 5"}`}
                  </span>
                </div>
                <div className="an-card-controls">
                  <button
                    type="button"
                    className="an-link-btn"
                    onClick={() => setDivModalOpen(true)}
                    disabled={!data?.division_performance?.all_divisions?.length}
                  >
                    <span>View All ({data?.division_performance?.total_count || 0})</span>
                    <ArrowRight size={13} />
                  </button>
                  <button
                    type="button"
                    className="an-expand-btn"
                    onClick={() => setDivModalOpen(true)}
                    disabled={!data?.division_performance?.all_divisions?.length}
                    title={isUnitMode ? "Expand Unit Performance" : "Expand Division Performance"}
                    aria-label={isUnitMode ? "Expand Unit Performance" : "Expand Division Performance"}
                  >
                    <Maximize2 size={14} />
                  </button>
                </div>
              </div>

              {!isUnitMode && (
                <div className="an-div-perf-toolbar">
                  <div className="an-seg-group compact" role="tablist" aria-label="Division Ranking View">
                    <button
                      type="button"
                      role="tab"
                      aria-selected={divPerfTab === "top"}
                      className={divPerfTab === "top" ? "active" : ""}
                      onClick={() => setDivPerfTab("top")}
                    >
                      Top 5 Performing
                    </button>
                    <button
                      type="button"
                      role="tab"
                      aria-selected={divPerfTab === "bottom"}
                      className={divPerfTab === "bottom" ? "active" : ""}
                      onClick={() => setDivPerfTab("bottom")}
                    >
                      Bottom 5 Least Performing
                    </button>
                  </div>
                </div>
              )}

              <div className="an-table-frame">
                <table className="an-table">
                  <thead>
                    <tr>
                      <th>{isUnitMode ? "Unit" : "Division (Unit)"}</th>
                      <th className="num">Reg. (Acres)</th>
                      <th className="num">Crushed</th>
                      <th className="num">Yield</th>
                    </tr>
                  </thead>
                  <tbody>
                    {displayedPerfRows.length > 0 ? (
                      displayedPerfRows.map((div) => (
                        <tr key={`${div.unit_code}-${div.division}`}>
                          <td>
                            <div className="an-div-inline-cell">
                              <span
                                className={`an-rank-badge ${!isUnitMode && divPerfTab === "bottom" ? "is-bottom" : ""}`}
                              >
                                #{div.rank}
                              </span>
                              <strong className="an-div-name" title={div.division}>{div.division}</strong>
                              <span className="an-unit-tag">{div.unit_code}</span>
                            </div>
                          </td>
                          <td className="num">{fmtNum(div.registered_area, 0)}</td>
                          <td className="num strong-cell" title={`${fmtNum(div.cane_crushed_mt, 0)} MT`}>
                            {fmtCompactTableCell(div.cane_crushed_mt, 0)}
                          </td>
                          <td className="num">{Number(div.yield_ta || 0).toFixed(1)}</td>
                        </tr>
                      ))
                    ) : (
                      <tr>
                        <td colSpan={4} className="an-td-empty">
                          {isUnitMode ? "No unit data matching filters" : "No division data matching filters"}
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            </section>

            {/* Balance Area / Disposal Type Donut */}
            <section className="an-card an-tone-pink an-card-row3">
              <div className="an-card-head">
                <div className="an-card-title">
                  <span>Balance Area / Disposal Type</span>
                </div>
                <button
                  type="button"
                  className="an-expand-btn"
                  onClick={() => setExpandedCard("balance_disposal")}
                  title="Expand Balance Area / Disposal Type"
                  aria-label="Expand Balance Area / Disposal Type"
                >
                  <Maximize2 size={14} />
                </button>
              </div>

              {disposalDonutOption ? (
                <div className="an-donut-split">
                  <div className="an-donut-canvas">
                    <ReactECharts
                      option={disposalDonutOption}
                      notMerge
                      style={{ height: 170, width: "100%" }}
                    />
                  </div>
                  <div className="an-donut-legend">
                    {dispItems.map((it) => (
                      <div className="an-legend-row" key={it.name}>
                        <span
                          className="an-legend-dot"
                          style={{ backgroundColor: DISPOSAL_COLORS[it.key] || "#94a3b8" }}
                        />
                        <span className="an-legend-name" title={it.name}>{it.name}</span>
                        <span className="an-legend-pct">{it.pct}%</span>
                        <span className="an-legend-val">{fmtNum(it.acres, 0)}</span>
                      </div>
                    ))}
                  </div>
                </div>
              ) : (
                <div className="an-empty-box compact">No disposal records found</div>
              )}
            </section>
          </div>

          {/* ROW 4: Uniform 3-Column Grid (Identical Structure & Shape) */}
          <div className="an-grid-3 an-row-4">
            {/* Season Performance Comparison */}
            <section className="an-card an-tone-blue an-card-row4">
              <div className="an-card-head">
                <div className="an-card-title">
                  <BarChart3 size={15} className="an-icon-blue" />
                  <span>{isFyMode ? "Financial Year Comparison" : "Season Comparison"}</span>
                </div>
                <button
                  type="button"
                  className="an-expand-btn"
                  onClick={() => setExpandedCard("season_comparison")}
                  title="Expand Season Comparison"
                  aria-label="Expand Season Comparison"
                >
                  <Maximize2 size={14} />
                </button>
              </div>

              <div className="an-table-frame">
                <table className="an-table an-comp-table">
                  <thead>
                    <tr>
                      <th>Metric</th>
                      {compSeasons.map((s) => (
                        <th key={s.season} className="num">
                          {s.label}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {compMetrics.map((m) => {
                      const yoy = getCompYoYChange(m);
                      const dec = m.decimals || 0;
                      const isRevealed = Boolean(revealedCompMetrics[m.metric]);
                      const lastIdx = (m.values?.length || 1) - 1;
                      const prevSeasonLabel = compSeasons[lastIdx - 1]?.label || "previous season";
                      return (
                        <tr key={m.metric}>
                          <td className="strong-cell">{m.metric.replace(" (MT)", "").replace(" (Acres)", "")}</td>
                          {(m.values || []).map((val, idx) => {
                            const isLatest = idx === lastIdx;
                            return (
                              <td
                                key={idx}
                                title={fmtNum(val, dec)}
                                className={`num ${isLatest ? "strong-cell" : ""}`}
                              >
                                {isLatest && yoy != null ? (
                                  <span className="an-comp-val-wrap">
                                    <span>{fmtCompactTableCell(val, dec)}</span>
                                    <button
                                      type="button"
                                      className={`an-yoy-arrow-btn ${yoy >= 0 ? "up" : "down"}${isRevealed ? " is-revealed" : ""}`}
                                      onClick={() => toggleCompMetricPct(m.metric)}
                                      aria-expanded={isRevealed}
                                      aria-label={`${m.metric}: ${yoy >= 0 ? "increased" : "decreased"} ${Math.abs(yoy).toFixed(1)}% vs ${prevSeasonLabel}. Click to ${isRevealed ? "hide" : "show"} percentage.`}
                                      title={
                                        isRevealed
                                          ? `${yoy >= 0 ? "+" : "-"}${Math.abs(yoy).toFixed(1)}% vs ${prevSeasonLabel} (click to hide)`
                                          : `Click to see % change vs ${prevSeasonLabel}`
                                      }
                                    >
                                      <span className="an-yoy-arrow" aria-hidden="true">
                                        {yoy >= 0 ? "▲" : "▼"}
                                      </span>
                                      {isRevealed && (
                                        <span className="an-yoy-pct">
                                          {yoy >= 0 ? "+" : "-"}
                                          {Math.abs(yoy).toFixed(1)}%
                                        </span>
                                      )}
                                    </button>
                                  </span>
                                ) : (
                                  fmtCompactTableCell(val, dec)
                                )}
                              </td>
                            );
                          })}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </section>

            {/* Variety-wise Performance */}
            <section className="an-card an-tone-green an-card-row4">
              <div className="an-card-head">
                <div className="an-card-title">
                  <Sprout size={15} className="an-icon-green" />
                  <span>Variety Performance</span>
                </div>
                <div className="an-card-controls">
                  {data?.variety_performance?.total_varieties > 0 && (
                    <span className="an-pill-highlight green">
                      {data.variety_performance.total_varieties} Varieties
                    </span>
                  )}
                  <button
                    type="button"
                    className="an-expand-btn"
                    onClick={() => setExpandedCard("variety_performance")}
                    title="Expand Variety Performance"
                    aria-label="Expand Variety Performance"
                  >
                    <Maximize2 size={14} />
                  </button>
                </div>
              </div>

              <div className="an-table-frame">
                <table className="an-table">
                  <thead>
                    <tr>
                      <th>Variety</th>
                      <th className="num">Area (Acres)</th>
                      <th className="num">Crushed</th>
                      <th className="num">Yield</th>
                      <th className="num">Share</th>
                    </tr>
                  </thead>
                  <tbody>
                    {varietyRows.map((v) => (
                      <tr key={v.variety} className={v.variety === "Others" ? "others-row" : ""}>
                        <td className="strong-cell">{v.variety}</td>
                        <td className="num">{fmtNum(v.area_acres, 0)}</td>
                        <td className="num" title={v.crushed_mt > 0 ? `${fmtNum(v.crushed_mt, 0)} MT` : ""}>
                          {v.crushed_mt > 0 ? fmtCompactTableCell(v.crushed_mt, 0) : "—"}
                        </td>
                        <td className="num">{v.yield_ta > 0 ? v.yield_ta.toFixed(1) : "—"}</td>
                        <td className="num strong-cell">{v.share_pct.toFixed(1)}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>

            {/* Crop Loan & Support / Ops Spend Overview */}
            <section className="an-card an-tone-purple an-card-row4">
              <div className="an-card-head">
                <div className="an-card-title">
                  <Wallet size={15} className="an-icon-purple" />
                  <span>{supportMode === "financing" ? "Crop Loan & Support" : "Ops Spend"}</span>
                </div>
                <div className="an-card-controls">
                  <div className="an-seg-group compact">
                    <button
                      type="button"
                      className={supportMode === "financing" ? "active" : ""}
                      onClick={() => setSupportMode("financing")}
                    >
                      Financing
                    </button>
                    <button
                      type="button"
                      className={supportMode === "ops_spend" ? "active" : ""}
                      onClick={() => setSupportMode("ops_spend")}
                    >
                      Ops Spend
                    </button>
                  </div>
                  <button
                    type="button"
                    className="an-expand-btn"
                    onClick={() => setExpandedCard("support_overview")}
                    title={supportMode === "financing" ? "Expand Crop Loan & Support" : "Expand Ops Spend"}
                    aria-label={supportMode === "financing" ? "Expand Crop Loan & Support" : "Expand Ops Spend"}
                  >
                    <Maximize2 size={14} />
                  </button>
                </div>
              </div>

              {supportDonutOption ? (
                <div className="an-donut-split">
                  <div className="an-donut-canvas">
                    <ReactECharts
                      option={supportDonutOption}
                      notMerge
                      style={{ height: 170, width: "100%" }}
                    />
                  </div>
                  <div className="an-donut-legend">
                    {supportItems.map((it, idx) => (
                      <div className="an-legend-row" key={it.name}>
                        <span
                          className="an-legend-dot"
                          style={{ backgroundColor: SUPPORT_COLORS[idx % SUPPORT_COLORS.length] }}
                        />
                        <span className="an-legend-name" title={it.name}>{it.name}</span>
                        <span className="an-legend-pct">{it.pct}%</span>
                        <span className="an-legend-val">
                          {supportMode === "financing"
                            ? `${fmtNum(it.acres, 0)} Acres`
                            : `₹ ${Number(it.amount_cr).toFixed(1)} Cr`}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              ) : (
                <div className="an-empty-box compact">No operational spend recorded yet</div>
              )}
            </section>
          </div>
        </div>
      )}

      {/* Full Unit / Division Details Modal */}
      {divModalOpen && typeof document !== "undefined" && createPortal(
        <div
          className="an-modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label={isUnitMode ? "All Units Performance" : "All Divisions Performance"}
          onClick={() => setDivModalOpen(false)}
        >
          <div className="an-modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="an-modal-head">
              <div>
                <h3>
                  All {isUnitMode ? "Units" : "Divisions"} Performance — Season {data?.filters?.season_label}
                </h3>
                <p>
                  {sortedModalDivisions.length} {isUnitMode ? "units" : "divisions"} matching current filters
                </p>
              </div>
              <div className="an-modal-actions">
                <div className="an-modal-search">
                  <Search size={14} />
                  <input
                    type="text"
                    placeholder={isUnitMode ? "Search unit..." : "Search division or unit..."}
                    value={divSearch}
                    onChange={(e) => setDivSearch(e.target.value)}
                  />
                </div>
                <button
                  type="button"
                  className="an-modal-close"
                  onClick={() => setDivModalOpen(false)}
                  aria-label="Close modal"
                >
                  <X size={18} />
                </button>
              </div>
            </div>

            <div className="an-modal-table-wrap">
              <table className="an-table an-modal-table">
                <thead>
                  <tr>
                    <th>#</th>
                    <th>{isUnitMode ? "Code" : "Unit"}</th>
                    <th>
                      <button type="button" className="an-sort-th" onClick={() => toggleDivSort("division")}>
                        {isUnitMode ? "Unit" : "Division"} <ArrowUpDown size={12} />
                      </button>
                    </th>
                    <th className="num">
                      <button type="button" className="an-sort-th" onClick={() => toggleDivSort("registered_area")}>
                        Registered (Acres) <ArrowUpDown size={12} />
                      </button>
                    </th>
                    <th className="num">
                      <button type="button" className="an-sort-th" onClick={() => toggleDivSort("farmers")}>
                        Farmers <ArrowUpDown size={12} />
                      </button>
                    </th>
                    <th className="num">
                      <button type="button" className="an-sort-th" onClick={() => toggleDivSort("harvested_area")}>
                        Surveyed (Acres) <ArrowUpDown size={12} />
                      </button>
                    </th>
                    <th className="num">
                      <button type="button" className="an-sort-th" onClick={() => toggleDivSort("cane_crushed_mt")}>
                        Crushed (MT) <ArrowUpDown size={12} />
                      </button>
                    </th>
                    <th className="num">
                      <button type="button" className="an-sort-th" onClick={() => toggleDivSort("yield_ta")}>
                        Yield (T/Acre) <ArrowUpDown size={12} />
                      </button>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {sortedModalDivisions.map((div) => (
                    <tr key={`${div.unit_code}-${div.division}`}>
                      <td>{div.rank}</td>
                      <td>
                        <span className="an-unit-pill">{div.unit_code}</span>
                      </td>
                      <td className="strong-cell">{div.division}</td>
                      <td className="num">{fmtNum(div.registered_area, 0)}</td>
                      <td className="num">{fmtNum(div.farmers, 0)}</td>
                      <td className="num">{fmtNum(div.harvested_area, 0)}</td>
                      <td className="num strong-cell">{fmtNum(div.cane_crushed_mt, 0)}</td>
                      <td className="num">{Number(div.yield_ta || 0).toFixed(1)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>,
        document.body
      )}

      {/* Individual Box Expand Modal */}
      {expandedCard && data && typeof document !== "undefined" && createPortal(
        <div
          className="an-modal-backdrop"
          role="dialog"
          aria-modal="true"
          aria-label="Expanded Performance Analytics Card"
          onClick={() => setExpandedCard(null)}
        >
          <div className="an-modal-card an-expand-modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="an-modal-head">
              <div>
                <h3>
                  {expandedCard === "banner" && (isFyMode ? "Financial Year Progress & Target Achievement" : "Season Progress & Target Achievement")}
                  {expandedCard === "trend" && "Cane Crushing Trend"}
                  {expandedCard === "funnel" && "Cane Conversion Funnel"}
                  {expandedCard === "insights" && "Key Insights"}
                  {expandedCard === "target_vs_actual" && `Target vs Actual — ${data?.target_vs_actual?.season_label || ""}`}
                  {expandedCard === "balance_disposal" && "Balance Area / Disposal Type"}
                  {expandedCard === "season_comparison" && (isFyMode ? "Financial Year Performance Comparison" : "Season Performance Comparison")}
                  {expandedCard === "variety_performance" && "Variety Performance"}
                  {expandedCard === "support_overview" &&
                    (supportMode === "financing" ? "Crop Loan & Support" : "Ops Spend Overview")}
                </h3>
                <p>
                  {isFyMode ? "FY" : "Season"} {data?.filters?.season_label || filters.year} • {data?.filters?.unit_label || "All Units"} •{" "}
                  {data?.filters?.active_period_label || (isFyMode ? "Full FY" : "Full Season")}
                </p>
              </div>
              <div className="an-modal-actions">
                {expandedCard === "trend" && (
                  <>
                    <div className="an-seg-group" role="tablist" aria-label="Expanded Metric">
                      {TREND_METRICS.map((m) => (
                        <button
                          key={m.key}
                          type="button"
                          className={trendMetric === m.key ? "active" : ""}
                          onClick={() => handleTrendMetricChange(m.key)}
                        >
                          {m.label}
                        </button>
                      ))}
                    </div>
                    <div className="an-seg-group compact" role="tablist" aria-label="Expanded Granularity">
                      {TREND_GRANULARITIES.map((g) => {
                        const isDisabled = trendMetric === "recovery" && g.key !== "yearly";
                        return (
                          <button
                            key={g.key}
                            type="button"
                            disabled={isDisabled}
                            title={isDisabled ? "Sugar Recovery is available at Yearly level only" : g.label}
                            className={trendGranularity === g.key ? "active" : ""}
                            onClick={() => setTrendGranularity(g.key)}
                          >
                            {g.label}
                          </button>
                        );
                      })}
                    </div>
                  </>
                )}
                {expandedCard === "support_overview" && (
                  <div className="an-seg-group compact">
                    <button
                      type="button"
                      className={supportMode === "financing" ? "active" : ""}
                      onClick={() => setSupportMode("financing")}
                    >
                      Financing
                    </button>
                    <button
                      type="button"
                      className={supportMode === "ops_spend" ? "active" : ""}
                      onClick={() => setSupportMode("ops_spend")}
                    >
                      Ops Spend
                    </button>
                  </div>
                )}
                <button
                  type="button"
                  className="an-modal-close"
                  onClick={() => setExpandedCard(null)}
                  aria-label="Close expanded view"
                >
                  <X size={18} />
                </button>
              </div>
            </div>

            <div className="an-expand-modal-body">
              {expandedCard === "banner" && (
                <div className="an-expand-banner-stack">
                  <div className="an-expand-banner-grid">
                    <div className="an-expand-panel">
                      <div className="an-progress-head">
                        <div className="an-card-title">
                          <span>{isFyMode ? "Financial Year Progress" : "Season Progress"}</span>
                          <span className="an-cycle-badge">
                            {quarterTabs[0]?.short || (isFyMode ? "Apr–Mar" : "Oct–Sep")}
                          </span>
                          {sp?.subtitle && <span className="an-sub-inline">{sp.subtitle}</span>}
                        </div>
                        <div className="an-progress-right-controls">
                          <div className="an-seg-group compact an-quarter-pills" role="tablist" aria-label="Expanded Quarter Selection">
                            {quarterTabs.map((q) => (
                              <button
                                key={q.key}
                                type="button"
                                role="tab"
                                aria-selected={filters.period === q.key}
                                className={filters.period === q.key ? "active" : ""}
                                onClick={() => handleFilterChange("period", q.key)}
                                title={q.full_label}
                              >
                                {q.key === "FULL" ? "All" : `${q.label} (${q.short})`}
                              </button>
                            ))}
                          </div>
                          <span className="an-progress-badge">
                            {sp?.elapsed_days || 0} / {sp?.total_days || 365} Days ({sp?.progress_pct ?? 0}%)
                          </span>
                        </div>
                      </div>
                      <div className="an-progress-track-wrap">
                        <div className="an-progress-track">
                          <div
                            className="an-progress-fill"
                            style={{ width: `${Math.max(2, Math.min(100, sp?.progress_pct || 0))}%` }}
                          >
                            <span className="an-progress-knob" />
                          </div>
                        </div>
                        <div className="an-progress-ticks">
                          <span>0%</span>
                          <span>25%</span>
                          <span>50%</span>
                          <span>75%</span>
                          <span>100%</span>
                        </div>
                      </div>
                    </div>
                    <div className="an-expand-panel an-expand-target-panel">
                      <div className="an-target-top">
                        <div className="an-target-icon">
                          <TargetArrowIcon size={32} />
                        </div>
                        <div className="an-target-metrics">
                          <div className="an-target-label">
                            <span>Target Achievement</span>
                            {filters.period !== "FULL" && ta?.period_label && (
                              <span className="an-target-period-pill">{ta.period_label}</span>
                            )}
                            {ta?.target_acres > 0 && (
                              <small>
                                {fmtNum(ta.actual_acres, 0)} / {fmtNum(ta.target_acres, 0)} Acres
                              </small>
                            )}
                          </div>
                          <div className="an-target-value-row">
                            <strong>{Number(ta?.achievement_pct || 0).toFixed(1)}%</strong>
                            {ta?.delta_pct != null && (
                              <span className={`an-delta ${ta.delta_pct >= 0 ? "up" : "down"}`}>
                                {ta.delta_pct >= 0 ? "▲" : "▼"} {ta.delta_pct >= 0 ? "+" : ""}
                                {Number(ta.delta_pct).toFixed(1)}%
                                <small>vs {ta.prev_season_label}</small>
                              </span>
                            )}
                          </div>
                        </div>
                      </div>
                    </div>
                  </div>

                  {quarterStats.length > 0 && (
                    <div className="an-modal-table-wrap">
                      <table className="an-table an-modal-table">
                        <thead>
                          <tr>
                            <th>Quarter</th>
                            <th>Months</th>
                            <th className="num">Active Days</th>
                            <th className="num">Progress</th>
                            <th className="num">Target (Acres)</th>
                            <th className="num">Registered (Acres)</th>
                            <th className="num">Target Achieved</th>
                            <th className="num">Crushed (MT)</th>
                          </tr>
                        </thead>
                        <tbody>
                          {quarterStats.map((qs) => (
                            <tr
                              key={qs.key}
                              className={filters.period === qs.key ? "an-active-quarter-row" : ""}
                              onClick={() => handleFilterChange("period", filters.period === qs.key ? "FULL" : qs.key)}
                              style={{ cursor: "pointer" }}
                            >
                              <td className="strong-cell">{qs.label}</td>
                              <td>{qs.short}</td>
                              <td className="num">{qs.active_days ?? 0}d</td>
                              <td className="num">{formatQuarterProgressPct(qs.progress_pct)}</td>
                              <td className="num">{fmtNum(qs.target_acres, 0)}</td>
                              <td className="num">{fmtNum(qs.actual_acres, 0)}</td>
                              <td className="num">
                                <span className={`an-ach-pill ${achievementTone(qs.achievement_pct)}`}>
                                  {Number(qs.achievement_pct || 0).toFixed(1)}%
                                </span>
                              </td>
                              <td className="num strong-cell">{fmtNum(qs.crushed_mt, 0)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              )}

              {expandedCard === "trend" && (
                <div>
                  {trendMetric === "recovery" && (
                    <div className="an-recovery-banner">
                      Company-wide Annual Report benchmark (Sugar_Data.xlsx)
                    </div>
                  )}
                  {activeTrendPoints.length > 0 && trendExpandedChartOption ? (
                    <div className="an-expand-chart">
                      <ReactECharts
                        option={trendExpandedChartOption}
                        notMerge
                        style={{ height: 380, width: "100%" }}
                      />
                    </div>
                  ) : (
                    <div className="an-empty-box">
                      <p>No weighments for Season {data?.filters?.season_label} in this window.</p>
                    </div>
                  )}
                </div>
              )}

              {expandedCard === "funnel" && (
                <div className="an-expand-split">
                  <div className="an-expand-funnel-left">
                    <FunnelSvgChart stages={funnelStages} isDark={isDark} expanded />
                  </div>
                  <div className="an-modal-table-wrap">
                    <table className="an-table an-modal-table">
                      <thead>
                        <tr>
                          <th>Stage</th>
                          <th className="num">Area (Acres)</th>
                          <th className="num">Step Conv.</th>
                          <th>Detail</th>
                        </tr>
                      </thead>
                      <tbody>
                        {funnelStages.map((s) => (
                          <tr key={s.key}>
                            <td className="strong-cell">{s.label}</td>
                            <td className="num strong-cell">{fmtNum(s.value, 0)}</td>
                            <td className="num">{s.conversion_pct != null ? `${s.conversion_pct}%` : "Base"}</td>
                            <td>{s.sub_detail}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {expandedCard === "insights" && (
                <div className="an-expand-insights-wrap">
                  <div className="an-insights-list">
                    {insights.map((ins, idx) => (
                      <div key={idx} className={`an-insight-item tone-${ins.type || "info"}`}>
                        <div className={`an-insight-icon tone-${ins.type || "info"}`}>
                          {ins.type === "up" ? (
                            <TrendingUp size={15} />
                          ) : ins.type === "down" ? (
                            <TrendingDown size={15} />
                          ) : (
                            <Info size={15} />
                          )}
                        </div>
                        <div className="an-insight-copy">
                          <strong>{ins.headline}</strong>
                          <span>{ins.detail}</span>
                        </div>
                      </div>
                    ))}
                  </div>
                  {onRunPrompt && (
                    <button
                      type="button"
                      className="an-ask-ai-link"
                      onClick={() => {
                        setExpandedCard(null);
                        onRunPrompt(
                          `Give a detailed breakdown for ${isFyMode ? "financial year" : "season"} ${data?.filters?.season_label || filters.year}` +
                            (filters.unit !== "ALL" ? ` in unit ${filters.unit}` : "") +
                            (filters.division !== "ALL" ? ` for division ${filters.division}` : "") +
                            " covering target gap, yield drivers, and standing balance area."
                        );
                      }}
                    >
                      <span>Explore deeper in AI Chat</span>
                      <ArrowRight size={14} />
                    </button>
                  )}
                </div>
              )}

              {expandedCard === "target_vs_actual" && (
                <div className="an-modal-table-wrap">
                  <table className="an-table an-modal-table">
                    <thead>
                      <tr>
                        <th>Metric</th>
                        <th className="num">Actual (Acres)</th>
                        <th className="num">Target (Acres)</th>
                        <th className="num">Achieved</th>
                      </tr>
                    </thead>
                    <tbody>
                      {tvaRows.map((row) => (
                        <tr key={row.metric}>
                          <td className="strong-cell">{row.metric}</td>
                          <td className="num">{fmtNum(row.actual, 0)}</td>
                          <td className="num">{fmtNum(row.target, 0)}</td>
                          <td className="num">
                            <span className={`an-ach-pill ${achievementTone(row.achievement_pct)}`}>
                              {Number(row.achievement_pct || 0).toFixed(1)}%
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {expandedCard === "balance_disposal" && (
                disposalDonutOption ? (
                  <div className="an-expand-split">
                    <div className="an-expand-donut-canvas">
                      <ReactECharts
                        option={disposalDonutOption}
                        notMerge
                        style={{ height: 270, width: "100%" }}
                      />
                    </div>
                    <div className="an-donut-legend">
                      {dispItems.map((it) => (
                        <div className="an-legend-row" key={it.name}>
                          <span
                            className="an-legend-dot"
                            style={{ backgroundColor: DISPOSAL_COLORS[it.key] || "#94a3b8" }}
                          />
                          <span className="an-legend-name">{it.name}</span>
                          <span className="an-legend-pct">{it.pct}%</span>
                          <span className="an-legend-val">{fmtNum(it.acres, 0)} Acres</span>
                        </div>
                      ))}
                    </div>
                  </div>
                ) : (
                  <div className="an-empty-box compact">No disposal records found</div>
                )
              )}

              {expandedCard === "season_comparison" && (
                <div className="an-modal-table-wrap">
                  <table className="an-table an-modal-table">
                    <thead>
                      <tr>
                        <th>Metric</th>
                        {compSeasons.map((s) => (
                          <th key={s.season} className="num">{s.label}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {compMetrics.map((m) => {
                        const yoy = getCompYoYChange(m);
                        const dec = m.decimals || 0;
                        const isRevealed = Boolean(revealedCompMetrics[m.metric]);
                        const lastIdx = (m.values?.length || 1) - 1;
                        const prevSeasonLabel = compSeasons[lastIdx - 1]?.label || "previous season";
                        return (
                          <tr key={m.metric}>
                            <td className="strong-cell">{m.metric}</td>
                            {(m.values || []).map((val, idx) => {
                              const isLatest = idx === lastIdx;
                              return (
                                <td
                                  key={idx}
                                  className={`num ${isLatest ? "strong-cell" : ""}`}
                                >
                                  {isLatest && yoy != null ? (
                                    <span className="an-comp-val-wrap">
                                      <span>{fmtNum(val, dec)}</span>
                                      <button
                                        type="button"
                                        className={`an-yoy-arrow-btn ${yoy >= 0 ? "up" : "down"}${isRevealed ? " is-revealed" : ""}`}
                                        onClick={() => toggleCompMetricPct(m.metric)}
                                        aria-expanded={isRevealed}
                                        aria-label={`${m.metric}: ${yoy >= 0 ? "increased" : "decreased"} ${Math.abs(yoy).toFixed(1)}% vs ${prevSeasonLabel}. Click to ${isRevealed ? "hide" : "show"} percentage.`}
                                        title={
                                          isRevealed
                                            ? `${yoy >= 0 ? "+" : "-"}${Math.abs(yoy).toFixed(1)}% vs ${prevSeasonLabel} (click to hide)`
                                            : `Click to see % change vs ${prevSeasonLabel}`
                                        }
                                      >
                                        <span className="an-yoy-arrow" aria-hidden="true">
                                          {yoy >= 0 ? "▲" : "▼"}
                                        </span>
                                        {isRevealed && (
                                          <span className="an-yoy-pct">
                                            {yoy >= 0 ? "+" : "-"}
                                            {Math.abs(yoy).toFixed(1)}%
                                          </span>
                                        )}
                                      </button>
                                    </span>
                                  ) : (
                                    fmtNum(val, dec)
                                  )}
                                </td>
                              );
                            })}
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}

              {expandedCard === "variety_performance" && (
                <div className="an-modal-table-wrap">
                  <table className="an-table an-modal-table">
                    <thead>
                      <tr>
                        <th>Variety</th>
                        <th className="num">Area (Acres)</th>
                        <th className="num">Cane Crushed (MT)</th>
                        <th className="num">Yield (T/Acre)</th>
                        <th className="num">Share (%)</th>
                      </tr>
                    </thead>
                    <tbody>
                      {varietyRows.map((v) => (
                        <tr key={v.variety} className={v.variety === "Others" ? "others-row" : ""}>
                          <td className="strong-cell">{v.variety}</td>
                          <td className="num">{fmtNum(v.area_acres, 0)}</td>
                          <td className="num">{v.crushed_mt > 0 ? fmtNum(v.crushed_mt, 0) : "—"}</td>
                          <td className="num">{v.yield_ta > 0 ? v.yield_ta.toFixed(1) : "—"}</td>
                          <td className="num strong-cell">{v.share_pct.toFixed(1)}%</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}

              {expandedCard === "support_overview" && (
                supportDonutOption ? (
                  <div className="an-expand-split">
                    <div className="an-expand-donut-canvas">
                      <ReactECharts
                        option={supportDonutOption}
                        notMerge
                        style={{ height: 270, width: "100%" }}
                      />
                    </div>
                    <div className="an-donut-legend">
                      {supportItems.map((it, idx) => (
                        <div className="an-legend-row" key={it.name}>
                          <span
                            className="an-legend-dot"
                            style={{ backgroundColor: SUPPORT_COLORS[idx % SUPPORT_COLORS.length] }}
                          />
                          <span className="an-legend-name">{it.name}</span>
                          <span className="an-legend-pct">{it.pct}%</span>
                          <span className="an-legend-val">
                            {supportMode === "financing"
                              ? `${fmtNum(it.acres, 0)} Acres`
                              : `₹ ${Number(it.amount_cr).toFixed(2)} Cr`}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                ) : (
                  <div className="an-empty-box compact">No operational spend recorded yet</div>
                )
              )}
            </div>
          </div>
        </div>,
        document.body
      )}
      </div>
    </div>
  );
}

export default AnalyticsView;
