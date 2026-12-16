import { useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, ListItemIcon, Menu, MenuItem, Paper, Stack,
  TablePagination, TextField, ToggleButton, ToggleButtonGroup, Typography,
} from "@mui/material";
import { alpha } from "@mui/material/styles";
import CasesIcon from "@mui/icons-material/WorkRounded";
import AddIcon from "@mui/icons-material/AddRounded";
import OpenIcon from "@mui/icons-material/ArrowForwardRounded";
import MoreIcon from "@mui/icons-material/MoreVertRounded";
import EditIcon from "@mui/icons-material/EditRounded";
import LockIcon from "@mui/icons-material/LockRounded";
import LockOpenIcon from "@mui/icons-material/LockOpenRounded";
import DeleteIcon from "@mui/icons-material/DeleteOutlineRounded";
import { useDispatch, useSelector } from "react-redux";
import api, { errorText } from "../api/client";
import { SearchField } from "../components/bits";
import { EmptyState, ErrorAlert, Loading, PageHeader, useApi } from "../components/common";
import { caseInfo, closeCase, openCase } from "../store";
import { date, datetime, num } from "../utils/format";

const MANAGE = new Set(["owner", "admin", "analyst"]);
const DELETE = new Set(["owner", "admin"]);

function CaseDialog({ open, initial, onClose, onSaved }) {
  const [form, setForm] = useState(initial || { name: "", description: "" });
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    setError(null);
    try {
      const body = { name: form.name.trim(), description: form.description?.trim() || null };
      const r = initial?.case_id ? await api.patch(`/cases/${initial.case_id}`, body) : await api.post("/cases", body);
      onSaved(r.data, !initial?.case_id);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open={open} onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>{initial?.case_id ? `Edit ${initial.case_number}` : "New case"}</DialogTitle>
      <DialogContent>
        <ErrorAlert error={error} />
        {!initial?.case_id && (
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
            A case keeps its own people, accounts, statements, transactions and AI results. Nothing is matched or merged with other cases,
            so the same customer or statement can be analysed in several cases independently. A unique case number is assigned automatically.
          </Typography>
        )}
        <TextField autoFocus fullWidth label="Case name" value={form.name} sx={{ mt: 1 }} inputProps={{ maxLength: 200 }}
          onChange={(e) => setForm({ ...form, name: e.target.value })} onKeyDown={(e) => e.key === "Enter" && form.name.trim() && save()} />
        <TextField fullWidth multiline minRows={2} label="Description (optional)" value={form.description || ""} sx={{ mt: 2 }}
          onChange={(e) => setForm({ ...form, description: e.target.value })} />
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="contained" disabled={!form.name.trim() || busy} onClick={save}>{initial?.case_id ? "Save" : "Create case"}</Button>
      </DialogActions>
    </Dialog>
  );
}

function DeleteDialog({ target, onClose, onDeleted }) {
  const [typed, setTyped] = useState("");
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  if (!target) return null;
  const c = target.counts || {};
  const remove = async () => {
    setBusy(true);
    setError(null);
    try {
      await api.delete(`/cases/${target.case_id}`, { params: { confirm: typed.trim() } });
      onDeleted(target);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="sm">
      <DialogTitle>Delete {target.case_number}?</DialogTitle>
      <DialogContent>
        <ErrorAlert error={error} />
        <Alert severity="error" sx={{ mb: 2 }}>
          This permanently deletes <b>{target.name}</b> and everything in it: {num(c.files)} files, {num(c.statements)} statements,{" "}
          {num(c.transactions)} transactions, {num(c.accounts)} accounts and {num(c.persons)} people, with their AI categories and reviews.
          Other cases are not affected.
        </Alert>
        <TextField fullWidth autoFocus label={`Type ${target.case_number} to confirm`} value={typed} onChange={(e) => setTyped(e.target.value)} />
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button color="error" variant="contained" disabled={typed.trim() !== target.case_number || busy} onClick={remove}>Delete case</Button>
      </DialogActions>
    </Dialog>
  );
}

function Count({ label, value }) {
  return (
    <Box sx={{ minWidth: 70 }}>
      <Typography sx={{ fontWeight: 700, fontSize: 17, fontVariantNumeric: "tabular-nums" }}>{num(value)}</Typography>
      <Typography variant="caption" color="text.secondary">{label}</Typography>
    </Box>
  );
}

function CaseCard({ c, current, canManage, canDelete, onOpen, onEdit, onToggle, onDelete }) {
  const [menu, setMenu] = useState(null);
  const k = c.counts || {};
  const period = k.period_start ? `${date(k.period_start)} – ${date(k.period_end)}` : "No transactions yet";
  return (
    <Paper variant="outlined" sx={{ p: 2.25, display: "flex", flexDirection: "column", gap: 1.5, borderRadius: 3,
      borderColor: current ? "primary.main" : "divider", boxShadow: current ? (t) => `0 0 0 1px ${t.palette.primary.main}` : "none",
      opacity: c.status === "closed" ? 0.8 : 1 }}>
      <Stack direction="row" spacing={1} alignItems="flex-start">
        <Box sx={{ flex: 1, minWidth: 0 }}>
          <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
            <Chip size="small" label={c.case_number} sx={{ fontWeight: 700, fontFamily: "monospace", bgcolor: (t) => alpha(t.palette.primary.main, 0.1), color: "primary.main" }} />
            {c.status === "closed" && <Chip size="small" icon={<LockIcon />} label="Closed" variant="outlined" />}
            {current && <Chip size="small" color="primary" label="Open now" />}
            {k.active_jobs > 0 && <Chip size="small" color="info" variant="outlined" label={`Processing · ${k.active_jobs}`} />}
            {k.open_reviews > 0 && <Chip size="small" color="warning" variant="outlined" label={`${k.open_reviews} to review`} />}
          </Stack>
          <Typography variant="h6" sx={{ mt: 1, fontSize: 17, wordBreak: "break-word" }}>{c.name}</Typography>
          {c.description && <Typography variant="body2" color="text.secondary" sx={{ mt: 0.25, wordBreak: "break-word" }}>{c.description}</Typography>}
        </Box>
        {canManage && (
          <>
            <IconButton size="small" onClick={(e) => setMenu(e.currentTarget)} aria-label="case actions"><MoreIcon /></IconButton>
            <Menu anchorEl={menu} open={!!menu} onClose={() => setMenu(null)}>
              <MenuItem onClick={() => { setMenu(null); onEdit(c); }}><ListItemIcon><EditIcon fontSize="small" /></ListItemIcon>Rename / edit</MenuItem>
              <MenuItem onClick={() => { setMenu(null); onToggle(c); }}>
                <ListItemIcon>{c.status === "open" ? <LockIcon fontSize="small" /> : <LockOpenIcon fontSize="small" />}</ListItemIcon>
                {c.status === "open" ? "Close case" : "Reopen case"}
              </MenuItem>
              {canDelete && (
                <MenuItem onClick={() => { setMenu(null); onDelete(c); }} sx={{ color: "error.main" }}>
                  <ListItemIcon><DeleteIcon fontSize="small" color="error" /></ListItemIcon>Delete case…
                </MenuItem>
              )}
            </Menu>
          </>
        )}
      </Stack>
      <Stack direction="row" spacing={2} flexWrap="wrap" useFlexGap>
        <Count label="statements" value={k.statements} />
        <Count label="transactions" value={k.transactions} />
        <Count label="accounts" value={k.accounts} />
        <Count label="people" value={k.persons} />
      </Stack>
      <Typography variant="caption" color="text.secondary">
        {period} · {k.files ? `${num(k.files)} files, last upload ${datetime(k.last_upload_at)}` : "No files uploaded"} · created {date(c.created_at)}
      </Typography>
      <Box sx={{ mt: "auto" }}>
        <Button fullWidth variant={current ? "contained" : "outlined"} endIcon={<OpenIcon />} onClick={() => onOpen(c)}>
          {current ? "Continue" : "Open case"}
        </Button>
      </Box>
    </Paper>
  );
}

export default function Cases() {
  const dispatch = useDispatch();
  const navigate = useNavigate();
  const { workspaces, workspaceId } = useSelector((s) => s.auth);
  const currentId = useSelector((s) => s.case.caseId);
  const role = workspaces.find((w) => w.workspace_id === workspaceId)?.role;
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("all");
  const [page, setPage] = useState(0);
  const [pageSize, setPageSize] = useState(12);
  const [dialog, setDialog] = useState(null); // {} = new, case = edit
  const [deleting, setDeleting] = useState(null);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState(null);
  const list = useApi("/cases", { search: search || undefined, status: status === "all" ? undefined : status, page: page + 1, page_size: pageSize });

  const open = (c) => {
    dispatch(openCase(c));
    navigate("/dashboard");
  };
  const toggle = async (c) => {
    try {
      const r = await api.patch(`/cases/${c.case_id}`, { status: c.status === "open" ? "closed" : "open" });
      dispatch(caseInfo(r.data));
      list.reload(true);
    } catch (e) {
      setError(errorText(e));
    }
  };

  return (
    <>
      <PageHeader icon={<CasesIcon />} title="Cases"
        subtitle="Each case is an independent workspace for one investigation or customer file: its statements, people, accounts, transactions and AI categories are never matched or merged with another case."
        actions={MANAGE.has(role) && <Button variant="contained" startIcon={<AddIcon />} onClick={() => setDialog({})}>New case</Button>} />
      <ErrorAlert error={error || list.error} />
      {notice && <Alert severity="success" onClose={() => setNotice(null)} sx={{ mb: 2 }}>{notice}</Alert>}
      <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5} sx={{ mb: 2 }} alignItems={{ sm: "center" }}>
        <SearchField value={search} onChange={(e) => { setSearch(e.target.value); setPage(0); }} placeholder="Search case name or number" />
        <ToggleButtonGroup size="small" exclusive value={status} onChange={(_e, v) => { if (v) { setStatus(v); setPage(0); } }}>
          <ToggleButton value="all">All</ToggleButton>
          <ToggleButton value="open">Open</ToggleButton>
          <ToggleButton value="closed">Closed</ToggleButton>
        </ToggleButtonGroup>
        <Box sx={{ flex: 1 }} />
        {list.data && <Typography variant="body2" color="text.secondary">{num(list.data.total)} case{list.data.total === 1 ? "" : "s"}</Typography>}
      </Stack>

      {!list.data && list.loading && <Loading />}
      {list.data?.total === 0 && (
        <EmptyState title={search || status !== "all" ? "No matching cases" : "No cases yet"} icon={<CasesIcon fontSize="large" />}>
          {search || status !== "all" ? "Try another search." : (
            <>
              Create a case, then upload its bank statements (single files or a whole folder).
              {MANAGE.has(role) && <Box sx={{ mt: 2 }}><Button variant="contained" startIcon={<AddIcon />} onClick={() => setDialog({})}>Create the first case</Button></Box>}
            </>
          )}
        </EmptyState>
      )}
      <Box sx={{ display: "grid", gap: 2, gridTemplateColumns: { xs: "1fr", md: "1fr 1fr", xl: "1fr 1fr 1fr" } }}>
        {(list.data?.items || []).map((c) => (
          <CaseCard key={c.case_id} c={c} current={c.case_id === currentId} canManage={MANAGE.has(role)} canDelete={DELETE.has(role)}
            onOpen={open} onEdit={(x) => setDialog(x)} onToggle={toggle} onDelete={setDeleting} />
        ))}
      </Box>
      {list.data?.total > pageSize && (
        <TablePagination component="div" count={list.data.total} page={page} rowsPerPage={pageSize} rowsPerPageOptions={[12, 24, 48]}
          onPageChange={(_e, p) => setPage(p)} onRowsPerPageChange={(e) => { setPageSize(+e.target.value); setPage(0); }} />
      )}

      {dialog && (
        <CaseDialog open initial={dialog.case_id ? dialog : null} onClose={() => setDialog(null)}
          onSaved={(c, created) => {
            setDialog(null);
            dispatch(caseInfo(c));
            if (created) open(c);
            else list.reload(true);
          }} />
      )}
      <DeleteDialog target={deleting} onClose={() => setDeleting(null)}
        onDeleted={(c) => {
          setDeleting(null);
          if (c.case_id === currentId) dispatch(closeCase());
          setNotice(`${c.case_number} "${c.name}" and all its data were deleted.`);
          list.reload(true);
        }} />
    </>
  );
}
