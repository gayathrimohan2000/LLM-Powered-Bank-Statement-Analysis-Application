import { useState } from "react";
import PageIcon from "@mui/icons-material/DonutSmallRounded";
import {
  Box, Breadcrumbs, Card, CardActionArea, Chip, Grid2 as Grid, Link, Paper, Stack, Table, TableBody, TableCell, TableHead, TablePagination,
  TableRow, Typography,
} from "@mui/material";
import { alpha } from "@mui/material/styles";
import { Amount, BankCell, CategoryTag, Confidence, DirectionIcon, TableCard, tintFor } from "../components/bits";
import { SERIES, SURFACE, TEXT } from "../theme";
import { useSelector } from "react-redux";
import Chart from "react-apexcharts";
import ChartCard, { CardFrame } from "../components/ChartCard";
import ScopeBar from "../components/ScopeBar";
import TransactionDrawer from "../components/TransactionDrawer";
import { EmptyState, ErrorAlert, Loading, PageHeader, useApi } from "../components/common";
import { scopeParams } from "../store";
import { compact, date, money, num } from "../utils/format";

const n = (v) => Number(v || 0);

function TxnList({ params, onOpen }) {
  const [page, setPage] = useState(0);
  const { data, loading } = useApi("/transactions", { ...params, page: page + 1, page_size: 25 });
  if (loading && !data) return <Loading />;
  return (
    <TableCard title="Transactions" count={`${num(data?.total || 0)} · click one to see its original statement row`}
      footer={<TablePagination component="div" count={data?.total || 0} page={page} rowsPerPage={25} rowsPerPageOptions={[25]} onPageChange={(_e, p) => setPage(p)} />}>
      <Table size="small" sx={{ minWidth: 820 }}>
        <TableHead><TableRow><TableCell>Date</TableCell><TableCell>Transaction</TableCell><TableCell>Account</TableCell>
          <TableCell>Subcategory</TableCell><TableCell align="right">Amount</TableCell><TableCell align="right">AI confidence</TableCell></TableRow></TableHead>
        <TableBody>
          {(data?.items || []).map((t) => (
            <TableRow key={t.transaction_id} hover sx={{ cursor: "pointer" }} onClick={() => onOpen(t.transaction_id)}>
              <TableCell sx={{ whiteSpace: "nowrap", color: "text.secondary" }}>{date(t.transaction_date)}</TableCell>
              <TableCell sx={{ maxWidth: 360 }}>
                <Stack direction="row" spacing={1.25} alignItems="center" sx={{ minWidth: 0 }}>
                  <DirectionIcon type={t.transaction_type} />
                  <Box sx={{ minWidth: 0 }}>
                    <Typography variant="body2" fontWeight={600} noWrap>{t.merchant_name || t.counterparty_name || t.description}</Typography>
                    {(t.merchant_name || t.counterparty_name) && <Typography variant="caption" color="text.secondary" noWrap component="div">{t.description}</Typography>}
                  </Box>
                </Stack>
              </TableCell>
              <TableCell><BankCell bank={t.bank_name} last4={t.account_last4} /></TableCell>
              <TableCell>{t.subcategory_name || <Typography variant="caption" color="text.disabled">—</Typography>}</TableCell>
              <TableCell align="right"><Amount txn={t} /></TableCell>
              <TableCell align="right"><Confidence value={t.confidence_score} review={t.needs_review} verified={t.manually_verified} /></TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </TableCard>
  );
}

function CategoryCard({ c, cur, onOpen }) {
  const tint = tintFor(c.category_name);
  const outV = n(c.debit_total), inV = n(c.credit_total);
  return (
    <Card sx={{ height: "100%", borderTop: `3px solid ${tint}` }}>
      <CardActionArea onClick={onOpen} sx={{ p: 2, height: "100%", display: "flex", flexDirection: "column", alignItems: "stretch", justifyContent: "flex-start" }}>
        <Stack direction="row" spacing={1.25} alignItems="center">
          <Box sx={{ width: 36, height: 36, borderRadius: 2, display: "grid", placeItems: "center", fontWeight: 800, color: tint, bgcolor: alpha(tint, 0.13), flexShrink: 0 }}>
            {c.category_name.slice(0, 1).toUpperCase()}
          </Box>
          <Box sx={{ minWidth: 0, flex: 1 }}>
            <Typography fontWeight={700} noWrap>{c.category_name}</Typography>
            <Typography variant="caption" color="text.secondary">{num(c.count)} transaction{c.count === 1 ? "" : "s"}</Typography>
          </Box>
          {c.pending_review > 0 && <Chip size="small" color="warning" variant="outlined" label={`${c.pending_review} to review`} sx={{ height: 22 }} />}
        </Stack>
        <Stack direction="row" spacing={2} sx={{ mt: 1.75 }}>
          <Box sx={{ flex: 1, minWidth: 0 }}>
            <Typography variant="caption" color="text.secondary">Money out</Typography>
            <Typography noWrap sx={{ fontWeight: 800, fontSize: 17, fontVariantNumeric: "tabular-nums", color: outV ? "text.primary" : "text.disabled" }}>
              {outV ? money(outV, cur) : "—"}</Typography>
          </Box>
          <Box sx={{ flex: 1, minWidth: 0 }}>
            <Typography variant="caption" color="text.secondary">Money in</Typography>
            <Typography noWrap sx={{ fontWeight: 800, fontSize: 17, fontVariantNumeric: "tabular-nums", color: inV ? "success.main" : "text.disabled" }}>
              {inV ? money(inV, cur) : "—"}</Typography>
          </Box>
        </Stack>
        <Box sx={{ mt: "auto", pt: 1.75 }}>
          <Stack direction="row" justifyContent="space-between" sx={{ mb: 0.5 }}>
            <Typography variant="caption" color="text.secondary">Share of expenses</Typography>
            <Typography variant="caption" fontWeight={700}>{c.pct_of_expenses ? `${c.pct_of_expenses.toFixed(1)}%` : "—"}</Typography>
          </Stack>
          <Box sx={{ height: 6, borderRadius: 3, bgcolor: "action.hover" }}>
            <Box sx={{ height: 6, borderRadius: 3, width: `${Math.min(100, c.pct_of_expenses || 0)}%`, bgcolor: tint }} />
          </Box>
          <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mt: 1.25 }}>
            <Typography variant="caption" color="text.secondary">AI confidence</Typography>
            <Confidence value={c.avg_confidence} review={c.pending_review > 0} />
          </Stack>
        </Box>
      </CardActionArea>
    </Card>
  );
}

export default function AICategories() {
  const scope = useSelector((s) => s.scope);
  const mode = useSelector((s) => s.ui.mode);
  const activeJobs = useSelector((s) => s.ui.activeJobs);
  const base = scopeParams(scope);
  const [path, setPath] = useState({ category: null, subcategory: null, merchant: null });
  const [openId, setOpenId] = useState(null);
  const { data, error, loading } = useApi("/dashboard/categories", base);
  const sub = path.subcategory;
  const { data: subData } = useApi("/dashboard/categories", { ...base, category_id: path.category?.category_id, subcategory_id: sub?.subcategory_id },
    { enabled: !!sub?.subcategory_id });
  const cur = data?.currency;
  const cat = path.category && data?.categories.find((c) => c.category_id === path.category.category_id);
  const merchants = sub ? subData?.categories?.[0]?.top_merchants || [] : cat?.top_merchants || [];
  const txnParams = { ...base, currency: cur, category_id: path.category?.category_id, subcategory_id: sub?.subcategory_id, merchant: path.merchant || undefined };

  const crumbs = [
    ["All categories", () => setPath({ category: null, subcategory: null, merchant: null })],
    path.category && [path.category.category_name, () => setPath({ ...path, subcategory: null, merchant: null })],
    sub && [sub.subcategory, () => setPath({ ...path, merchant: null })],
    path.merchant && [path.merchant, null],
  ].filter(Boolean);

  return (
    <>
      <PageHeader icon={<PageIcon />} title="AI categories" subtitle="Category → subcategory → merchant → transaction → original statement row. Amounts are database sums, never AI arithmetic." />
      <ScopeBar />
      <ErrorAlert error={error} />
      {loading && !data ? <Loading /> : !data?.categories?.length ? <EmptyState title={activeJobs ? "AI is categorising your transactions…" : "Nothing categorised yet"}>
          {activeJobs ? "Results appear here by themselves as each batch finishes — no need to reload." : "Categories appear once AI classification has run."}
        </EmptyState> : (
        <>
          <Breadcrumbs sx={{ mb: 2 }}>
            {crumbs.map(([lbl, fn], i) => (i < crumbs.length - 1
              ? <Link key={lbl} component="button" underline="hover" onClick={fn}>{lbl}</Link>
              : <Typography key={lbl} color="text.primary">{lbl}</Typography>))}
          </Breadcrumbs>
          {!path.category && (() => {
            const cats = data.categories;
            const out = cats.reduce((a, c) => a + n(c.debit_total), 0);
            const inn = cats.reduce((a, c) => a + n(c.credit_total), 0);
            const reviewN = cats.reduce((a, c) => a + (c.pending_review || 0), 0);
            const spend = cats.filter((c) => n(c.debit_total) > 0 && c.pct_of_expenses).sort((a, b) => n(b.debit_total) - n(a.debit_total));
            const top = spend.slice(0, 6);
            const other = spend.slice(6).reduce((a, c) => a + n(c.debit_total), 0);
            const labels = [...top.map((c) => c.category_name), ...(other ? ["Other"] : [])];
            const values = [...top.map((c) => n(c.debit_total)), ...(other ? [other] : [])];
            const colors = [...SERIES[mode].slice(0, top.length), ...(other ? [TEXT[mode].secondary] : [])];
            const open = (c) => setPath({ category: c, subcategory: null, merchant: null });
            return (
              <>
                <Grid container spacing={2} sx={{ mb: 2 }}>
                  {[["Identified expenses", money(data.total_expenses, cur), "#ea580c"], ["Money out (all categories)", money(out, cur), "#64748b"],
                    ["Money in (all categories)", money(inn, cur), "#059669"], ["Categories in use", cats.length, "#4f46e5"],
                    ["Waiting for review", reviewN, reviewN ? "#d97706" : "#64748b"]].map(([l, v, col]) => (
                    <Grid key={l} size={{ xs: 6, sm: 4, lg: 2.4 }}>
                      <Paper sx={{ p: 1.5, height: "100%", borderTop: `3px solid ${col}` }}>
                        <Typography variant="caption" color="text.secondary" fontWeight={600}>{l}</Typography>
                        <Typography noWrap sx={{ fontSize: { xs: 16, md: 18 }, fontWeight: 800, fontVariantNumeric: "tabular-nums", mt: 0.25 }}>{v}</Typography>
                      </Paper>
                    </Grid>
                  ))}
                </Grid>
                <CardFrame title="Spending mix" subtitle={`Expenses by category · ${cur} · click a slice to open it`} sx={{ mb: 2, height: "auto" }}>
                  {values.length ? (
                    <Stack direction={{ xs: "column", md: "row" }} spacing={3} alignItems="center">
                      <Box sx={{ width: { xs: "100%", md: 260 }, flexShrink: 0 }}>
                        <Chart type="donut" height={220} series={values} options={{
                          chart: { type: "donut", background: "transparent", fontFamily: "inherit", animations: { enabled: false },
                            events: { dataPointSelection: (_e, _c, cfg) => top[cfg.dataPointIndex] && open(top[cfg.dataPointIndex]) } },
                          theme: { mode }, labels, colors, legend: { show: false }, dataLabels: { enabled: false },
                          stroke: { width: 2, colors: [SURFACE[mode]] }, states: { active: { filter: { type: "none" } } },
                          tooltip: { theme: mode, y: { formatter: (v) => money(v, cur) } },
                          plotOptions: { pie: { expandOnClick: false, donut: { size: "74%", labels: { show: true,
                            name: { offsetY: 20, color: TEXT[mode].secondary, fontSize: "12px" },
                            value: { offsetY: -12, fontSize: "20px", fontWeight: 800, color: TEXT[mode].primary, formatter: (v) => compact(v) },
                            total: { show: true, showAlways: true, label: "Total spent", color: TEXT[mode].secondary, fontSize: "12px",
                              formatter: (w) => compact(w.globals.seriesTotals.reduce((a, b) => a + b, 0)) } } } } },
                        }} />
                      </Box>
                      <Box sx={{ flex: 1, width: "100%", display: "grid", gap: 1.25, columnGap: 4, gridTemplateColumns: { xs: "1fr", sm: "1fr 1fr" } }}>
                        {labels.map((l, k) => {
                          const pct = (values[k] / values.reduce((a, b) => a + b, 0)) * 100;
                          return (
                            <Box key={l}>
                              <Stack direction="row" spacing={1} alignItems="center">
                                <Box sx={{ width: 10, height: 10, borderRadius: "3px", bgcolor: colors[k], flexShrink: 0 }} />
                                <Typography variant="body2" noWrap sx={{ flex: 1, minWidth: 0 }}>{l}</Typography>
                                <Typography variant="body2" fontWeight={700} sx={{ fontVariantNumeric: "tabular-nums" }}>{money(values[k], cur)}</Typography>
                              </Stack>
                              <Stack direction="row" spacing={1} alignItems="center" sx={{ mt: 0.5, pl: 2.25 }}>
                                <Box sx={{ flex: 1, height: 4, borderRadius: 2, bgcolor: "action.hover" }}>
                                  <Box sx={{ height: 4, borderRadius: 2, width: `${pct}%`, bgcolor: colors[k] }} />
                                </Box>
                                <Typography variant="caption" color="text.secondary" sx={{ width: 40, textAlign: "right" }}>{pct.toFixed(1)}%</Typography>
                              </Stack>
                            </Box>
                          );
                        })}
                      </Box>
                    </Stack>
                  ) : <Typography variant="body2" color="text.secondary" sx={{ py: 4, textAlign: "center" }}>No expenses identified yet</Typography>}
                </CardFrame>
                <Stack direction="row" alignItems="baseline" spacing={1} sx={{ mb: 1.25 }}>
                  <Typography variant="h6" fontWeight={800}>Categories</Typography>
                  <Typography variant="body2" color="text.secondary">{cats.length} · click one to drill into subcategories, merchants and transactions</Typography>
                </Stack>
                <Grid container spacing={2}>
                  {cats.map((c) => <Grid key={c.category_id} size={{ xs: 12, sm: 6, lg: 4 }}><CategoryCard c={c} cur={cur} onOpen={() => open(c)} /></Grid>)}
                </Grid>
              </>
            );
          })()}
          {cat && !sub && (
            <Grid container spacing={2} sx={{ mb: 2 }}>
              <Grid size={{ xs: 12, md: 6 }}>
                <ChartCard title="Subcategories" subtitle={`${cur} · click a bar to drill down`} horizontal currency={cur}
                  height={Math.max(220, cat.subcategories.length * 34)} categories={cat.subcategories.map((s) => s.subcategory)}
                  series={[{ name: "Amount", data: cat.subcategories.map((s) => n(s.amount)) }]}
                  onPointClick={(i) => setPath({ ...path, subcategory: cat.subcategories[i], merchant: null })}
                  table={{ columns: ["Subcategory", "Amount", "Count"], rows: cat.subcategories.map((s) => [s.subcategory, money(s.amount, cur), s.count]) }} />
              </Grid>
              <Grid size={{ xs: 12, md: 6 }}>
                <ChartCard title="Monthly trend" subtitle={cur} type="line" currency={cur} categories={cat.monthly.map((m) => m.month)}
                  series={[{ name: cat.category_name, data: cat.monthly.map((m) => n(m.amount)) }]}
                  table={{ columns: ["Month", "Amount"], rows: cat.monthly.map((m) => [m.month, money(m.amount, cur)]) }} />
              </Grid>
            </Grid>
          )}
          {cat && !path.merchant && merchants.length > 0 && (
            <Box sx={{ mb: 2 }}>
              <ChartCard title="Top merchants" subtitle={`${sub ? sub.subcategory : cat.category_name} · click a bar to see its transactions`} horizontal currency={cur}
                height={Math.max(200, merchants.length * 34)} categories={merchants.map((m) => m.merchant)}
                series={[{ name: "Amount", data: merchants.map((m) => n(m.amount)) }]}
                onPointClick={(i) => setPath({ ...path, merchant: merchants[i].merchant })}
                table={{ columns: ["Merchant", "Amount", "Count"], rows: merchants.map((m) => [m.merchant, money(m.amount, cur), m.count]) }} />
            </Box>
          )}
          {path.category && <TxnList key={JSON.stringify(txnParams)} params={txnParams} onOpen={setOpenId} />}
        </>
      )}
      <TransactionDrawer id={openId} onClose={() => setOpenId(null)} />
    </>
  );
}
