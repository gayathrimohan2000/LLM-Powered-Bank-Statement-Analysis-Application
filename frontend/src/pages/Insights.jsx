import { useState } from "react";
import PageIcon from "@mui/icons-material/AutoAwesomeRounded";
import {
  Alert, Box, Button, Grid2 as Grid, Paper, Stack, Table, TableBody, TableCell, TableHead, TableRow, Typography,
} from "@mui/material";
import { alpha } from "@mui/material/styles";
import InfoIcon from "@mui/icons-material/InfoOutlined";
import GoodIcon from "@mui/icons-material/TrendingUpRounded";
import WarnIcon from "@mui/icons-material/WarningAmberRounded";
import TxnIcon from "@mui/icons-material/ReceiptLongRounded";
import InIcon from "@mui/icons-material/SouthWestRounded";
import OutIcon from "@mui/icons-material/NorthEastRounded";
import SavingsIcon from "@mui/icons-material/SavingsRounded";
import PctIcon from "@mui/icons-material/PercentRounded";
import CashIcon from "@mui/icons-material/LocalAtmRounded";
import ReviewIcon from "@mui/icons-material/FactCheckRounded";
import SwapIcon from "@mui/icons-material/SwapHorizRounded";
import { TableCard } from "../components/bits";
import { BRAND } from "../theme";
import AutoAwesomeOutlinedIcon from "@mui/icons-material/AutoAwesomeOutlined";
import { useSelector } from "react-redux";
import api, { clean, errorText } from "../api/client";
import ScopeBar from "../components/ScopeBar";
import { ErrorAlert, Loading, PageHeader, StatCard } from "../components/common";
import { scopeParams } from "../store";

const SEVERITY = { info: "info", positive: "success", warning: "warning" };

const SEV_ICON = { info: InfoIcon, positive: GoodIcon, warning: WarnIcon };

function SmallTable({ title, columns, rows }) {
  if (!rows?.length) return null;
  return (
    <TableCard title={title}>
      <Table size="small">
        <TableHead><TableRow>{columns.map(([, l]) => <TableCell key={l} sx={{ textTransform: "capitalize" }}>{l}</TableCell>)}</TableRow></TableHead>
        <TableBody>
          {rows.map((r, i) => <TableRow key={i} hover>{columns.map(([k]) => <TableCell key={k} sx={{ fontVariantNumeric: "tabular-nums" }}>{String(r[k] ?? "")}</TableCell>)}</TableRow>)}
        </TableBody>
      </Table>
    </TableCard>
  );
}

export default function Insights() {
  const scope = useSelector((s) => s.scope);
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const run = async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await api.post("/insights", null, { params: clean(scopeParams(scope)) });
      setData(r.data);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  const f = data?.facts;
  return (
    <>
      <PageHeader icon={<PageIcon />} title="AI insights" subtitle="The database computes every figure; the local model only writes the narrative around them"
        actions={<Button variant="contained" startIcon={<AutoAwesomeOutlinedIcon />} onClick={run} disabled={busy}>Generate insights</Button>} />
      <ScopeBar />
      <ErrorAlert error={error} />
      {busy && <Loading label="Computing facts and asking the local model…" />}
      {!busy && !data && <Alert severity="info">Choose a scope and press “Generate insights”.</Alert>}
      {data && f?.empty && <Alert severity="info">No transactions in this scope.</Alert>}
      {data && !f?.empty && (
        <Stack spacing={2}>
          {data.error && <Alert severity="warning">{data.error}</Alert>}
          {data.narrative && (
            <Paper sx={{ overflow: "hidden" }}>
              <Box sx={{ p: { xs: 2.5, md: 3 }, color: "#fff", background: BRAND.sidebar, position: "relative", overflow: "hidden" }}>
                <Box sx={{ position: "absolute", width: 260, height: 260, borderRadius: "50%", background: BRAND.gradient, filter: "blur(80px)", opacity: 0.45, top: -120, right: -60 }} />
                <Stack direction="row" spacing={1} alignItems="center" sx={{ position: "relative", opacity: 0.75 }}>
                  <AutoAwesomeOutlinedIcon fontSize="small" /><Typography variant="caption" fontWeight={700} sx={{ letterSpacing: ".08em" }}>AI SUMMARY · {f.currency}</Typography>
                </Stack>
                <Typography sx={{ position: "relative", mt: 1, fontSize: { xs: 19, md: 23 }, fontWeight: 700, lineHeight: 1.35, maxWidth: 900 }}>{data.narrative.headline}</Typography>
              </Box>
              <Box sx={{ p: 2, display: "grid", gap: 1.5, gridTemplateColumns: { xs: "1fr", md: "1fr 1fr" } }}>
                {data.narrative.insights.map((i, k) => {
                  const sev = SEVERITY[i.severity] || "info";
                  const Icon = SEV_ICON[i.severity] || InfoIcon;
                  return (
                    <Stack key={k} direction="row" spacing={1.5} sx={{ p: 1.75, borderRadius: 3, border: 1, borderColor: "divider" }}>
                      <Box sx={{ width: 34, height: 34, borderRadius: 2.5, display: "grid", placeItems: "center", flexShrink: 0, color: `${sev}.main`,
                        bgcolor: (t) => alpha(t.palette[sev].main, 0.12) }}><Icon fontSize="small" /></Box>
                      <Box>
                        <Typography fontWeight={700} variant="body2">{i.title}</Typography>
                        <Typography variant="body2" color="text.secondary">{i.detail}</Typography>
                      </Box>
                    </Stack>
                  );
                })}
              </Box>
              <Typography variant="caption" color="text.secondary" sx={{ px: 2, pb: 2, display: "block" }}>
                Written by {data.model || "the local model"} from the computed facts below. Check the dashboards before acting on it.
              </Typography>
            </Paper>
          )}
          <Typography variant="h6" sx={{ fontSize: 17 }}>Computed facts · {f.currency}</Typography>
          <Grid container spacing={2}>
            {[["Transactions", f.transactions, <TxnIcon key="i" />, "#f59e0b"], ["Identified income", f.identified_income, <InIcon key="i" />, "#059669"],
              ["Identified expenses", f.identified_expenses, <OutIcon key="i" />, "#ea580c"], ["Net cash flow", f.net_cash_flow, <SavingsIcon key="i" />, "#4f46e5"],
              ["Savings rate", f.savings_rate, <PctIcon key="i" />, "#0ea5e9"], ["Cash withdrawals", f.cash_withdrawals, <CashIcon key="i" />, "#d97706"],
              ["Needing review", f.uncategorised_or_review, <ReviewIcon key="i" />, "#ef4444"], ["Confirmed own transfers", f.confirmed_own_transfers, <SwapIcon key="i" />, "#64748b"],
            ].map(([l, v, icon, accent]) => (
              <Grid key={l} size={{ xs: 6, md: 3 }}><StatCard label={l} value={v ?? "—"} icon={icon} accent={accent} /></Grid>
            ))}
          </Grid>
          {f.month_over_month && (
            <Alert severity="info">
              Expenses month over month: {Object.entries(f.month_over_month).map(([k, v]) => `${k.replace(/_/g, " ")}: ${v}`).join(" · ")}
            </Alert>
          )}
          {f.other_currencies?.length > 0 && <Alert severity="info">Also present, not included here: {f.other_currencies.join(", ")}.</Alert>}
          <Box sx={{ display: "grid", gap: 2, gridTemplateColumns: { xs: "1fr", lg: "1fr 1fr" } }}>
            <SmallTable title="Top expense categories" columns={[["category", "Category"], ["amount", "Amount"], ["share", "Share"]]} rows={f.top_expense_categories} />
            <SmallTable title="Largest debits" columns={Object.keys(f.largest_debits?.[0] || {}).map((k) => [k, k.replace(/_/g, " ")])} rows={f.largest_debits} />
            <SmallTable title="Recurring payments" columns={Object.keys(f.recurring_payments?.[0] || {}).map((k) => [k, k.replace(/_/g, " ")])} rows={f.recurring_payments} />
          </Box>
        </Stack>
      )}
    </>
  );
}
