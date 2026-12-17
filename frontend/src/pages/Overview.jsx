import { useState } from "react";
import Chart from "react-apexcharts";
import { Box, Button, Chip, Divider, Grid2 as Grid, LinearProgress, Paper, Stack, Table, TableBody, TableCell, TableHead, TableRow, Tooltip,
  Typography } from "@mui/material";
import { alpha } from "@mui/material/styles";
import StatementIcon from "@mui/icons-material/DescriptionRounded";
import PeopleIcon from "@mui/icons-material/GroupsRounded";
import BankIcon from "@mui/icons-material/AccountBalanceRounded";
import TxnIcon from "@mui/icons-material/ReceiptLongRounded";
import AiIcon from "@mui/icons-material/AutoAwesomeRounded";
import ReviewIcon from "@mui/icons-material/FactCheckRounded";
import InIcon from "@mui/icons-material/SouthWestRounded";
import OutIcon from "@mui/icons-material/NorthEastRounded";
import SavingsIcon from "@mui/icons-material/SavingsRounded";
import SwapIcon from "@mui/icons-material/SwapVertRounded";
import InfoIcon from "@mui/icons-material/InfoOutlined";
import DashboardIcon from "@mui/icons-material/SpaceDashboardRounded";
import UploadIcon from "@mui/icons-material/CloudUploadRounded";
import ArrowIcon from "@mui/icons-material/ArrowForwardRounded";
import DownloadIcon from "@mui/icons-material/DownloadRounded";
import CasesIcon from "@mui/icons-material/WorkRounded";
import { download, errorText } from "../api/client";
import { useNavigate } from "react-router-dom";
import { useDispatch, useSelector } from "react-redux";
import ChartCard, { CardFrame } from "../components/ChartCard";
import { CategoryTag } from "../components/bits";
import ScopeBar, { BankAvatar } from "../components/ScopeBar";
import AccountCard from "../components/AccountCard";
import { EmptyState, ErrorAlert, Loading, PageHeader, StatusChip, useApi } from "../components/common";
import { scopeParams, setScope } from "../store";
import { SERIES, SURFACE, TEXT } from "../theme";
import { compact, date, money, num } from "../utils/format";
import { useCan } from "../utils/permissions";

const n = (v) => Number(v || 0);
const pct = (a, b) => (b ? Math.round((a / b) * 100) : 0);

/* ------------------------------------------------------------------ KPI tiles */

function Sparkline({ data, color, mode }) {
  if (!data || data.length < 2) return null;
  return (
    <Chart type="area" height={36} width="100%" series={[{ name: "v", data }]}
      options={{ chart: { sparkline: { enabled: true }, animations: { enabled: false }, background: "transparent" }, theme: { mode },
        stroke: { width: 2, curve: "smooth" }, colors: [color],
        fill: { type: "gradient", gradient: { shadeIntensity: 0, opacityFrom: 0.3, opacityTo: 0, stops: [0, 100] } },
        tooltip: { enabled: false } }} />
  );
}

function KpiCard({ label, value, icon, accent, hint, footer, spark, mode }) {
  return (
    <Paper sx={{ p: { xs: 1.25, sm: 1.75 }, height: "100%", display: "flex", flexDirection: "column", overflow: "hidden" }}>
      <Stack direction="row" spacing={1} alignItems="center">
        <Box sx={{ width: 28, height: 28, borderRadius: 2, "& svg": { fontSize: 17 }, display: "grid", placeItems: "center", color: accent, bgcolor: alpha(accent, 0.12) }}>{icon}</Box>
        <Typography variant="body2" color="text.secondary" fontWeight={600} noWrap sx={{ flex: 1 }}>{label}</Typography>
        {hint && <Tooltip title={hint}><InfoIcon sx={{ fontSize: 16, color: "text.disabled" }} /></Tooltip>}
      </Stack>
      <Typography sx={{ mt: 1, fontSize: { xs: 15.5, sm: 18, md: 21 }, fontWeight: 800, letterSpacing: "-0.03em", fontVariantNumeric: "tabular-nums", lineHeight: 1.15 }}>
        {value}
      </Typography>
      <Box sx={{ flex: 1, minHeight: 4 }} />
      {spark && <Box sx={{ mx: -1.75, mb: footer ? 0.25 : -1.75 }}><Sparkline data={spark} color={accent} mode={mode} /></Box>}
      {footer && <Box sx={{ mt: 0.75 }}>{footer}</Box>}
    </Paper>
  );
}

function Trend({ change, upIsGood }) {
  if (change === null) return null;
  const good = upIsGood ? change >= 0 : change <= 0;
  return (
    <Stack direction="row" spacing={1} alignItems="center">
      <Typography component="span" sx={{ fontSize: 12.5, fontWeight: 700, px: 0.9, py: 0.2, borderRadius: 5,
        color: good ? "success.main" : "error.main", bgcolor: (t) => alpha(good ? t.palette.success.main : t.palette.error.main, 0.1) }}>
        {change >= 0 ? "▲" : "▼"} {Math.abs(change)}%
      </Typography>
      <Typography variant="caption" color="text.secondary" noWrap sx={{ display: { xs: "none", sm: "block" } }}>latest month vs previous</Typography>
    </Stack>
  );
}

function MoneyKpis({ m, monthly, chartCur, mode }) {
  const own = m.currency === chartCur;
  const spark = (key) => (own ? monthly.map((x) => n(x[key])) : null);
  const rate = pct(n(m.net_cash_flow), n(m.income));
  const last = own && monthly.length > 1 ? monthly[monthly.length - 1] : null;
  const prev = last ? monthly[monthly.length - 2] : null;
  const change = (key) => (prev && n(prev[key]) ? Math.round(((n(last[key]) - n(prev[key])) / n(prev[key])) * 100) : null);
  return (
    <Grid container spacing={2}>
      <Grid size={{ xs: 6, lg: 3 }}>
        <KpiCard mode={mode} label="Income" value={money(m.income, m.currency)} icon={<InIcon fontSize="small" />} accent={SERIES[mode][2]}
          hint="Credits categorised as income (Salary, Business), excluding transfers between your own accounts"
          spark={spark("income")} footer={<Trend change={change("income")} upIsGood />} />
      </Grid>
      <Grid size={{ xs: 6, lg: 3 }}>
        <KpiCard mode={mode} label="Expenses" value={money(m.expenses, m.currency)} icon={<OutIcon fontSize="small" />} accent={SERIES[mode][1]}
          hint="Debits categorised as expenses (incl. EMIs), excluding own transfers, investments and cash withdrawals"
          spark={spark("expenses")} footer={<Trend change={change("expenses")} />} />
      </Grid>
      <Grid size={{ xs: 6, lg: 3 }}>
        <KpiCard mode={mode} label="Net savings" value={money(m.net_cash_flow, m.currency)} icon={<SavingsIcon fontSize="small" />} accent={SERIES[mode][0]}
          hint="Identified income minus identified expenses"
          footer={<>
            <Stack direction="row" justifyContent="space-between" sx={{ mb: 0.75 }}>
              <Typography variant="caption" color="text.secondary">Savings rate</Typography>
              <Typography variant="caption" fontWeight={700}>{n(m.income) ? `${rate}%` : "—"}</Typography>
            </Stack>
            <LinearProgress variant="determinate" value={Math.max(0, Math.min(100, rate))} color={rate >= 0 ? "primary" : "error"} sx={{ height: 6 }} />
          </>} />
      </Grid>
      <Grid size={{ xs: 6, lg: 3 }}>
        <KpiCard mode={mode} label="All money in − out" value={money(m.net_flow_all, m.currency)} icon={<SwapIcon fontSize="small" />} accent={SERIES[mode][6]}
          hint="Every credit minus every debit, including own-account transfers, loans and refunds"
          footer={<Stack spacing={0.5}>
            {[["Money in", m.total_credits], ["Money out", m.total_debits], ["Own transfers", m.internal_transfer_amount]].map(([l, v]) => (
              <Stack key={l} direction="row" justifyContent="space-between">
                <Typography variant="caption" color="text.secondary">{l}</Typography>
                <Typography variant="caption" fontWeight={700} sx={{ fontVariantNumeric: "tabular-nums" }}>{money(v, m.currency)}</Typography>
              </Stack>
            ))}
          </Stack>} />
      </Grid>
    </Grid>
  );
}

function CountStrip({ k, navigate }) {
  const canReview = useCan()("review");
  const items = [
    ["Bank accounts", num(k.bank_accounts), <BankIcon key="i" fontSize="small" />, "/accounts"],
    ["Statements", num(k.statements), <StatementIcon key="i" fontSize="small" />, "/statements"],
    ["People", num(k.individuals), <PeopleIcon key="i" fontSize="small" />, "/persons"],
    ["Transactions", num(k.transactions), <TxnIcon key="i" fontSize="small" />, "/transactions"],
    ["AI-categorised", `${pct(k.ai_categorized, k.transactions)}%`, <AiIcon key="i" fontSize="small" />, "/categories"],
    ["Pending reviews", num(k.pending_reviews), <ReviewIcon key="i" fontSize="small" />, canReview ? "/review" : null],
  ];
  return (
    <Paper sx={{ mt: 2, display: "grid", gridTemplateColumns: { xs: "repeat(2, 1fr)", sm: "repeat(3, 1fr)", lg: "repeat(6, 1fr)" }, overflow: "hidden" }}>
      {items.map(([l, v, icon, to], i) => (
        <Box key={l} onClick={() => to && navigate(to)} sx={{ px: 2, py: 1.25, cursor: to ? "pointer" : "default", borderLeft: { lg: i ? 1 : 0 }, borderColor: { lg: "divider" },
          "&:hover": to ? { bgcolor: "action.hover" } : {}, transition: "background .15s" }}>
          <Stack direction="row" spacing={1} alignItems="center"
            sx={{ color: l === "Pending reviews" && k.pending_reviews ? "warning.main" : "text.secondary" }}>
            {icon}<Typography variant="caption" fontWeight={600}>{l}</Typography>
          </Stack>
          <Typography sx={{ fontSize: 18, fontWeight: 800, mt: 0.25, fontVariantNumeric: "tabular-nums" }}>{v}</Typography>
        </Box>
      ))}
    </Paper>
  );
}

/* ------------------------------------------------------------------ bank details */

function AccountDetail({ a }) {
  const rows = [["Bank", a.bank_name], ["Account number", a.account_number_masked || "—"], ["Account type", a.account_type || "—"],
    ["Holders", a.holders.map((h) => `${h.full_name || "Unnamed"}${h.ownership_type ? ` (${h.ownership_type})` : ""}`).join(", ") || "—"],
    ["Branch", a.branch_name || "—"], ["IFSC", a.ifsc_code || "—"], ["Customer ID", a.customer_id || "—"], ["Currency", a.currency || "—"],
    ["Verification", (a.verification_status || "").replace(/_/g, " ")],
    ["Statement period", a.period_from ? `${date(a.period_from)} – ${date(a.period_to)}` : "—"],
    ["Total credits", money(a.total_credits, a.currency)], ["Total debits", money(a.total_debits, a.currency)]];
  return (
    <CardFrame title="Account details" subtitle="As read from the statements. A masked number is never treated as a complete identifier.">
      <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", sm: "1fr 1fr" }, columnGap: 3 }}>
        {rows.map(([l, v]) => (
          <Stack key={l} direction="row" justifyContent="space-between" spacing={2} sx={{ py: 1.1, borderBottom: 1, borderColor: "divider" }}>
            <Typography variant="body2" color="text.secondary">{l}</Typography>
            <Typography variant="body2" fontWeight={600} textAlign="right" sx={{ textTransform: l === "Verification" ? "capitalize" : "none" }}>{v}</Typography>
          </Stack>
        ))}
      </Box>
    </CardFrame>
  );
}

function BankSection({ params, scope, dispatch, navigate }) {
  const { data: accounts } = useApi("/dashboard/accounts-profile", { person_id: params.person_id, bank_id: params.bank_id, account_id: params.account_id });
  if (!accounts?.length) return null;
  const selectAccount = (a) => dispatch(setScope({ view: "account", bank_id: a.bank_id, account_id: a.account_id, statement_id: "" }));
  const title = scope.account_id ? "Selected account" : scope.bank_id ? `${accounts[0].bank_name} — accounts` : "Your bank accounts";
  return (
    <Box sx={{ mt: 3 }}>
      <Stack direction="row" spacing={1.25} alignItems="center" sx={{ mb: 1.5 }}>
        {scope.bank_id && <BankAvatar name={accounts[0].bank_name} size={30} />}
        <Typography variant="h6" sx={{ fontSize: 17 }}>{title}</Typography>
        {!scope.account_id && <Chip size="small" label={accounts.length} />}
        {!scope.account_id && accounts.length > 8 && (
          <Button size="small" endIcon={<ArrowIcon />} onClick={() => navigate("/accounts")} sx={{ ml: "auto !important" }}>View all {accounts.length}</Button>
        )}
      </Stack>
      {scope.account_id ? (
        <Grid container spacing={2}>
          <Grid size={{ xs: 12, md: 5, lg: 4 }}><AccountCard a={accounts[0]} selected /></Grid>
          <Grid size={{ xs: 12, md: 7, lg: 8 }}><AccountDetail a={accounts[0]} /></Grid>
        </Grid>
      ) : (
        <Box sx={{ display: "grid", gap: 2, gridAutoFlow: { xs: "column", sm: "row" }, gridAutoColumns: { xs: "86%", sm: "auto" },
          overflowX: { xs: "auto", sm: "visible" }, scrollSnapType: { xs: "x mandatory", sm: "none" }, "& > *": { scrollSnapAlign: "start" }, pb: { xs: 0.5, sm: 0 },
          gridTemplateColumns: { xs: "none", sm: "repeat(2, 1fr)", lg: "repeat(3, 1fr)", xl: "repeat(4, 1fr)" } }}>
          {accounts.slice(0, 8).map((a) => <AccountCard key={a.account_id} a={a} onClick={() => selectAccount(a)} />)}
        </Box>
      )}
    </Box>
  );
}

/* ------------------------------------------------------------------ panels */

function RankList({ items, cur, color, empty = "Nothing to show" }) {
  const max = Math.max(...items.map((x) => x.value), 1);
  if (!items.length) return <Typography variant="body2" color="text.secondary" sx={{ py: 4, textAlign: "center" }}>{empty}</Typography>;
  return (
    <Stack spacing={1.6}>
      {items.map((x, i) => (
        <Box key={`${x.label}-${i}`}>
          <Stack direction="row" justifyContent="space-between" spacing={1} sx={{ mb: 0.5 }}>
            <Stack direction="row" spacing={1} alignItems="center" sx={{ minWidth: 0 }}>
              <Typography variant="caption" color="text.disabled" fontWeight={700} sx={{ width: 16 }}>{i + 1}</Typography>
              <Typography variant="body2" fontWeight={600} noWrap>{x.label}</Typography>
            </Stack>
            <Typography variant="body2" fontWeight={700} sx={{ fontVariantNumeric: "tabular-nums", flexShrink: 0 }}>
              {cur === null ? num(x.value) : money(x.value, cur)}
              {x.sub && <Typography component="span" variant="caption" color="text.secondary"> · {x.sub}</Typography>}
            </Typography>
          </Stack>
          <Box sx={{ height: 6, borderRadius: 3, bgcolor: "action.hover", ml: 3 }}>
            <Box sx={{ height: 6, borderRadius: 3, width: `${(x.value / max) * 100}%`, bgcolor: color }} />
          </Box>
        </Box>
      ))}
    </Stack>
  );
}

function CoverageCard({ cov, mode, navigate }) {
  const canReview = useCan()("review");
  const total = Object.values(cov).reduce((a, b) => a + b, 0);
  const rows = [["AI — confident", cov.ai_confident, SERIES[mode][0]], ["Manually verified", cov.manually_verified, SERIES[mode][2]],
    ["Needs review", cov.needs_review, SERIES[mode][3]], ["Not categorised", cov.not_categorised, TEXT[mode].secondary]];
  const done = pct(cov.ai_confident + cov.manually_verified, total);
  return (
    <CardFrame title="Categorisation status" subtitle={`${num(total)} transactions in view`}
      action={canReview && cov.needs_review > 0 && <Button size="small" endIcon={<ArrowIcon />} onClick={() => navigate("/review")}>Review</Button>}>
      <Stack direction="row" alignItems="baseline" spacing={1}>
        <Typography sx={{ fontSize: 34, fontWeight: 800, letterSpacing: "-0.03em" }}>{done}%</Typography>
        <Typography variant="body2" color="text.secondary">categorised and ready</Typography>
      </Stack>
      <Stack direction="row" sx={{ height: 10, borderRadius: 5, overflow: "hidden", my: 2, gap: "2px" }}>
        {rows.filter((r) => r[1]).map(([l, v, col]) => (
          <Tooltip key={l} title={`${l}: ${v}`}><Box sx={{ width: `${(v / total) * 100}%`, bgcolor: col }} /></Tooltip>
        ))}
      </Stack>
      <Stack spacing={1.25}>
        {rows.map(([l, v, col]) => (
          <Stack key={l} direction="row" alignItems="center" spacing={1}>
            <Box sx={{ width: 10, height: 10, borderRadius: "50%", bgcolor: col }} />
            <Typography variant="body2" sx={{ flex: 1 }}>{l}</Typography>
            <Typography variant="body2" fontWeight={700} sx={{ fontVariantNumeric: "tabular-nums" }}>{num(v)}</Typography>
            <Typography variant="caption" color="text.secondary" sx={{ width: 38, textAlign: "right" }}>{pct(v, total)}%</Typography>
          </Stack>
        ))}
      </Stack>
    </CardFrame>
  );
}

function RecentTransactions({ params, navigate }) {
  const { data } = useApi("/transactions", { ...params, page_size: 8, sort: "date", order: "desc" });
  const items = data?.items || [];
  return (
    <CardFrame title="Recent transactions" subtitle="Latest activity in this view"
      action={<Button size="small" endIcon={<ArrowIcon />} onClick={() => navigate("/transactions")}>View all</Button>}>
      {!items.length ? <Typography variant="body2" color="text.secondary" sx={{ py: 4, textAlign: "center" }}>No transactions</Typography> : (
        <Box sx={{ overflowX: "auto", mx: -1 }}>
          <Table size="small" sx={{ tableLayout: "fixed", minWidth: 560 }}>
            <TableHead>
              <TableRow>
                <TableCell sx={{ width: 108 }}>Date</TableCell><TableCell>Description</TableCell>
                <TableCell sx={{ width: 150 }}>Category</TableCell><TableCell align="right" sx={{ width: 130 }}>Amount</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {items.map((t) => {
                const credit = t.transaction_type === "credit";
                return (
                  <TableRow key={t.transaction_id} hover>
                    <TableCell sx={{ whiteSpace: "nowrap", color: "text.secondary" }}>{date(t.transaction_date)}</TableCell>
                    <TableCell>
                      <Typography variant="body2" fontWeight={600} noWrap title={t.description}>{t.merchant_name || t.description}</Typography>
                      <Typography variant="caption" color="text.secondary" noWrap component="div">{t.bank_name} · XXXX{t.account_last4 || "????"}</Typography>
                    </TableCell>
                    <TableCell>
                      <CategoryTag name={t.category_name} empty="—" />
                    </TableCell>
                    <TableCell align="right" sx={{ whiteSpace: "nowrap", fontWeight: 700, fontVariantNumeric: "tabular-nums", color: credit ? "success.main" : "text.primary" }}>
                      {credit ? "+" : "−"}{money(credit ? t.credit_amount : t.debit_amount, t.currency)}
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </Box>
      )}
    </CardFrame>
  );
}

function donutOptions(mode, labels, colors, cur, onClick) {
  return {
    chart: { type: "donut", background: "transparent", fontFamily: "inherit", animations: { enabled: false },
      events: { dataPointSelection: (_e, _c, cfg) => onClick(cfg.dataPointIndex) } },
    theme: { mode }, labels, colors, legend: { show: false }, dataLabels: { enabled: false },
    stroke: { width: 2, colors: [SURFACE[mode]] },
    plotOptions: { pie: { expandOnClick: false, donut: { size: "74%", labels: { show: true,
      name: { offsetY: 20, color: TEXT[mode].secondary, fontSize: "12px" },
      value: { offsetY: -12, fontSize: "20px", fontWeight: 800, color: TEXT[mode].primary, formatter: (v) => compact(v) },
      total: { show: true, showAlways: true, label: "Total spent", color: TEXT[mode].secondary, fontSize: "12px",
        formatter: (w) => compact(w.globals.seriesTotals.reduce((a, b) => a + b, 0)) } } } } },
    tooltip: { theme: mode, y: { formatter: (v) => money(v, cur) } },
    states: { active: { filter: { type: "none" } } },
  };
}

/* ------------------------------------------------------------------ case contents */

/** People (personal information) and uploaded statements of the open case — case data only. */
function CaseContents({ navigate }) {
  const { data: people } = useApi("/persons", { page_size: 6 });
  const { data: statements } = useApi("/statements", { page_size: 6 });
  return (
    <Grid container spacing={2} sx={{ mt: 1 }}>
      <Grid size={{ xs: 12, lg: 5 }}>
        <CardFrame title="Personal information" subtitle={people ? `${num(people.total)} ${people.total === 1 ? "person" : "people"} in this case` : ""}
          action={<Button size="small" endIcon={<ArrowIcon />} onClick={() => navigate("/persons")}>View all</Button>}>
          {!people?.items?.length ? <Typography variant="body2" color="text.secondary" sx={{ py: 3, textAlign: "center" }}>No account holders found yet</Typography> : (
            <Stack divider={<Divider flexItem />}>
              {people.items.map((p) => (
                <Stack key={p.person_id} direction="row" spacing={1.5} alignItems="center" sx={{ py: 1 }}>
                  <Box sx={{ flex: 1, minWidth: 0 }}>
                    <Typography variant="body2" fontWeight={650} noWrap>{p.full_name || "Unnamed holder"}</Typography>
                    <Typography variant="caption" color="text.secondary" noWrap component="div">
                      {[p.pan_masked && `PAN ${p.pan_masked}`, p.mobile_number, p.email].filter(Boolean).join(" · ") || "No identifiers on the statements"}
                    </Typography>
                  </Box>
                  <Chip size="small" variant="outlined" label={`${num(p.account_count || 0)} acct`} />
                  <StatusChip value={p.verification_status} />
                </Stack>
              ))}
            </Stack>
          )}
        </CardFrame>
      </Grid>
      <Grid size={{ xs: 12, lg: 7 }}>
        <CardFrame title="Uploaded statements" subtitle={statements ? `${num(statements.total)} statements in this case` : ""}
          action={<Button size="small" endIcon={<ArrowIcon />} onClick={() => navigate("/statements")}>View all</Button>}>
          {!statements?.items?.length ? <Typography variant="body2" color="text.secondary" sx={{ py: 3, textAlign: "center" }}>No statements yet</Typography> : (
            <Box sx={{ overflowX: "auto", mx: -1 }}>
              <Table size="small" sx={{ minWidth: 520 }}>
                <TableHead>
                  <TableRow><TableCell>Statement</TableCell><TableCell>Period</TableCell><TableCell align="right">Txns</TableCell><TableCell>Status</TableCell></TableRow>
                </TableHead>
                <TableBody>
                  {statements.items.map((st) => (
                    <TableRow key={st.statement_id} hover>
                      <TableCell sx={{ maxWidth: 260 }}>
                        <Typography variant="body2" fontWeight={600} noWrap title={st.file_name}>{st.bank_name || "Bank unknown"} · XXXX{st.account_last4 || "????"}</Typography>
                        <Typography variant="caption" color="text.secondary" noWrap component="div">{st.file_name}</Typography>
                      </TableCell>
                      <TableCell sx={{ whiteSpace: "nowrap", color: "text.secondary" }}>{st.start_date ? `${date(st.start_date)} – ${date(st.end_date)}` : "—"}</TableCell>
                      <TableCell align="right">{num(st.total_transactions)}</TableCell>
                      <TableCell><StatusChip value={st.processing_status} /></TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </Box>
          )}
        </CardFrame>
      </Grid>
    </Grid>
  );
}

/* ------------------------------------------------------------------ page */

export default function Overview() {
  const scope = useSelector((s) => s.scope);
  const mode = useSelector((s) => s.ui.mode);
  const dispatch = useDispatch();
  const navigate = useNavigate();
  const params = scopeParams(scope);
  const { data, error, loading } = useApi("/dashboard/summary", params);
  const k = data?.kpis;
  const info = useSelector((s) => s.case.info);
  const can = useCan();
  const canUpload = can("upload") && info?.status !== "closed";
  const [busy, setBusy] = useState(false);
  const [dlError, setDlError] = useState(null);
  const report = async () => {
    setBusy(true);
    setDlError(null);
    try {
      await download("/reports/export", { report_type: "consolidated", format: "xlsx", ...params });
    } catch (e) {
      setDlError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const header = (
    <>
      <PageHeader icon={<DashboardIcon />} title={info?.name || "Case dashboard"}
        subtitle={<>
          <Box component="span" sx={{ fontFamily: "monospace", fontWeight: 700, color: "primary.main" }}>{info?.case_number}</Box>
          {info?.status === "closed" ? " · closed" : ""} · Only this case's statements are shown. Every figure is computed by the database; the AI never estimates amounts.
        </>}
        actions={<>
          <Button startIcon={<CasesIcon />} onClick={() => navigate("/")}>All cases</Button>
          {can("export") && <Button variant="outlined" startIcon={<DownloadIcon />} disabled={busy || !k?.transactions} onClick={report}>Download report</Button>}
          {canUpload && <Button variant="contained" startIcon={<UploadIcon />} onClick={() => navigate("/upload")}>Upload statements</Button>}
        </>} />
      <ErrorAlert error={dlError} />
    </>
  );
  if (error) return <>{header}<ErrorAlert error={error} /></>;
  const c = data?.charts;
  const cur = c?.currency;
  const drill = (patch) => {
    dispatch(setScope(patch));
    navigate("/transactions");
  };

  if (k && k.transactions === 0 && k.uploaded_files === 0) {
    return (
      <>{header}
        <EmptyState title="No statements yet" icon={<UploadIcon fontSize="large" />}>
          {canUpload ? <>
            Upload this case's bank statements (PDF, Excel, CSV, XML, text or scans) — single files or a whole folder — to build its dashboard.
            <Box sx={{ mt: 2 }}><Button variant="contained" startIcon={<UploadIcon />} onClick={() => navigate("/upload")}>Upload statements</Button></Box>
          </> : "Nothing has been uploaded to this case yet. An analyst, admin or owner can add its bank statements."}
        </EmptyState>
      </>
    );
  }

  // Category donut: top 6 + "Other" (fixed categorical order, at most 7 slices).
  const cats = c?.category || [];
  const top = cats.slice(0, 6);
  const otherAmt = cats.slice(6).reduce((a, x) => a + n(x.amount), 0);
  const donutLabels = [...top.map((x) => x.category), ...(otherAmt ? ["Other"] : [])];
  const donutData = [...top.map((x) => n(x.amount)), ...(otherAmt ? [otherAmt] : [])];
  const donutColors = [...SERIES[mode].slice(0, top.length), ...(otherAmt ? [TEXT[mode].secondary] : [])];
  const spendTotal = cats.reduce((a, x) => a + n(x.amount), 0);
  const openCategory = (i) => top[i]?.category_id && drill({ category_id: top[i].category_id });
  const subs = (c?.subcategory || []).filter((x) => x.subcategory && x.subcategory !== "(none)");
  const compare = scope.bank_id ? c?.account || [] : c?.bank || [];
  const compareLabel = (x) => (scope.bank_id ? `XXXX${x.last4 || "????"}` : x.bank);

  return (
    <>
      {header}
      <ScopeBar />
      {loading && !data ? <Loading /> : !k ? null : (
        <>
          {k.money.length === 0 && <Paper sx={{ p: 3, mb: 2, textAlign: "center", color: "text.secondary" }}>No transactions match this selection.</Paper>}
          {k.money.map((m) => (
            <Box key={m.currency} sx={{ mb: 2 }}>
              {k.money.length > 1 && (
                <Typography variant="overline" color="text.secondary" sx={{ display: "block", mb: 0.5 }}>{m.currency} · currencies are never added together</Typography>
              )}
              <MoneyKpis m={m} monthly={c?.monthly || []} chartCur={cur} mode={mode} />
            </Box>
          ))}
          <CountStrip k={k} navigate={navigate} />
          <CaseContents navigate={navigate} />
          <BankSection params={params} scope={scope} dispatch={dispatch} navigate={navigate} />

          {c && !c.empty && (
            <>
              <Typography variant="h6" sx={{ fontSize: 17, mt: 3, mb: 1.5 }}>Analysis{k.money.length > 1 ? ` · ${cur}` : ""}</Typography>
              <Grid container spacing={2}>
                <Grid size={{ xs: 12, lg: 8 }}>
                  <ChartCard title="Cash flow" subtitle={`Monthly income, expenses and net · ${cur}`} type="line" currency={cur} height={330}
                    categories={c.monthly.map((x) => x.month)} colors={[SERIES[mode][2], SERIES[mode][1], TEXT[mode].primary]}
                    series={[{ name: "Income", type: "column", data: c.monthly.map((x) => n(x.income)) },
                      { name: "Expenses", type: "column", data: c.monthly.map((x) => n(x.expenses)) },
                      { name: "Net", type: "line", data: c.monthly.map((x) => n(x.income) - n(x.expenses)) }]}
                    options={{ stroke: { width: [2, 2, 2.5], colors: [SURFACE[mode], SURFACE[mode], TEXT[mode].primary], curve: "straight" },
                      markers: { size: [0, 0, 4] }, plotOptions: { bar: { columnWidth: "48%" } } }}
                    table={{ columns: ["Month", "Income", "Expenses", "Net", "All credits", "All debits"],
                      rows: c.monthly.map((x) => [x.month, money(x.income, cur), money(x.expenses, cur), money(n(x.income) - n(x.expenses), cur),
                        money(x.total_credits, cur), money(x.total_debits, cur)]) }} />
                </Grid>
                <Grid size={{ xs: 12, lg: 4 }}>
                  <ChartCard title="Where the money goes" subtitle={`Expenses by category · ${cur} · click to open`} type="donut" height={230}
                    series={donutData} empty={!donutData.length}
                    table={{ columns: ["Category", "Amount", "Share", "Count"],
                      rows: cats.map((x) => [x.category, money(x.amount, cur), `${pct(n(x.amount), spendTotal)}%`, x.count]) }}>
                    <Chart type="donut" height={220} series={donutData} options={donutOptions(mode, donutLabels, donutColors, cur, openCategory)} />
                    <Stack spacing={0.9} sx={{ mt: 1.5 }}>
                      {donutLabels.map((l, i) => (
                        <Stack key={l} direction="row" alignItems="center" spacing={1} onClick={() => openCategory(i)}
                          sx={{ cursor: top[i] ? "pointer" : "default", borderRadius: 1, "&:hover": top[i] ? { bgcolor: "action.hover" } : {} }}>
                          <Box sx={{ width: 10, height: 10, borderRadius: "3px", bgcolor: donutColors[i], flexShrink: 0 }} />
                          <Typography variant="body2" noWrap sx={{ flex: 1 }}>{l}</Typography>
                          <Typography variant="body2" fontWeight={700} sx={{ fontVariantNumeric: "tabular-nums" }}>{money(donutData[i], cur)}</Typography>
                          <Typography variant="caption" color="text.secondary" sx={{ width: 34, textAlign: "right" }}>{pct(donutData[i], spendTotal)}%</Typography>
                        </Stack>
                      ))}
                    </Stack>
                  </ChartCard>
                </Grid>

                <Grid size={{ xs: 12, lg: 8 }}>
                  <ChartCard title="Daily activity" subtitle={`Money in and out per day · ${cur}`} type="area" currency={cur} xType="datetime" height={290}
                    colors={[SERIES[mode][2], SERIES[mode][1]]}
                    series={[{ name: "Money in", data: c.daily.map((d) => [new Date(d.date).getTime(), n(d.credits)]) },
                      { name: "Money out", data: c.daily.map((d) => [new Date(d.date).getTime(), n(d.debits)]) }]}
                    options={{ xaxis: { labels: { datetimeUTC: false } }, tooltip: { x: { format: "dd MMM yyyy" } } }}
                    table={{ columns: ["Date", "Money in", "Money out", "Transactions"],
                      rows: c.daily.map((d) => [d.date, money(d.credits, cur), money(d.debits, cur), d.count]) }} />
                </Grid>
                <Grid size={{ xs: 12, lg: 4 }}><CoverageCard cov={c.coverage} mode={mode} navigate={navigate} /></Grid>

                <Grid size={{ xs: 12, md: 6, lg: 4 }}>
                  <CardFrame title="Top merchants" subtitle={`By amount paid · ${cur}`}>
                    <RankList cur={cur} color={SERIES[mode][0]} empty="No merchants identified yet"
                      items={c.merchants.slice(0, 7).map((x) => ({ label: x.merchant, value: n(x.amount), sub: `${x.count}×` }))} />
                  </CardFrame>
                </Grid>
                <Grid size={{ xs: 12, md: 6, lg: 4 }}>
                  <CardFrame title="Payment channels" subtitle="Number of transactions">
                    <RankList cur={null} color={SERIES[mode][6]}
                      items={c.channels.slice(0, 7).map((x) => ({ label: x.channel || "Other", value: x.count, sub: money(x.amount, cur) }))} />
                  </CardFrame>
                </Grid>
                <Grid size={{ xs: 12, lg: 4 }}>
                  <ChartCard title="Cash withdrawals" subtitle={`ATM and branch cash per month · ${cur}`} currency={cur} height={260}
                    colors={[SERIES[mode][3]]} categories={c.cash.map((x) => x.month)} series={[{ name: "Withdrawn", data: c.cash.map((x) => n(x.amount)) }]}
                    table={{ columns: ["Month", "Amount", "Withdrawals"], rows: c.cash.map((x) => [x.month, money(x.amount, cur), x.count]) }} />
                </Grid>

                <Grid size={{ xs: 12, lg: 5 }}>
                  <ChartCard title={scope.bank_id ? "Accounts compared" : "Banks compared"}
                    subtitle={`Money in vs out · ${cur} · click to ${scope.bank_id ? "open the account" : "select the bank"}`}
                    currency={cur} height={Math.max(260, compare.length * 64)} horizontal colors={[SERIES[mode][2], SERIES[mode][1]]}
                    categories={compare.map(compareLabel)}
                    series={[{ name: "Money in", data: compare.map((x) => n(x.credits)) }, { name: "Money out", data: compare.map((x) => n(x.debits)) }]}
                    onPointClick={(i) => (scope.bank_id
                      ? dispatch(setScope({ view: "account", account_id: compare[i].account_id }))
                      : compare[i]?.bank_id && dispatch(setScope({ view: "bank", bank_id: compare[i].bank_id, account_id: "" })))}
                    table={{ columns: [scope.bank_id ? "Account" : "Bank", "Money in", "Money out"],
                      rows: compare.map((x) => [compareLabel(x), money(x.credits, cur), money(x.debits, cur)]) }} />
                </Grid>
                <Grid size={{ xs: 12, lg: 7 }}><RecentTransactions params={params} navigate={navigate} /></Grid>

                {subs.length > 0 && <Grid size={12}>
                  <ChartCard title="Spending by subcategory" subtitle={`Top 15 · ${cur}`} horizontal currency={cur} colors={[SERIES[mode][1]]}
                    height={Math.max(240, subs.length * 30)} categories={subs.map((x) => `${x.category} › ${x.subcategory}`)}
                    series={[{ name: "Spent", data: subs.map((x) => n(x.amount)) }]}
                    table={{ columns: ["Category", "Subcategory", "Amount", "Count"],
                      rows: subs.map((x) => [x.category, x.subcategory, money(x.amount, cur), x.count]) }} />
                </Grid>}
              </Grid>
            </>
          )}
        </>
      )}
    </>
  );
}
