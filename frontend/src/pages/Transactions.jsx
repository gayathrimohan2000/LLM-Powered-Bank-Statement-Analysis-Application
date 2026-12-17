import { useEffect, useMemo, useState } from "react";
import PageIcon from "@mui/icons-material/ReceiptLongRounded";
import DownloadIcon from "@mui/icons-material/FileDownloadOutlined";
import AiIcon from "@mui/icons-material/AutoAwesomeRounded";
import SwapIcon from "@mui/icons-material/SwapHorizRounded";
import {
  Alert, Box, Button, Checkbox, Chip, MenuItem, Stack, Table, TableBody, TableCell, TableHead, TablePagination, TableRow,
  TableSortLabel, TextField, ToggleButton, ToggleButtonGroup, Typography,
} from "@mui/material";
import { useSelector } from "react-redux";
import api, { download, errorText } from "../api/client";
import ScopeBar from "../components/ScopeBar";
import TransactionDrawer from "../components/TransactionDrawer";
import { Amount, BankCell, CategoryTag, Confidence, DirectionIcon, SearchField, TableCard } from "../components/bits";
import { EmptyState, ErrorAlert, Loading, PageHeader, useApi } from "../components/common";
import { scopeParams } from "../store";
import { date, money, num } from "../utils/format";
import { useCan } from "../utils/permissions";

function SortHead({ id, label, sort, setSort, align, width }) {
  return (
    <TableCell align={align} sx={{ width }} sortDirection={sort.by === id ? sort.order : false}>
      <TableSortLabel active={sort.by === id} direction={sort.by === id ? sort.order : "desc"}
        onClick={() => setSort({ by: id, order: sort.by === id && sort.order === "desc" ? "asc" : "desc" })}>{label}</TableSortLabel>
    </TableCell>
  );
}

export default function Transactions() {
  const scope = useSelector((s) => s.scope);
  const can = useCan();
  const canClassify = can("classify");
  const [page, setPage] = useState(0);
  const [pageSize, setPageSize] = useState(50);
  const [sort, setSort] = useState({ by: "date", order: "desc" });
  const [f, setF] = useState({ search: "", direction: "", min_amount: "", max_amount: "", review: "" });
  const [q, setQ] = useState("");
  const [selected, setSelected] = useState([]);
  const [openId, setOpenId] = useState(null);
  const [msg, setMsg] = useState(null);

  // Debounced search so typing does not fire a request per key.
  useEffect(() => {
    const t = setTimeout(() => { setF((x) => ({ ...x, search: q })); setPage(0); }, 350);
    return () => clearTimeout(t);
  }, [q]);
  useEffect(() => { setPage(0); setSelected([]); }, [scope]);

  const params = useMemo(() => ({
    ...scopeParams(scope), search: f.search, direction: f.direction, min_amount: f.min_amount, max_amount: f.max_amount,
    needs_review: f.review === "review" ? true : undefined, uncategorized_only: f.review === "uncategorised" || undefined,
  }), [scope, f]);
  const { data, error, loading, reload } = useApi("/transactions", { ...params, page: page + 1, page_size: pageSize, sort: sort.by, order: sort.order });
  const set = (k) => (e) => { setF({ ...f, [k]: e.target.value }); setPage(0); };
  const items = data?.items || [];
  const allChecked = items.length > 0 && items.every((t) => selected.includes(t.transaction_id));
  const toggle = (id) => setSelected(selected.includes(id) ? selected.filter((x) => x !== id) : [...selected, id]);

  const reclassify = async () => {
    try {
      const r = await api.post("/transactions/reclassify", { transaction_ids: selected, include_ai_classified: true });
      setMsg({ type: "success", text: `Re-categorisation queued (job ${r.data.job_id.slice(0, 8)}). Manually verified transactions are never changed.` });
      setSelected([]);
    } catch (e) {
      setMsg({ type: "error", text: errorText(e) });
    }
  };

  return (
    <>
      <PageHeader icon={<PageIcon />} title="Transactions" subtitle="Every transaction from every statement in view. Click a row for its source rows and history."
        actions={can("export") && <Button variant="outlined" startIcon={<DownloadIcon />}
          onClick={() => download("/reports/export", { report_type: "transactions", format: "xlsx", ...params }).catch((e) => setMsg({ type: "error", text: errorText(e) }))}>
          Export to Excel</Button>} />
      <ScopeBar />
      {msg && <Alert severity={msg.type} onClose={() => setMsg(null)} sx={{ mb: 2 }}>{msg.text}</Alert>}
      <ErrorAlert error={error} />

      <TableCard title="Transactions" count={`${num(data?.total || 0)} matching`}
        toolbar={<>
          <SearchField value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search narration, reference, merchant" width={300} />
          <ToggleButtonGroup size="small" exclusive value={f.direction} onChange={(_e, v) => { setF({ ...f, direction: v ?? "" }); setPage(0); }}>
            <ToggleButton value="" sx={{ px: 1.5 }}>All</ToggleButton>
            <ToggleButton value="debit" sx={{ px: 1.5 }}>Money out</ToggleButton>
            <ToggleButton value="credit" sx={{ px: 1.5 }}>Money in</ToggleButton>
          </ToggleButtonGroup>
          <Stack direction="row" spacing={1}>
            <TextField size="small" type="number" placeholder="Min" value={f.min_amount} onChange={set("min_amount")} sx={{ width: 100 }} />
            <TextField size="small" type="number" placeholder="Max" value={f.max_amount} onChange={set("max_amount")} sx={{ width: 100 }} />
          </Stack>
          <TextField select size="small" value={f.review} onChange={set("review")} sx={{ minWidth: 170 }} SelectProps={{ displayEmpty: true }}>
            <MenuItem value="">Any status</MenuItem><MenuItem value="review">Needs review</MenuItem><MenuItem value="uncategorised">Not categorised</MenuItem>
          </TextField>
        </>}
        footer={data?.total > 0 && (
          <TablePagination component="div" count={data?.total || 0} page={page} rowsPerPage={pageSize} rowsPerPageOptions={[25, 50, 100, 250]}
            onPageChange={(_e, p) => setPage(p)} onRowsPerPageChange={(e) => { setPageSize(+e.target.value); setPage(0); }} />
        )}>
        {canClassify && selected.length > 0 && (
          <Stack direction="row" spacing={2} alignItems="center" sx={{ px: 2, py: 1, bgcolor: "action.selected" }}>
            <Typography variant="body2" fontWeight={600}>{selected.length} selected</Typography>
            <Button size="small" variant="contained" startIcon={<AiIcon />} onClick={reclassify}>Re-run AI categorisation</Button>
            <Button size="small" onClick={() => setSelected([])}>Clear</Button>
          </Stack>
        )}
        {loading && !data ? <Loading /> : data?.total === 0 ? <Box sx={{ p: 2 }}><EmptyState title="No transactions match">Try widening the filters or dates.</EmptyState></Box> : (
          <Table size="small" stickyHeader sx={{ minWidth: 1000, tableLayout: "fixed" }}>
            <TableHead>
              <TableRow>
                {canClassify && (
                  <TableCell padding="checkbox" sx={{ width: 48 }}>
                    <Checkbox size="small" checked={allChecked} indeterminate={!allChecked && items.some((t) => selected.includes(t.transaction_id))}
                      onChange={() => setSelected(allChecked ? [] : items.map((t) => t.transaction_id))} />
                  </TableCell>
                )}
                <SortHead id="date" label="Date" sort={sort} setSort={setSort} width={116} />
                <SortHead id="description" label="Transaction" sort={sort} setSort={setSort} />
                <TableCell sx={{ width: 175 }}>Account</TableCell>
                <SortHead id="category" label="Category" sort={sort} setSort={setSort} width={165} />
                <SortHead id="amount" label="Amount" sort={sort} setSort={setSort} align="right" width={130} />
                <TableCell align="right" sx={{ width: 125 }}>Balance</TableCell>
                <SortHead id="confidence" label="AI conf." sort={sort} setSort={setSort} align="right" width={110} />
              </TableRow>
            </TableHead>
            <TableBody>
              {items.map((t) => (
                <TableRow key={t.transaction_id} hover selected={selected.includes(t.transaction_id)} sx={{ cursor: "pointer" }} onClick={() => setOpenId(t.transaction_id)}>
                  {canClassify && (
                    <TableCell padding="checkbox" onClick={(e) => e.stopPropagation()}>
                      <Checkbox size="small" checked={selected.includes(t.transaction_id)} onChange={() => toggle(t.transaction_id)} />
                    </TableCell>
                  )}
                  <TableCell sx={{ whiteSpace: "nowrap", color: "text.secondary" }}>{date(t.transaction_date)}</TableCell>
                  <TableCell>
                    <Stack direction="row" spacing={1.25} alignItems="center" sx={{ minWidth: 0 }}>
                      <DirectionIcon type={t.transaction_type} />
                      <Box sx={{ minWidth: 0 }}>
                        <Typography variant="body2" fontWeight={600} noWrap title={t.description}>
                          {t.merchant_name || t.counterparty_name || t.description}
                        </Typography>
                        <Stack direction="row" spacing={0.75} alignItems="center" sx={{ minWidth: 0 }}>
                          {t.payment_channel && <Chip size="small" label={t.payment_channel} sx={{ height: 18, fontSize: 10.5, fontWeight: 700 }} />}
                          {t.is_internal && <Chip size="small" icon={<SwapIcon sx={{ fontSize: "14px !important" }} />} label="Own transfer" color="secondary"
                            variant="outlined" sx={{ height: 18, fontSize: 10.5 }} />}
                          {(t.merchant_name || t.counterparty_name) && (
                            <Typography variant="caption" color="text.secondary" noWrap title={t.description}>{t.description}</Typography>
                          )}
                        </Stack>
                      </Box>
                    </Stack>
                  </TableCell>
                  <TableCell><BankCell bank={t.bank_name} last4={t.account_last4} /></TableCell>
                  <TableCell><CategoryTag name={t.category_name} sub={t.subcategory_name} /></TableCell>
                  <TableCell align="right"><Amount txn={t} /></TableCell>
                  <TableCell align="right" sx={{ fontVariantNumeric: "tabular-nums", color: "text.secondary", whiteSpace: "nowrap" }}>{money(t.balance, t.currency)}</TableCell>
                  <TableCell align="right"><Confidence value={t.confidence_score} review={t.needs_review} verified={t.manually_verified} /></TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </TableCard>
      <TransactionDrawer id={openId} onClose={() => setOpenId(null)} onChanged={() => reload(true)} />
    </>
  );
}
