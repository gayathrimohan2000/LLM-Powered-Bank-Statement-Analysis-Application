import { useEffect, useState } from "react";
import PageIcon from "@mui/icons-material/GroupsRounded";
import EditIcon from "@mui/icons-material/EditOutlined";
import DashIcon from "@mui/icons-material/SpaceDashboardOutlined";
import MailIcon from "@mui/icons-material/MailOutlineRounded";
import PhoneIcon from "@mui/icons-material/PhoneIphoneRounded";
import {
  Alert, Avatar, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, MenuItem, Stack, Table, TableBody, TableCell, TableHead,
  TablePagination, TableRow, TextField, Tooltip, Typography,
} from "@mui/material";
import { alpha } from "@mui/material/styles";
import { SearchField, TableCard } from "../components/bits";
import { useDispatch } from "react-redux";
import { useNavigate } from "react-router-dom";
import api, { errorText } from "../api/client";
import { EmptyState, ErrorAlert, Loading, PageHeader, StatusChip, useApi } from "../components/common";
import { setScope } from "../store";
import { date, num } from "../utils/format";
import { useCan } from "../utils/permissions";

function EditPerson({ person, onClose, onSaved }) {
  const [form, setForm] = useState({ full_name: person.full_name || "", pan_number: "", date_of_birth: person.date_of_birth || "",
    address: person.address || "", email: person.email || "", mobile_number: person.mobile_number || "",
    verification_status: person.verification_status === "auto_verified" ? "verified" : person.verification_status });
  const [err, setErr] = useState(null);
  const [revealed, setRevealed] = useState(null);
  const can = useCan();
  const editable = can("review"); // analysts, reviewers, admins and owners correct personal information
  const { data: accounts } = useApi(`/persons/${person.person_id}/accounts`);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const save = async () => {
    const body = Object.fromEntries(Object.entries(form).filter(([k, v]) => !(k === "pan_number" && !v)).map(([k, v]) => [k, v === "" ? null : v]));
    try {
      await api.patch(`/persons/${person.person_id}`, body);
      onSaved();
    } catch (e) {
      setErr(errorText(e));
    }
  };
  const reveal = async () => {
    try {
      const r = await api.post(`/persons/${person.person_id}/reveal`);
      setRevealed(r.data.pan_number || "No PAN on record");
    } catch (e) {
      setErr(errorText(e));
    }
  };
  return (
    <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>Personal information{editable ? "" : " (read-only)"}</DialogTitle>
      <DialogContent>
        <ErrorAlert error={err} />
        <Box component="fieldset" disabled={!editable} sx={{ border: 0, p: 0, m: 0, minWidth: 0 }}>
        <Stack spacing={2} sx={{ mt: 1 }}>
          <TextField label="Full name" value={form.full_name} onChange={set("full_name")} />
          <Stack direction="row" spacing={1} alignItems="center">
            <TextField label={`PAN (current: ${person.pan_masked || "none"})`} placeholder="Leave empty to keep" value={form.pan_number}
              onChange={set("pan_number")} sx={{ flex: 1 }} />
            {can("reveal_sensitive") && <Button size="small" onClick={reveal}>Reveal</Button>}
          </Stack>
          {revealed && <Alert severity="info">PAN: {revealed} (this access was audited)</Alert>}
          <TextField label="Date of birth" type="date" InputLabelProps={{ shrink: true }} value={form.date_of_birth} onChange={set("date_of_birth")} />
          <TextField label="Address" multiline minRows={2} value={form.address} onChange={set("address")} />
          <Stack direction="row" spacing={1}>
            <TextField label="Email" value={form.email} onChange={set("email")} sx={{ flex: 1 }} />
            <TextField label="Mobile" value={form.mobile_number} onChange={set("mobile_number")} sx={{ flex: 1 }} />
          </Stack>
          <TextField select label="Verification" value={form.verification_status} onChange={set("verification_status")}>
            {["verified", "pending_review", "rejected"].map((v) => <MenuItem key={v} value={v}>{v.replace("_", " ")}</MenuItem>)}
          </TextField>
          <Box>
            <Typography variant="subtitle2" gutterBottom>Linked accounts</Typography>
            {(accounts || []).map((a) => (
              <Typography key={a.account_id} variant="body2">
                {a.bank_name} {a.account_number_masked} · {a.holders.find((h) => h.person_id === person.person_id)?.ownership_type} · {a.transaction_count} txns
              </Typography>
            ))}
            {accounts?.length === 0 && <Typography variant="body2" color="text.secondary">None</Typography>}
          </Box>
        </Stack>
        </Box>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>{editable ? "Cancel" : "Close"}</Button>
        {editable && <Button variant="contained" onClick={save}>Save</Button>}
      </DialogActions>
    </Dialog>
  );
}

const initials = (name) => (name || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase();

export default function Persons() {
  const [page, setPage] = useState(0);
  const [pageSize, setPageSize] = useState(25);
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [editing, setEditing] = useState(null);
  useEffect(() => { const t = setTimeout(() => { setSearch(q); setPage(0); }, 300); return () => clearTimeout(t); }, [q]);
  const { data, error, loading, reload } = useApi("/persons", { page: page + 1, page_size: pageSize, search: search || undefined });
  const dispatch = useDispatch();
  const navigate = useNavigate();
  return (
    <>
      <PageHeader icon={<PageIcon />} title="People" subtitle="Account holders identified in statements. People are merged only with your confirmation — never by name alone." />
      <ErrorAlert error={error} />
      <TableCard title="Account holders" count={`${num(data?.total || 0)} people`}
        toolbar={<SearchField value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search by name" />}
        footer={data?.total > 0 && (
          <TablePagination component="div" count={data.total} page={page} rowsPerPage={pageSize} rowsPerPageOptions={[25, 50, 100]}
            onPageChange={(_e, pg) => setPage(pg)} onRowsPerPageChange={(e) => { setPageSize(+e.target.value); setPage(0); }} />
        )}>
        {loading && !data ? <Loading /> : data?.total === 0 ? <Box sx={{ p: 2 }}><EmptyState title="No people yet">Upload statements to identify account holders.</EmptyState></Box> : (
          <Table size="small" sx={{ minWidth: 900 }}>
            <TableHead>
              <TableRow>
                <TableCell>Person</TableCell><TableCell>PAN</TableCell><TableCell>Date of birth</TableCell><TableCell>Contact</TableCell>
                <TableCell align="right">Accounts</TableCell><TableCell>Verification</TableCell><TableCell align="right">Actions</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {(data?.items || []).map((p) => (
                <TableRow key={p.person_id} hover>
                  <TableCell>
                    <Stack direction="row" spacing={1.25} alignItems="center">
                      <Avatar sx={{ width: 34, height: 34, fontSize: 13, fontWeight: 700, bgcolor: (t) => alpha(t.palette.primary.main, 0.12), color: "primary.main" }}>
                        {initials(p.full_name)}
                      </Avatar>
                      <Box sx={{ minWidth: 0 }}>
                        <Typography variant="body2" fontWeight={700} noWrap>{p.full_name || "Unnamed person"}</Typography>
                        {p.address && <Typography variant="caption" color="text.secondary" noWrap component="div" sx={{ maxWidth: 260 }}>{p.address}</Typography>}
                      </Box>
                    </Stack>
                  </TableCell>
                  <TableCell>{p.pan_masked ? <Chip size="small" label={p.pan_masked} sx={{ fontFamily: "ui-monospace, Consolas, monospace", letterSpacing: ".06em" }} />
                    : <Typography variant="caption" color="text.disabled">Not found</Typography>}</TableCell>
                  <TableCell sx={{ whiteSpace: "nowrap" }}>{p.date_of_birth ? date(p.date_of_birth) : <Typography variant="caption" color="text.disabled">—</Typography>}</TableCell>
                  <TableCell>
                    {p.email && <Stack direction="row" spacing={0.5} alignItems="center"><MailIcon sx={{ fontSize: 14, color: "text.disabled" }} /><Typography variant="caption">{p.email}</Typography></Stack>}
                    {p.mobile_number && <Stack direction="row" spacing={0.5} alignItems="center"><PhoneIcon sx={{ fontSize: 14, color: "text.disabled" }} /><Typography variant="caption">{p.mobile_number}</Typography></Stack>}
                    {!p.email && !p.mobile_number && <Typography variant="caption" color="text.disabled">—</Typography>}
                  </TableCell>
                  <TableCell align="right"><Chip size="small" label={p.account_count} /></TableCell>
                  <TableCell><StatusChip value={p.verification_status} /></TableCell>
                  <TableCell align="right" sx={{ whiteSpace: "nowrap" }}>
                    <Tooltip title="Details"><IconButton size="small" onClick={() => setEditing(p)}><EditIcon fontSize="small" /></IconButton></Tooltip>
                    <Tooltip title="Dashboard for this person"><IconButton size="small"
                      onClick={() => { dispatch(setScope({ view: "person", person_id: p.person_id, bank_id: "", account_id: "", statement_id: "" })); navigate("/dashboard"); }}>
                      <DashIcon fontSize="small" /></IconButton></Tooltip>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </TableCard>
      {editing && <EditPerson person={editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); reload(); }} />}
    </>
  );
}
