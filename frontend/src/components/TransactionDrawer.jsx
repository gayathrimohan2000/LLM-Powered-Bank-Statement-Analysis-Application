import { useState } from "react";
import {
  Alert, Box, Button, Chip, Divider, Drawer, IconButton, MenuItem, Stack, Table, TableBody, TableCell, TableRow, TextField, Typography,
} from "@mui/material";
import CloseIcon from "@mui/icons-material/Close";
import api, { errorText } from "../api/client";
import { Loading, StatusChip, useApi } from "./common";
import { date, datetime, money } from "../utils/format";
import { useCan } from "../utils/permissions";

/** Transaction → classification history → original statement rows (drill-down end point). */
export default function TransactionDrawer({ id, onClose, onChanged, canClassify: allowed = true }) {
  const canClassify = useCan()("classify") && allowed;
  const { data, loading, reload } = useApi(id ? `/transactions/${id}` : null, null, { enabled: !!id });
  const { data: cats } = useApi("/categories", { include_inactive: false }, { enabled: !!id });
  const [form, setForm] = useState({ category_id: "", subcategory_id: "", merchant: "" });
  const [msg, setMsg] = useState(null);
  const t = data?.transaction;
  const catName = (cid) => cats?.find((c) => c.category_id === cid)?.category_name || cid;
  const subs = cats?.find((c) => c.category_id === form.category_id)?.subcategories || [];

  const save = async () => {
    try {
      await api.post(`/transactions/${id}/classification`, { category_id: form.category_id, subcategory_id: form.subcategory_id || null,
        merchant: form.merchant || null });
      setMsg({ type: "success", text: "Saved as manually verified" });
      reload();
      onChanged?.();
    } catch (e) {
      setMsg({ type: "error", text: errorText(e) });
    }
  };

  return (
    <Drawer anchor="right" open={!!id} onClose={onClose} PaperProps={{ sx: { width: { xs: "100%", md: 620 } } }}>
      <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ p: 2 }}>
        <Typography variant="h6">Transaction</Typography>
        <IconButton onClick={onClose} aria-label="close"><CloseIcon /></IconButton>
      </Stack>
      <Divider />
      {loading || !t ? <Loading /> : (
        <Box sx={{ p: 2, overflow: "auto" }}>
          <Typography variant="body1" sx={{ fontFamily: "monospace", mb: 1, wordBreak: "break-word" }}>{t.description}</Typography>
          <Stack direction="row" spacing={1} sx={{ mb: 2 }} flexWrap="wrap" useFlexGap>
            <Chip size="small" label={t.transaction_type === "debit" ? "Debit (money out)" : "Credit (money in)"} />
            {t.is_internal && <Chip size="small" color="info" label="Own-account transfer" />}
            {t.needs_review && <Chip size="small" color="warning" label="Needs review" />}
            {t.manually_verified && <Chip size="small" color="success" label="Manually verified" />}
          </Stack>
          <Table size="small">
            <TableBody>
              {[["Date", date(t.transaction_date)], ["Amount", money(t.debit_amount ?? t.credit_amount, t.currency)],
                ["Balance after", money(t.balance, t.currency)], ["Account", `${t.bank_name} XXXX${t.account_last4 || ""}`],
                ["Reference", t.reference_number || "—"], ["Channel", t.payment_channel || "—"], ["Counterparty", t.counterparty_name || "—"],
                ["Category", `${t.category_name || "Not categorised"}${t.subcategory_name ? " › " + t.subcategory_name : ""}`],
                ["Merchant", t.merchant_name || "—"],
                ["AI confidence", t.confidence_score != null ? `${(Number(t.confidence_score) * 100).toFixed(0)}%` : "—"]].map(([k, v]) => (
                <TableRow key={k}><TableCell sx={{ color: "text.secondary", width: 140 }}>{k}</TableCell><TableCell>{v}</TableCell></TableRow>
              ))}
            </TableBody>
          </Table>
          {data.transfer && (
            <Alert severity="info" sx={{ mt: 2 }}>Transfer match ({data.transfer.status}): {data.transfer.reason}</Alert>
          )}

          {canClassify && (
            <>
              <Typography variant="subtitle2" sx={{ mt: 3, mb: 1 }}>Correct the category (never overwritten by later AI runs)</Typography>
              <Stack direction={{ xs: "column", sm: "row" }} spacing={1}>
                <TextField select size="small" label="Category" value={form.category_id} sx={{ minWidth: 180 }}
                  onChange={(e) => setForm({ ...form, category_id: e.target.value, subcategory_id: "" })}>
                  {(cats || []).filter((c) => c.allowed_direction === "both" || c.allowed_direction === t.transaction_type)
                    .map((c) => <MenuItem key={c.category_id} value={c.category_id}>{c.category_name}</MenuItem>)}
                </TextField>
                <TextField select size="small" label="Subcategory" value={form.subcategory_id} sx={{ minWidth: 160 }} disabled={!subs.length}
                  onChange={(e) => setForm({ ...form, subcategory_id: e.target.value })}>
                  <MenuItem value="">—</MenuItem>
                  {subs.map((s) => <MenuItem key={s.subcategory_id} value={s.subcategory_id}>{s.subcategory_name}</MenuItem>)}
                </TextField>
                <TextField size="small" label="Merchant" value={form.merchant} onChange={(e) => setForm({ ...form, merchant: e.target.value })} />
                <Button variant="contained" disabled={!form.category_id} onClick={save}>Save</Button>
              </Stack>
              {msg && <Alert severity={msg.type} sx={{ mt: 1 }}>{msg.text}</Alert>}
            </>
          )}

          <Typography variant="subtitle2" sx={{ mt: 3, mb: 1 }}>Original statement source{data.sources.length > 1 ? "s (overlapping statements)" : ""}</Typography>
          {data.sources.map((s) => (
            <Box key={s.source_id} sx={{ p: 1.5, mb: 1, border: 1, borderColor: "divider", borderRadius: 1 }}>
              <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 0.5 }}>
                <Typography variant="body2" fontWeight={600}>{s.file_name}</Typography>
                <Chip size="small" label={s.match_type.replace("_", " ")} />
                <Typography variant="caption" color="text.secondary">
                  {s.source_page_number ? `page ${s.source_page_number} · ` : ""}row {s.source_row_number ?? "—"}
                </Typography>
              </Stack>
              <Box component="pre" sx={{ m: 0, fontSize: 12, whiteSpace: "pre-wrap", color: "text.secondary" }}>
                {JSON.stringify(s.original_record.raw ?? s.original_record, null, 1)}
              </Box>
            </Box>
          ))}

          <Typography variant="subtitle2" sx={{ mt: 3, mb: 1 }}>Classification history</Typography>
          <Table size="small">
            <TableBody>
              {data.classifications.map((c) => (
                <TableRow key={c.classification_id} sx={{ opacity: c.is_current ? 1 : 0.6 }}>
                  <TableCell>{datetime(c.classified_at)}</TableCell>
                  <TableCell>{catName(c.category_id)}</TableCell>
                  <TableCell><StatusChip value={c.classification_status} /></TableCell>
                  <TableCell>{(Number(c.confidence_score) * 100).toFixed(0)}%</TableCell>
                  <TableCell sx={{ fontSize: 12 }}>{c.model_name} · {c.prompt_version}<br />{c.classification_reason}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Box>
      )}
    </Drawer>
  );
}
