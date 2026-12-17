import { useState } from "react";
import PageIcon from "@mui/icons-material/AccountBalanceRounded";
import {
  Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, MenuItem, Paper, Stack, TextField, Typography,
} from "@mui/material";
import CloseIcon from "@mui/icons-material/Close";
import EditIcon from "@mui/icons-material/EditOutlined";
import DashIcon from "@mui/icons-material/SpaceDashboardOutlined";
import { useDispatch, useSelector } from "react-redux";
import AccountCard from "../components/AccountCard";
import { BankFilter } from "../components/ScopeBar";
import { useNavigate } from "react-router-dom";
import api, { errorText } from "../api/client";
import { EmptyState, ErrorAlert, Loading, PageHeader, StatusChip, useApi } from "../components/common";
import { setScope } from "../store";
import { num } from "../utils/format";
import { useCan } from "../utils/permissions";

function AccountDialog({ account, onClose, onSaved }) {
  const [acc, setAcc] = useState(account);
  const [form, setForm] = useState({ account_type: account.account_type || "", branch_name: account.branch_name || "",
    customer_id: account.customer_id || "", currency: account.currency || "",
    verification_status: account.verification_status === "auto_verified" ? "verified" : account.verification_status });
  const [holder, setHolder] = useState({ person_id: "", ownership_type: "joint" });
  const [err, setErr] = useState(null);
  const can = useCan();
  const editable = can("review");
  const [revealed, setRevealed] = useState(null);
  const { data: opts } = useApi("/dashboard/options");
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const call = async (fn) => {
    try {
      const r = await fn();
      if (r?.data?.account_id) setAcc(r.data);
      setErr(null);
      return r;
    } catch (e) {
      setErr(errorText(e));
      return null;
    }
  };
  return (
    <Dialog open onClose={() => onSaved()} maxWidth="sm" fullWidth>
      <DialogTitle>{acc.bank_name} {acc.account_number_masked}</DialogTitle>
      <DialogContent>
        <ErrorAlert error={err} />
        {acc.is_masked && <Alert severity="warning" sx={{ mb: 1 }}>Only a masked account number is known — it is not used as a unique identifier.</Alert>}
        <Stack spacing={2} sx={{ mt: 1 }}>
          <Stack direction="row" spacing={1} alignItems="center">
            <Typography variant="body2" sx={{ flex: 1 }}>IFSC {acc.ifsc_code || "—"} · {acc.statement_count} statements · {num(acc.transaction_count)} transactions</Typography>
            {can("reveal_sensitive") && <Button size="small" onClick={() => call(async () => {
              const r = await api.post(`/accounts/${acc.account_id}/reveal`);
              setRevealed(r.data.account_number || "Not available");
            })}>Reveal number</Button>}
          </Stack>
          {revealed && <Alert severity="info">Account number: {revealed} (this access was audited)</Alert>}
          <Box component="fieldset" disabled={!editable} sx={{ border: 0, p: 0, m: 0, minWidth: 0, display: "flex", flexDirection: "column", gap: 2 }}>
          <Stack direction="row" spacing={1}>
            <TextField label="Account type" value={form.account_type} onChange={set("account_type")} sx={{ flex: 1 }} />
            <TextField label="Currency" value={form.currency} onChange={set("currency")} sx={{ width: 110 }} inputProps={{ maxLength: 3 }} />
          </Stack>
          <Stack direction="row" spacing={1}>
            <TextField label="Branch" value={form.branch_name} onChange={set("branch_name")} sx={{ flex: 1 }} />
            <TextField label="Customer ID" value={form.customer_id} onChange={set("customer_id")} sx={{ flex: 1 }} />
          </Stack>
          <TextField select label="Verification" value={form.verification_status} onChange={set("verification_status")}>
            {["verified", "pending_review", "rejected"].map((v) => <MenuItem key={v} value={v}>{v.replace("_", " ")}</MenuItem>)}
          </TextField>
          </Box>
          <Box>
            <Typography variant="subtitle2" gutterBottom>Account holders</Typography>
            {acc.holders.map((h) => (
              <Stack key={h.holder_id} direction="row" alignItems="center" spacing={1}>
                <Typography variant="body2" sx={{ flex: 1 }}>{h.full_name || "Unnamed"} · {h.ownership_type}</Typography>
                <StatusChip value={h.verification_status} />
                {editable && (
                  <IconButton size="small" aria-label="remove holder" onClick={() => call(() => api.delete(`/accounts/${acc.account_id}/holders/${h.holder_id}`))}>
                    <CloseIcon fontSize="small" />
                  </IconButton>
                )}
              </Stack>
            ))}
            {editable && <Stack direction="row" spacing={1} sx={{ mt: 1 }}>
              <TextField select size="small" label="Add holder" value={holder.person_id} sx={{ flex: 1 }}
                onChange={(e) => setHolder({ ...holder, person_id: e.target.value })}>
                {(opts?.persons || []).map((p) => <MenuItem key={p.id} value={p.id}>{p.label}</MenuItem>)}
              </TextField>
              <TextField select size="small" value={holder.ownership_type} onChange={(e) => setHolder({ ...holder, ownership_type: e.target.value })}>
                <MenuItem value="primary">primary</MenuItem><MenuItem value="joint">joint</MenuItem>
              </TextField>
              <Button disabled={!holder.person_id} onClick={() => call(() => api.post(`/accounts/${acc.account_id}/holders`, holder))}>Add</Button>
            </Stack>}
          </Box>
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={() => onSaved()}>Close</Button>
        {editable && <Button variant="contained" onClick={async () => {
          const body = Object.fromEntries(Object.entries(form).map(([k, v]) => [k, v === "" ? null : v]));
          if (await call(() => api.patch(`/accounts/${acc.account_id}`, body))) onSaved();
        }}>Save</Button>}
      </DialogActions>
    </Dialog>
  );
}

export default function Accounts() {
  const scope = useSelector((s) => s.scope);
  const [personId, setPersonId] = useState("");
  const [editing, setEditing] = useState(null);
  const { data: opts } = useApi("/dashboard/options");
  const { data, error, loading, reload } = useApi("/dashboard/accounts-profile",
    { bank_id: scope.bank_id || undefined, account_id: scope.account_id || undefined, person_id: personId || undefined });
  const dispatch = useDispatch();
  const navigate = useNavigate();
  const toDashboard = (a) => { dispatch(setScope({ view: "account", bank_id: a.bank_id, account_id: a.account_id })); navigate("/dashboard"); };
  return (
    <>
      <PageHeader icon={<PageIcon />} title="Bank accounts"
        subtitle="Masked numbers are shown. Full numbers are encrypted and revealed only to admins, with an audit entry." />
      <Paper sx={{ p: { xs: 1.5, md: 2 }, mb: 2.5 }}>
        <BankFilter trailing={
          <TextField select size="small" label="Holder" value={personId} sx={{ minWidth: 220, ml: { md: "auto" } }} onChange={(e) => setPersonId(e.target.value)}>
            <MenuItem value="">Everyone</MenuItem>
            {(opts?.persons || []).map((p) => <MenuItem key={p.id} value={p.id}>{p.label}</MenuItem>)}
          </TextField>
        } />
      </Paper>
      <ErrorAlert error={error} />
      {loading && !data ? <Loading /> : !data?.length ? <EmptyState title="No accounts">Upload statements to add bank accounts.</EmptyState> : (
        <>
          <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 1.5 }}>
            <Typography variant="h6" sx={{ fontSize: 17 }}>Accounts</Typography><Chip size="small" label={data.length} />
          </Stack>
          <Box sx={{ display: "grid", gap: 2, gridTemplateColumns: { xs: "1fr", sm: "repeat(2, 1fr)", lg: "repeat(3, 1fr)", xl: "repeat(4, 1fr)" } }}>
            {data.map((a) => (
              <AccountCard key={a.account_id} a={a} actions={<>
                <Button size="small" variant="outlined" startIcon={<EditIcon />} onClick={() => setEditing(a)} sx={{ flex: 1 }}>Details</Button>
                <Button size="small" variant="contained" startIcon={<DashIcon />} onClick={() => toDashboard(a)} sx={{ flex: 1 }}>Dashboard</Button>
              </>} />
            ))}
          </Box>
          {data.some((a) => a.is_masked || a.verification_status === "pending_review") && (
            <Alert severity="info" sx={{ mt: 2 }}>
              Accounts with a masked number or pending verification are kept separate until you confirm them in Manual Review.
            </Alert>
          )}
        </>
      )}
      {editing && <AccountDialog account={editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); reload(); }} />}
    </>
  );
}
