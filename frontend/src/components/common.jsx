import { useCallback, useEffect, useRef, useState } from "react";
import { Alert, Box, Chip, CircularProgress, Paper, Stack, Tooltip, Typography } from "@mui/material";
import { alpha } from "@mui/material/styles";
import InfoOutlinedIcon from "@mui/icons-material/InfoOutlined";
import InboxOutlinedIcon from "@mui/icons-material/InboxOutlined";
import { useSelector } from "react-redux";
import api, { clean, errorText } from "../api/client";
import { STATUS_COLOR, label } from "../utils/format";
import { BRAND } from "../theme";

/** GET with loading/error state; refetches when url/params change, and when the open case or workspace changes
 * (they travel as X-Case-ID / X-Workspace-ID headers, so the URL alone does not reveal a switch). */
export function useApi(url, params, { enabled = true, interval = null, live = true } = {}) {
  const dataVersion = useSelector((s) => s.ui.dataVersion);
  const caseId = useSelector((s) => s.case.caseId);
  const workspaceId = useSelector((s) => s.auth.workspaceId);
  const [data, setData] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const key = JSON.stringify([url, params]);
  const context = `${workspaceId}|${caseId}`;
  const alive = useRef(true);
  const latest = useRef(0); // only the newest request may update state: a slow reply from the previous case is dropped
  const shownContext = useRef(context);
  if (shownContext.current !== context) {
    // Another case/workspace: never show the previous one's data, not even for one render.
    shownContext.current = context;
    setData(null);
    setError(null);
  }
  const load = useCallback(async (silent = false) => {
    if (!enabled || !url) return;
    const req = ++latest.current;
    if (!silent) setLoading(true);
    try {
      const r = await api.get(url, { params: clean(params) });
      if (alive.current && req === latest.current) {
        setData(r.data);
        setError(null);
      }
    } catch (e) {
      if (alive.current && req === latest.current) setError(errorText(e));
    } finally {
      if (alive.current && req === latest.current) setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, enabled, context]);
  useEffect(() => {
    alive.current = true;
    load();
    let t;
    if (interval) t = setInterval(() => load(true), interval);
    return () => {
      alive.current = false;
      clearInterval(t);
    };
  }, [load, interval]);
  // Live refresh: when the workspace's data changes (job progress, AI results, edits elsewhere), refetch quietly.
  const seen = useRef(dataVersion);
  useEffect(() => {
    if (!live || seen.current === dataVersion) return;
    seen.current = dataVersion;
    load(true);
  }, [dataVersion, live, load]);
  return { data, error, loading, reload: load, setData };
}

export function PageHeader({ title, subtitle, actions, icon }) {
  return (
    <Stack direction={{ xs: "column", md: "row" }} justifyContent="space-between" alignItems={{ md: "flex-end" }} spacing={{ xs: 1.5, md: 2 }} sx={{ mb: { xs: 2, md: 2.5 } }}>
      <Stack direction="row" spacing={{ xs: 1.25, md: 1.75 }} alignItems="center" sx={{ minWidth: 0 }}>
        {icon && (
          <Box sx={{ width: { xs: 38, md: 44 }, height: { xs: 38, md: 44 }, borderRadius: 3, display: "grid", placeItems: "center", flexShrink: 0, color: "#fff",
            background: BRAND.gradient, boxShadow: "0 8px 22px rgba(99,102,241,.3)" }}>{icon}</Box>
        )}
        <Box sx={{ minWidth: 0 }}>
          <Typography variant="h4" noWrap sx={{ fontSize: { xs: 21, md: 26 } }}>{title}</Typography>
          {subtitle && <Typography variant="body2" color="text.secondary" sx={{ mt: 0.25, maxWidth: 820, fontSize: { xs: 12.5, md: 14 } }}>{subtitle}</Typography>}
        </Box>
      </Stack>
      {actions && <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap>{actions}</Stack>}
    </Stack>
  );
}

/** KPI tile: label, big tabular value, optional icon chip (accent colour) and hint tooltip. */
export function StatCard({ label, value, icon, accent = "#6366f1", hint, sub }) {
  return (
    <Paper sx={{ p: 2.25, height: "100%", position: "relative", overflow: "hidden" }}>
      <Stack direction="row" justifyContent="space-between" alignItems="flex-start" spacing={1}>
        <Box sx={{ minWidth: 0 }}>
          <Stack direction="row" spacing={0.5} alignItems="center">
            <Typography variant="body2" color="text.secondary" fontWeight={500} noWrap>{label}</Typography>
            {hint && <Tooltip title={hint}><InfoOutlinedIcon sx={{ fontSize: 15, color: "text.disabled" }} /></Tooltip>}
          </Stack>
          <Typography sx={{ mt: 0.75, fontSize: { xs: 20, md: 24 }, fontWeight: 700, letterSpacing: "-0.02em", fontVariantNumeric: "tabular-nums",
            lineHeight: 1.2, wordBreak: "break-word" }}>{value}</Typography>
          {sub && <Typography variant="caption" color="text.secondary">{sub}</Typography>}
        </Box>
        {icon && (
          <Box sx={{ width: 40, height: 40, borderRadius: 2.5, display: "grid", placeItems: "center", flexShrink: 0,
            color: accent, bgcolor: alpha(accent, 0.12) }}>{icon}</Box>
        )}
      </Stack>
    </Paper>
  );
}

export function StatusChip({ value, size = "small" }) {
  const color = STATUS_COLOR[value] || "default";
  return (
    <Chip size={size} label={label(value)} color={color} variant="outlined"
      sx={{ fontWeight: 600, borderWidth: 0, bgcolor: (t) => (color === "default" ? t.palette.action.hover : alpha(t.palette[color].main, 0.12)),
        "&::before": { content: '""', width: 6, height: 6, borderRadius: "50%", bgcolor: "currentColor", ml: 1, mr: -0.25 } }} />
  );
}

export function EmptyState({ title, children, icon }) {
  return (
    <Paper sx={{ p: { xs: 4, md: 6 }, textAlign: "center" }}>
      <Box sx={{ width: 64, height: 64, mx: "auto", mb: 2, borderRadius: "50%", display: "grid", placeItems: "center",
        color: "primary.main", bgcolor: (t) => alpha(t.palette.primary.main, 0.1) }}>
        {icon || <InboxOutlinedIcon fontSize="large" />}
      </Box>
      <Typography variant="h6" gutterBottom>{title}</Typography>
      <Typography variant="body2" color="text.secondary" component="div">{children}</Typography>
    </Paper>
  );
}

export function Loading({ label: text = "Loading…" }) {
  return (
    <Stack direction="row" spacing={1.5} alignItems="center" sx={{ p: 3, color: "text.secondary" }}>
      <CircularProgress size={20} thickness={5} />
      <Typography variant="body2">{text}</Typography>
    </Stack>
  );
}

export function ErrorAlert({ error }) {
  return error ? <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert> : null;
}
