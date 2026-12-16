import { useState } from "react";
import PageIcon from "@mui/icons-material/FactCheckRounded";
import {
  Box, Button, Chip, Grid2 as Grid, List, ListItemButton, ListItemIcon, ListItemText, MenuItem, Pagination, Paper, Radio, RadioGroup,
  FormControlLabel, Stack, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography,
} from "@mui/material";
import { alpha } from "@mui/material/styles";
import AccountIcon from "@mui/icons-material/AccountBalanceRounded";
import ErrorIcon from "@mui/icons-material/ErrorOutlineRounded";
import PersonIcon from "@mui/icons-material/PersonSearchRounded";
import PeopleIcon from "@mui/icons-material/PeopleAltRounded";
import CopyIcon from "@mui/icons-material/ContentCopyRounded";
import CategoryIcon from "@mui/icons-material/CategoryRounded";
import AiIcon from "@mui/icons-material/AutoAwesomeRounded";
import SwapIcon from "@mui/icons-material/SwapHorizRounded";
import HelpIcon from "@mui/icons-material/HelpOutlineRounded";
import { CategoryTag, Confidence, DirectionIcon } from "../components/bits";
import api, { errorText } from "../api/client";
import TransactionDrawer from "../components/TransactionDrawer";
import { EmptyState, ErrorAlert, Loading, PageHeader, StatusChip, useApi } from "../components/common";
import { date, datetime, label, money } from "../utils/format";

const TYPES = ["account_verification", "extraction_error", "unidentified_account_holder", "unverified_account_ownership", "possible_duplicate_person",
  "potential_duplicate", "low_confidence_classification", "category_suggestion", "uncertain_transfer", "missing_information"];

const TYPE_META = {
  account_verification: [AccountIcon, "#0ea5e9"], extraction_error: [ErrorIcon, "#ef4444"], unidentified_account_holder: [PersonIcon, "#8b5cf6"],
  unverified_account_ownership: [PersonIcon, "#8b5cf6"], possible_duplicate_person: [PeopleIcon, "#ec4899"], potential_duplicate: [CopyIcon, "#f59e0b"],
  low_confidence_classification: [CategoryIcon, "#4f46e5"], category_suggestion: [AiIcon, "#14b8a6"], uncertain_transfer: [SwapIcon, "#64748b"],
  missing_information: [HelpIcon, "#94a3b8"],
};

const ACTION_LABEL = {
  link_existing: "Link to existing account", create_new: "Create new account", reject: "Reject", retry: "Retry extraction",
  accept: "Accept as extracted", acknowledge: "Acknowledge", assign_person: "Assign person", create_person: "Create person",
  approve: "Approve", merge: "Merge", keep_separate: "Keep separate", correct: "Save correction", dismiss: "Dismiss",
};

function KV({ data }) {
  const entries = Object.entries(data || {}).filter(([k, v]) => v !== null && v !== "" && typeof v !== "object" && !k.endsWith("_id"));
  if (!entries.length) return null;
  return (
    <Box sx={{ display: "grid", gridTemplateColumns: "max-content 1fr", columnGap: 2, rowGap: 0.25 }}>
      {entries.map(([k, v]) => (
        <Box key={k} sx={{ display: "contents" }}>
          <Typography variant="caption" color="text.secondary">{label(k)}</Typography>
          <Typography variant="caption" sx={{ wordBreak: "break-word" }}>{String(v)}</Typography>
        </Box>
      ))}
    </Box>
  );
}

function ReviewItem({ item, categories, persons, onDone, onOpenTxn }) {
  const sd = item.source_data || {};
  const ai = item.ai_result || {};
  const [payload, setPayload] = useState({});
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (k, v) => setPayload((p) => ({ ...p, [k]: v }));
  const resolve = async (action) => {
    setBusy(true);
    setErr(null);
    try {
      const body = action === "create_new" ? { bank_name: sd.bank_name, ...payload } : payload;
      await api.post(`/review/${item.review_id}/resolve`, { action, payload: body });
      onDone();
    } catch (e) {
      setErr(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  const can = (a) => item.allowed_actions.includes(a);
  const pending = item.status === "pending";
  const subs = categories?.find((c) => c.category_id === payload.category_id)?.subcategories || [];

  // Which action needs which input before it can be submitted.
  const ready = {
    link_existing: !!payload.account_id, create_new: !!(payload.bank_name ?? sd.bank_name), merge: !!payload.person_id && !!payload.keep,
    assign_person: !!payload.person_id, create_person: !!payload.full_name, correct: !!payload.category_id,
  };

  const [Icon, tint] = TYPE_META[item.review_type] || [HelpIcon, "#94a3b8"];
  return (
    <Paper sx={{ p: 2.25, borderLeft: `4px solid ${tint}` }}>
      <Stack direction="row" justifyContent="space-between" alignItems="flex-start" spacing={1.5}>
        <Stack direction="row" spacing={1.5} alignItems="center" sx={{ minWidth: 0 }}>
          <Box sx={{ width: 38, height: 38, borderRadius: 2.5, display: "grid", placeItems: "center", flexShrink: 0, color: tint, bgcolor: alpha(tint, 0.12) }}>
            <Icon fontSize="small" />
          </Box>
          <Box sx={{ minWidth: 0 }}>
            <Typography fontWeight={700} sx={{ wordBreak: "break-word" }}>{item.title}</Typography>
            <Typography variant="caption" color="text.secondary">{label(item.review_type)} · {datetime(item.created_at)}</Typography>
          </Box>
        </Stack>
        <StatusChip value={item.status} />
      </Stack>
      <ErrorAlert error={err} />
      <Box sx={{ mt: 1.75, pl: { md: 6.75 } }}>
        {item.review_type === "low_confidence_classification" && (
          <Stack spacing={1.25}>
            <Stack direction="row" spacing={1.5} alignItems="center" sx={{ p: 1.25, borderRadius: 2, bgcolor: "action.hover" }}>
              <DirectionIcon type={sd.direction} />
              <Box sx={{ flex: 1, minWidth: 0 }}>
                <Typography variant="body2" fontWeight={600} sx={{ wordBreak: "break-word" }}>{sd.description}</Typography>
                <Typography variant="caption" color="text.secondary">{sd.date ? date(sd.date) : ""} · {sd.direction === "credit" ? "Money in" : "Money out"}</Typography>
              </Box>
              <Typography fontWeight={800} sx={{ fontVariantNumeric: "tabular-nums", color: sd.direction === "credit" ? "success.main" : "text.primary", whiteSpace: "nowrap" }}>
                {sd.direction === "credit" ? "+" : "−"}{money(sd.amount)}
              </Typography>
            </Stack>
            <Stack direction="row" spacing={1} alignItems="center" useFlexGap flexWrap="wrap">
              <Typography variant="body2" color="text.secondary">AI suggestion:</Typography>
              <CategoryTag name={ai.category} />
              {ai.subcategory && <Typography variant="body2" color="text.secondary">› {ai.subcategory}</Typography>}
              {ai.merchant && <Chip size="small" variant="outlined" label={`Merchant: ${ai.merchant}`} />}
              {ai.confidence !== undefined && <Box sx={{ width: 120 }}><Confidence value={ai.confidence} review /></Box>}
            </Stack>
            {ai.reason && <Typography variant="caption" color="text.secondary">{ai.reason}</Typography>}
            {sd.transaction_id && <Button size="small" sx={{ alignSelf: "flex-start" }} onClick={() => onOpenTxn(sd.transaction_id)}>Open transaction & original row</Button>}
            {pending && (
              <Stack direction={{ xs: "column", md: "row" }} spacing={1}>
                <TextField select size="small" label="Category" value={payload.category_id || ""} sx={{ minWidth: 200 }}
                  onChange={(e) => setPayload({ ...payload, category_id: e.target.value, subcategory_id: "" })}>
                  {(categories || []).map((c) => <MenuItem key={c.category_id} value={c.category_id}>{c.category_name}</MenuItem>)}
                </TextField>
                <TextField select size="small" label="Subcategory" value={payload.subcategory_id || ""} sx={{ minWidth: 200 }}
                  onChange={(e) => set("subcategory_id", e.target.value)} disabled={!subs.length}>
                  <MenuItem value="">—</MenuItem>
                  {subs.map((s) => <MenuItem key={s.subcategory_id} value={s.subcategory_id}>{s.subcategory_name}</MenuItem>)}
                </TextField>
                <TextField size="small" label="Merchant" value={payload.merchant || ""} onChange={(e) => set("merchant", e.target.value)} />
              </Stack>
            )}
          </Stack>
        )}

        {item.review_type === "account_verification" && (
          <Stack spacing={1}>
            <KV data={{ reason: sd.reason, bank: sd.bank_name, account_number: sd.account_number_masked, holders: (sd.holders || []).filter(Boolean).join(", "),
              transactions: sd.transaction_count }} />
            {pending && (
              <>
                {sd.candidates?.length > 0 && (
                  <TextField select size="small" label="Existing account" value={payload.account_id || ""} onChange={(e) => set("account_id", e.target.value)}>
                    {sd.candidates.map((c) => (
                      <MenuItem key={c.account_id} value={c.account_id}>{c.bank_name} {c.account_number_masked} {c.account_type ? `· ${c.account_type}` : ""} · {c.verification_status}</MenuItem>
                    ))}
                  </TextField>
                )}
                <Stack direction="row" spacing={1}>
                  <TextField size="small" label="Bank name (for a new account)" value={payload.bank_name ?? sd.bank_name ?? ""}
                    onChange={(e) => set("bank_name", e.target.value)} sx={{ flex: 1 }} />
                  <TextField size="small" label="Full account number (optional)" value={payload.account_number || ""}
                    onChange={(e) => set("account_number", e.target.value)} sx={{ flex: 1 }} />
                </Stack>
              </>
            )}
          </Stack>
        )}

        {item.review_type === "possible_duplicate_person" && (
          <Stack spacing={1}>
            <Typography variant="body2">New profile: <b>{sd.new_name}</b> · PAN {sd.new_pan_masked || "none"} · account {sd.new_account}</Typography>
            <RadioGroup value={payload.person_id || ""} onChange={(e) => set("person_id", e.target.value)}>
              {(sd.candidates || []).map((c) => {
                const op = ai.opinions?.[c.person_id];
                return (
                  <FormControlLabel key={c.person_id} value={c.person_id} control={<Radio size="small" disabled={!pending} />}
                    label={(
                      <Typography variant="body2">
                        {c.name} · PAN {c.pan_masked || "none"}{c.same_dob ? " · same date of birth" : ""}
                        {op && <Typography component="span" variant="caption" color="text.secondary"> — AI: {label(op.verdict)} ({op.reason})</Typography>}
                      </Typography>
                    )} />
                );
              })}
            </RadioGroup>
            {pending && (
              <TextField select size="small" label="Keep which record's details" value={payload.keep || ""} sx={{ maxWidth: 300 }} onChange={(e) => set("keep", e.target.value)}>
                <MenuItem value="existing">The existing profile</MenuItem><MenuItem value="new">The new profile</MenuItem>
              </TextField>
            )}
            <Typography variant="caption" color="text.secondary">Similar names alone are never merged automatically.</Typography>
          </Stack>
        )}

        {item.review_type === "unidentified_account_holder" && pending && (
          <Stack direction={{ xs: "column", md: "row" }} spacing={1}>
            <TextField select size="small" label="Existing person" value={payload.person_id || ""} sx={{ minWidth: 240 }} onChange={(e) => set("person_id", e.target.value)}>
              {(persons || []).map((p) => <MenuItem key={p.id} value={p.id}>{p.label}</MenuItem>)}
            </TextField>
            <TextField size="small" label="…or new person's full name" value={payload.full_name || ""} onChange={(e) => set("full_name", e.target.value)} />
          </Stack>
        )}

        {item.review_type === "uncertain_transfer" && (
          <Stack spacing={0.5}>
            <Typography variant="body2">Amount {sd.amount}</Typography>
            <Typography variant="body2">Debit: {sd.debit?.date} · XXXX{sd.debit?.account_last4} · {sd.debit?.description}</Typography>
            <Typography variant="body2">Credit: {sd.credit?.date} · XXXX{sd.credit?.account_last4} · {sd.credit?.description}</Typography>
            {ai.reason && <Typography variant="caption" color="text.secondary">AI: {ai.reason}</Typography>}
          </Stack>
        )}

        {item.review_type === "potential_duplicate" && sd.matches?.length > 0 && (
          <Box sx={{ maxHeight: 240, overflow: "auto" }}>
            <Typography variant="caption" color="text.secondary">Approve = treat these as duplicates of the earlier statement; reject = keep them as separate transactions.</Typography>
            <Table size="small">
              <TableHead><TableRow>{Object.keys(sd.matches[0]).filter((k) => !k.endsWith("_id")).map((k) => <TableCell key={k}>{label(k)}</TableCell>)}</TableRow></TableHead>
              <TableBody>
                {sd.matches.map((m, i) => (
                  <TableRow key={i}>{Object.entries(m).filter(([k]) => !k.endsWith("_id")).map(([k, v]) => <TableCell key={k}>{String(v ?? "")}</TableCell>)}</TableRow>
                ))}
              </TableBody>
            </Table>
          </Box>
        )}

        {item.review_type === "extraction_error" && (
          <Stack spacing={0.5}>
            <KV data={sd} />
            {(sd.errors || []).slice(0, 10).map((e, i) => (
              <Typography key={i} variant="caption" color="error.main" component="div">{typeof e === "string" ? e : JSON.stringify(e)}</Typography>
            ))}
            {(sd.warnings || []).map((w, i) => <Typography key={i} variant="caption" color="warning.main" component="div">{String(w)}</Typography>)}
          </Stack>
        )}

        {item.review_type === "category_suggestion" && (
          <Stack spacing={0.5}>
            <Typography variant="body2">Suggested: <b>{ai.suggested_category}{ai.suggested_subcategory ? ` › ${ai.suggested_subcategory}` : ""}</b></Typography>
            {ai.reason && <Typography variant="caption" color="text.secondary">{ai.reason}</Typography>}
            <Typography variant="caption" sx={{ fontFamily: "monospace" }}>e.g. {sd.example_description}</Typography>
            <Typography variant="caption" color="text.secondary">Approving adds it to the taxonomy. Use Category management for more options.</Typography>
          </Stack>
        )}

        {["unverified_account_ownership", "missing_information"].includes(item.review_type) && <KV data={sd} />}

        {!pending && item.resolution && <Typography variant="caption" color="text.secondary">Resolution: {JSON.stringify(item.resolution)}</Typography>}
      </Box>
      {pending && (
        <Stack direction="row" spacing={1} sx={{ mt: 2, pt: 1.75, pl: { md: 6.75 }, borderTop: 1, borderColor: "divider" }} flexWrap="wrap" useFlexGap>
          {item.allowed_actions.filter((a) => a !== "dismiss").map((a) => (
            <Button key={a} size="small" variant={["approve", "merge", "link_existing", "correct", "assign_person"].includes(a) ? "contained" : "outlined"}
              color={a === "reject" ? "error" : "primary"} disabled={busy || ready[a] === false} onClick={() => resolve(a)}>
              {ACTION_LABEL[a] || label(a)}
            </Button>
          ))}
          {can("dismiss") && <Button size="small" disabled={busy} onClick={() => resolve("dismiss")}>Dismiss</Button>}
        </Stack>
      )}
    </Paper>
  );
}

export default function Review() {
  const [status, setStatus] = useState("pending");
  const [type, setType] = useState("");
  const [page, setPage] = useState(1);
  const [openTxn, setOpenTxn] = useState(null);
  const { data, error, loading, reload } = useApi("/review", { status, review_type: type || undefined, page, page_size: 20 });
  const { data: stats, reload: reloadStats } = useApi("/review/stats");
  const { data: categories } = useApi("/categories", { include_inactive: false });
  const { data: opts } = useApi("/dashboard/options");
  const done = () => { reload(true); reloadStats(true); };
  const total = stats ? Object.values(stats).reduce((a, b) => a + b, 0) : 0;
  const pick = (t) => { setType(t); setPage(1); };
  return (
    <>
      <PageHeader icon={<PageIcon />} title="Manual review" subtitle="Uncertain results wait here. Every decision is audited, and verified records are never overwritten by later AI runs." />
      <Grid container spacing={2.5}>
        <Grid size={{ xs: 12, md: 4, lg: 3 }}>
          <Paper sx={{ p: 1.5, position: { md: "sticky" }, top: { md: 88 } }}>
            <TextField select size="small" fullWidth label="Status" value={status} sx={{ mb: 1.5 }}
              onChange={(e) => { setStatus(e.target.value); setPage(1); }}>
              {[["pending", "Open"], ["corrected", "Corrected"], ["approved", "Approved"], ["rejected", "Rejected"], ["dismissed", "Dismissed"]].map(([v, l]) => (
                <MenuItem key={v} value={v}>{l}</MenuItem>
              ))}
            </TextField>
            <List dense disablePadding>
              <ListItemButton selected={!type} onClick={() => pick("")} sx={{ borderRadius: 2, mb: 0.5 }}>
                <ListItemText primary="All types" primaryTypographyProps={{ fontWeight: 700, fontSize: 14 }} />
                {status === "pending" && <Chip size="small" label={total} color={total ? "warning" : "default"} />}
              </ListItemButton>
              {TYPES.map((t) => {
                const [Icon, tint] = TYPE_META[t];
                const c = stats?.[t] || 0;
                return (
                  <ListItemButton key={t} selected={type === t} onClick={() => pick(t)} sx={{ borderRadius: 2, mb: 0.25, opacity: status === "pending" && !c ? 0.55 : 1 }}>
                    <ListItemIcon sx={{ minWidth: 34, color: tint }}><Icon fontSize="small" /></ListItemIcon>
                    <ListItemText primary={label(t)} primaryTypographyProps={{ fontSize: 13.5, fontWeight: 600, lineHeight: 1.3 }} />
                    {status === "pending" && c > 0 && <Chip size="small" label={c} sx={{ height: 20, fontWeight: 700 }} />}
                  </ListItemButton>
                );
              })}
            </List>
          </Paper>
        </Grid>
        <Grid size={{ xs: 12, md: 8, lg: 9 }}>
          <ErrorAlert error={error} />
          {loading && !data ? <Loading /> : data?.total === 0 ? <EmptyState title="Nothing to review">All caught up.</EmptyState> : (
            <Stack spacing={1.5}>
              <Typography variant="body2" color="text.secondary">{data?.total} item{data?.total === 1 ? "" : "s"}</Typography>
              {(data?.items || []).map((it) => (
                <ReviewItem key={it.review_id} item={it} categories={categories} persons={opts?.persons} onDone={done} onOpenTxn={setOpenTxn} />
              ))}
              {data && data.total > 20 && <Pagination count={Math.ceil(data.total / 20)} page={page} onChange={(_e, p) => setPage(p)} sx={{ alignSelf: "center" }} />}
            </Stack>
          )}
        </Grid>
      </Grid>
      <TransactionDrawer id={openTxn} onClose={() => setOpenTxn(null)} onChanged={done} />
    </>
  );
}
