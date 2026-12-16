import { useState } from "react";
import Chart from "react-apexcharts";
import { Box, IconButton, Paper, Stack, Table, TableBody, TableCell, TableHead, TableRow, Tooltip, Typography } from "@mui/material";
import TableChartOutlinedIcon from "@mui/icons-material/TableChartOutlined";
import InsertChartOutlinedIcon from "@mui/icons-material/InsertChartOutlined";
import { useSelector } from "react-redux";
import { SERIES, SURFACE, TEXT } from "../theme";
import { compact, money } from "../utils/format";

const isObj = (v) => v && typeof v === "object" && !Array.isArray(v);
/** Deep merge for Apex option objects (arrays and functions are replaced, not merged). */
export function mergeOptions(a, b) {
  if (!isObj(b)) return a;
  const out = { ...a };
  for (const [k, v] of Object.entries(b)) out[k] = isObj(v) && isObj(a?.[k]) ? mergeOptions(a[k], v) : v;
  return out;
}

/** Apex options following the data-viz method: fixed categorical order, thin marks, 4px rounded
 * data-ends, 2px surface gaps, 2px lines, recessive grid, legend only for >= 2 series, hover tooltips. */
export function chartOptions(mode, { type, categories, currency, horizontal = false, stacked = false, seriesCount = 1, colors, onClick, xType }) {
  const palette = colors || SERIES[mode];
  const isBar = type === "bar";
  const fmt = (v) => (currency === null ? Number(v).toLocaleString("en-IN") : money(v, currency));
  if (type === "donut") {
    return {
      chart: { type, background: "transparent", fontFamily: "inherit", foreColor: TEXT[mode].secondary, animations: { enabled: false },
        events: onClick ? { dataPointSelection: (_e, _c, cfg) => onClick(cfg.dataPointIndex) } : {} },
      theme: { mode }, colors: palette, labels: categories, legend: { show: false }, dataLabels: { enabled: false },
      stroke: { width: 2, colors: [SURFACE[mode]] },
      plotOptions: { pie: { expandOnClick: false, donut: { size: "72%", labels: { show: true,
        name: { offsetY: 22, color: TEXT[mode].secondary, fontSize: "12px" },
        value: { offsetY: -14, fontSize: "20px", fontWeight: 700, color: TEXT[mode].primary, formatter: (v) => (currency === null ? v : compact(v)) },
        total: { show: true, showAlways: true, label: "Total", color: TEXT[mode].secondary, fontSize: "12px",
          formatter: (w) => { const t = w.globals.seriesTotals.reduce((a, b) => a + b, 0); return currency === null ? t : compact(t); } } } } } },
      tooltip: { theme: mode, y: { formatter: fmt } },
      states: { hover: { filter: { type: "darken", value: 0.9 } }, active: { filter: { type: "none" } } },
    };
  }
  return {
    chart: {
      type, stacked, toolbar: { show: false }, zoom: { enabled: false }, background: "transparent", fontFamily: "inherit",
      foreColor: TEXT[mode].secondary, animations: { enabled: false }, sparkline: { enabled: false },
      events: onClick ? { dataPointSelection: (_e, _c, cfg) => onClick(cfg.dataPointIndex, cfg.seriesIndex) } : {},
    },
    theme: { mode },
    colors: palette,
    stroke: isBar ? { show: true, width: 2, colors: [SURFACE[mode]] } : { width: 2, curve: "straight" },
    fill: type === "area" ? { type: "solid", opacity: 0.14 } : { opacity: 1 },
    plotOptions: { bar: { horizontal, borderRadius: 4, borderRadiusApplication: "end", borderRadiusWhenStacked: "last",
      columnWidth: "52%", barHeight: "62%" } },
    dataLabels: { enabled: false },
    markers: { size: 0, hover: { size: 5 }, strokeColors: SURFACE[mode], strokeWidth: 2 },
    legend: { show: seriesCount >= 2, position: "top", horizontalAlign: "right", labels: { colors: TEXT[mode].primary },
      markers: { size: 5, shape: "circle" }, itemMargin: { horizontal: 8 }, fontWeight: 600 },
    grid: { borderColor: mode === "light" ? "#edf0f5" : "#232a38", strokeDashArray: 4, padding: { left: 4, right: 8 },
      xaxis: { lines: { show: horizontal } }, yaxis: { lines: { show: !horizontal } } },
    xaxis: { type: xType || "category", categories: categories || [], labels: { formatter: horizontal ? (v) => compact(v) : undefined, trim: true,
      hideOverlappingLabels: true, rotate: -30, style: { fontSize: "11.5px" } }, axisBorder: { show: false }, axisTicks: { show: false },
      tooltip: { enabled: false } },
    yaxis: { labels: { formatter: horizontal ? undefined : (v) => compact(v), maxWidth: 180, style: { fontSize: "11.5px" } } },
    tooltip: { theme: mode, shared: type !== "bar" || stacked, intersect: false, y: { formatter: fmt } },
    states: { hover: { filter: { type: "darken", value: 0.9 } } },
  };
}

/** Card frame used by every chart and dashboard panel: title, subtitle, optional action and a table-view toggle. */
export function CardFrame({ title, subtitle, action, children, sx }) {
  return (
    <Paper sx={{ p: { xs: 2, md: 2.5 }, height: "100%", display: "flex", flexDirection: "column", ...sx }}>
      <Stack direction="row" justifyContent="space-between" alignItems="flex-start" spacing={1} sx={{ mb: 1.5 }}>
        <Box sx={{ minWidth: 0 }}>
          <Typography sx={{ fontWeight: 700, fontSize: 16, letterSpacing: "-0.01em" }}>{title}</Typography>
          {subtitle && <Typography variant="caption" color="text.secondary">{subtitle}</Typography>}
        </Box>
        {action}
      </Stack>
      <Box sx={{ flex: 1, minHeight: 0 }}>{children}</Box>
    </Paper>
  );
}

export function DataTable({ table, maxHeight }) {
  return (
    <Box sx={{ maxHeight, overflow: "auto" }}>
      <Table size="small" stickyHeader>
        <TableHead><TableRow>{table.columns.map((c, j) => <TableCell key={c} align={j ? "right" : "left"}>{c}</TableCell>)}</TableRow></TableHead>
        <TableBody>
          {table.rows.map((r, i) => (
            <TableRow key={i} hover>{r.map((v, j) => <TableCell key={j} align={j ? "right" : "left"} sx={{ fontVariantNumeric: "tabular-nums" }}>{v}</TableCell>)}</TableRow>
          ))}
        </TableBody>
      </Table>
    </Box>
  );
}

export default function ChartCard({ title, subtitle, type = "bar", series, categories, currency, height = 300, horizontal, stacked,
  table, onPointClick, xType, colors, empty, options, action, children }) {
  const mode = useSelector((s) => s.ui.mode);
  const [showTable, setShowTable] = useState(false);
  const isEmpty = empty ?? (!children && (!series?.length || (type === "donut" ? !series.some(Number) : series.every((s) => !s.data?.length))));
  const toggle = table && !isEmpty && (
    <Tooltip title={showTable ? "Show chart" : "Show data table"}>
      <IconButton size="small" onClick={() => setShowTable(!showTable)} aria-label="toggle table view" sx={{ border: 1, borderColor: "divider" }}>
        {showTable ? <InsertChartOutlinedIcon fontSize="small" /> : <TableChartOutlinedIcon fontSize="small" />}
      </IconButton>
    </Tooltip>
  );
  return (
    <CardFrame title={title} subtitle={subtitle} action={<Stack direction="row" spacing={1}>{action}{toggle}</Stack>}>
      {isEmpty ? (
        <Box sx={{ height, display: "grid", placeItems: "center", color: "text.secondary" }}>
          <Typography variant="body2">No data for this selection</Typography>
        </Box>
      ) : showTable ? (
        <DataTable table={table} maxHeight={height} />
      ) : children || (
        <Chart key={`${mode}-${type}-${series.length}`} type={type} height={height} series={series}
          options={mergeOptions(chartOptions(mode, { type, categories, currency, horizontal, stacked, seriesCount: series.length,
            onClick: onPointClick, xType, colors }), options)} />
      )}
    </CardFrame>
  );
}
