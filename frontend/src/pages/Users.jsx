import { useState } from "react";
import PageIcon from "@mui/icons-material/AdminPanelSettingsRounded";
import { BRAND } from "../theme";
import {
  Avatar, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Paper, Stack, Switch, Tab, Table, TableBody, TableCell, TableHead,
  TablePagination, TableRow, Tabs, TextField, Typography,
} from "@mui/material";
import { useSelector } from "react-redux";
import api, { errorText } from "../api/client";
import { ErrorAlert, Loading, PageHeader, StatusChip, useApi } from "../components/common";
import { datetime, label } from "../utils/format";

const ROLES = ["owner", "admin", "analyst", "reviewer", "viewer"];
const ROLE_HELP = {
  owner: "Everything, including adding owners. Sees every case",
  admin: "Everything except managing owners: members, case access, AI settings, deleting data. Sees every case",
  analyst: "Creates cases; uploads, reviews, classifies and exports in the cases they created or were given",
  reviewer: "Works the review queue and corrects categories in the cases they were given (no upload or export)",
  viewer: "Read-only dashboards, reports on screen and the AI assistant in the cases they were given",
};

// What each role may do (mirrors PERMISSIONS in backend/app/core/deps.py, which enforces it).
const MATRIX = [
  ["See every case of the workspace", ["owner", "admin"]],
  ["Give members access to a case", ["owner", "admin"]],
  ["Create, rename and close cases", ["owner", "admin", "analyst"]],
  ["Upload statements", ["owner", "admin", "analyst"]],
  ["Review items and correct categories", ["owner", "admin", "analyst", "reviewer"]],
  ["Export reports", ["owner", "admin", "analyst"]],
  ["View dashboards and use the AI assistant", ["owner", "admin", "analyst", "reviewer", "viewer"]],
  ["Manage categories", ["owner", "admin", "analyst"]],
  ["Add members and change roles", ["owner", "admin"]],
  ["AI model and prompt settings", ["owner", "admin"]],
  ["Delete files and cases; reveal full PAN / account numbers", ["owner", "admin"]],
];

function RoleMatrix() {
  return (
    <Paper sx={{ p: 2, mt: 2 }}>
      <Typography variant="subtitle1" fontWeight={600}>What each role can do</Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
        Owners and admins see every case of this workspace. Everyone else sees only the cases they created or that an owner or
        admin gave them (Cases → Manage access). Nobody outside this workspace sees any of its cases.
      </Typography>
      <Box sx={{ overflowX: "auto" }}>
        <Table size="small">
          <TableHead>
            <TableRow><TableCell /> {ROLES.map((r) => <TableCell key={r} align="center" sx={{ textTransform: "capitalize" }}>{r}</TableCell>)}</TableRow>
          </TableHead>
          <TableBody>
            {MATRIX.map(([what, roles]) => (
              <TableRow key={what}>
                <TableCell>{what}</TableCell>
                {ROLES.map((r) => <TableCell key={r} align="center" sx={{ color: roles.includes(r) ? "success.main" : "text.disabled" }}>{roles.includes(r) ? "✓" : "—"}</TableCell>)}
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Box>
    </Paper>
  );
}

function AddMember({ onClose, onSaved }) {
  const [form, setForm] = useState({ email: "", full_name: "", password: "", role: "viewer" });
  const [err, setErr] = useState(null);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const save = async () => {
    try {
      await api.post("/workspaces/current/members", { ...form, password: form.password || null });
      onSaved();
    } catch (e) {
      setErr(errorText(e));
    }
  };
  return (
    <Dialog open onClose={onClose} maxWidth="xs" fullWidth>
      <DialogTitle>Add member</DialogTitle>
      <DialogContent>
        <ErrorAlert error={err} />
        <Stack spacing={2} sx={{ mt: 1 }}>
          <TextField label="Email" type="email" value={form.email} onChange={set("email")} />
          <TextField label="Full name" value={form.full_name} onChange={set("full_name")} />
          <TextField label="Initial password" type="password" value={form.password} onChange={set("password")}
            helperText="Needed only for new users (min. 10 characters)" />
          <TextField select label="Role" value={form.role} onChange={set("role")} helperText={ROLE_HELP[form.role]}>
            {ROLES.filter((r) => r !== "owner").map((r) => <MenuItem key={r} value={r}>{r}</MenuItem>)}
          </TextField>
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="contained" onClick={save} disabled={!form.email || !form.full_name}>Add</Button>
      </DialogActions>
    </Dialog>
  );
}

function Members() {
  const me = useSelector((s) => s.auth.user);
  const { data, error, loading, reload } = useApi("/workspaces/current/members");
  const [adding, setAdding] = useState(false);
  const [err, setErr] = useState(null);
  const update = async (m, body) => {
    try {
      await api.patch(`/workspaces/current/members/${m.member_id}`, body);
      setErr(null);
      reload(true);
    } catch (e) {
      setErr(errorText(e));
    }
  };
  const remove = async (m) => {
    if (!window.confirm(`Remove ${m.email} from this workspace?`)) return;
    try {
      await api.delete(`/workspaces/current/members/${m.member_id}`);
      reload(true);
    } catch (e) {
      setErr(errorText(e));
    }
  };
  return (
    <>
    <Paper sx={{ p: 2 }}>
      <Stack direction="row" justifyContent="space-between" sx={{ mb: 1 }}>
        <Typography variant="subtitle1" fontWeight={600}>Workspace members</Typography>
        <Button variant="contained" size="small" onClick={() => setAdding(true)}>Add member</Button>
      </Stack>
      <ErrorAlert error={error || err} />
      {loading && !data ? <Loading /> : (
        <Table size="small">
          <TableHead><TableRow><TableCell>Name</TableCell><TableCell>Email</TableCell><TableCell>Role</TableCell><TableCell align="right">Cases</TableCell><TableCell>Active</TableCell>
            <TableCell>Added</TableCell><TableCell /></TableRow></TableHead>
          <TableBody>
            {(data || []).map((m) => {
              const self = m.user_id === me?.user_id;
              return (
                <TableRow key={m.member_id} hover>
                  <TableCell>
                    <Stack direction="row" spacing={1.25} alignItems="center">
                      <Avatar sx={{ width: 32, height: 32, fontSize: 13, fontWeight: 700, background: BRAND.gradient }}>{(m.full_name || m.email || "?").slice(0, 1).toUpperCase()}</Avatar>
                      <Typography variant="body2" fontWeight={700}>{m.full_name}{self && <Chip size="small" label="You" sx={{ ml: 1, height: 20 }} />}</Typography>
                    </Stack>
                  </TableCell>
                  <TableCell sx={{ color: "text.secondary" }}>{m.email}</TableCell>
                  <TableCell>
                    <TextField select size="small" value={m.role} disabled={self} onChange={(e) => update(m, { role: e.target.value })}>
                      {ROLES.map((r) => <MenuItem key={r} value={r}>{r}</MenuItem>)}
                    </TextField>
                  </TableCell>
                  <TableCell align="right">
                    {["owner", "admin"].includes(m.role) ? <Typography variant="caption" color="text.secondary">all</Typography> : m.case_count}
                  </TableCell>
                  <TableCell><Switch size="small" checked={m.is_active} disabled={self} onChange={(e) => update(m, { is_active: e.target.checked })} /></TableCell>
                  <TableCell>{datetime(m.created_at)}</TableCell>
                  <TableCell>{!self && <Button size="small" color="error" onClick={() => remove(m)}>Remove</Button>}</TableCell>
                </TableRow>
              );
            })}
          </TableBody>
        </Table>
      )}
      {adding && <AddMember onClose={() => setAdding(false)} onSaved={() => { setAdding(false); reload(true); }} />}
    </Paper>
    <RoleMatrix />
    </>
  );
}

function Audit() {
  const [page, setPage] = useState(0);
  const [action, setAction] = useState("");
  const [open, setOpen] = useState(null);
  const { data, error, loading } = useApi("/audit-logs", { page: page + 1, page_size: 50, action: action || undefined });
  return (
    <Paper sx={{ p: 2 }}>
      <TextField size="small" label="Action (e.g. review.resolve)" value={action} sx={{ mb: 1 }} onChange={(e) => { setAction(e.target.value); setPage(0); }} />
      <ErrorAlert error={error} />
      {loading && !data ? <Loading /> : (
        <>
          <Box sx={{ overflowX: "auto" }}>
            <Table size="small">
              <TableHead><TableRow><TableCell>When</TableCell><TableCell>Action</TableCell><TableCell>Entity</TableCell><TableCell>IP</TableCell><TableCell /></TableRow></TableHead>
              <TableBody>
                {(data?.items || []).map((a) => (
                  <TableRow key={a.audit_id} hover>
                    <TableCell sx={{ whiteSpace: "nowrap", color: "text.secondary" }}>{datetime(a.created_at)}</TableCell>
                    <TableCell><Chip size="small" label={a.action} sx={{ fontFamily: "ui-monospace, Consolas, monospace", fontSize: 12 }} /></TableCell>
                    <TableCell>{a.entity_type || ""}</TableCell>
                    <TableCell>{a.ip_address || ""}</TableCell>
                    <TableCell>{(a.before_data || a.after_data) && <Button size="small" onClick={() => setOpen(a)}>Details</Button>}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Box>
          <TablePagination component="div" count={data?.total || 0} page={page} rowsPerPage={50} rowsPerPageOptions={[50]} onPageChange={(_e, p) => setPage(p)} />
        </>
      )}
      <Dialog open={!!open} onClose={() => setOpen(null)} maxWidth="md" fullWidth>
        <DialogTitle>{open?.action}</DialogTitle>
        <DialogContent>
          {["before_data", "after_data"].map((k) => open?.[k] && (
            <Box key={k} sx={{ mb: 2 }}>
              <Typography variant="subtitle2">{label(k)}</Typography>
              <Box component="pre" sx={{ fontSize: 12, bgcolor: "action.hover", p: 1, borderRadius: 1, overflow: "auto" }}>{JSON.stringify(open[k], null, 2)}</Box>
            </Box>
          ))}
        </DialogContent>
        <DialogActions><Button onClick={() => setOpen(null)}>Close</Button></DialogActions>
      </Dialog>
    </Paper>
  );
}

function Jobs() {
  const [page, setPage] = useState(0);
  const { data, error, loading, reload } = useApi("/jobs", { page: page + 1, page_size: 50 }, { interval: 5000 });
  const act = async (j, what) => {
    try {
      await api.post(`/jobs/${j.job_id}/${what}`);
      reload(true);
    } catch { /* surfaced on next poll */ }
  };
  return (
    <Paper sx={{ p: 2 }}>
      <ErrorAlert error={error} />
      {loading && !data ? <Loading /> : (
        <>
          <Box sx={{ overflowX: "auto" }}>
            <Table size="small">
              <TableHead><TableRow><TableCell>Created</TableCell><TableCell>Type</TableCell><TableCell>Status</TableCell><TableCell>Progress</TableCell>
                <TableCell>Message</TableCell><TableCell align="right">Attempts</TableCell><TableCell /></TableRow></TableHead>
              <TableBody>
                {(data?.items || []).map((j) => (
                  <TableRow key={j.job_id}>
                    <TableCell sx={{ whiteSpace: "nowrap" }}>{datetime(j.created_at)}</TableCell>
                    <TableCell>{label(j.job_type)}</TableCell>
                    <TableCell><StatusChip value={j.job_status} /></TableCell>
                    <TableCell>{j.total_records ? `${j.processed_records}/${j.total_records}` : ""}{j.failed_records ? ` (${j.failed_records} failed)` : ""}</TableCell>
                    <TableCell sx={{ maxWidth: 360 }}><Typography variant="caption">{j.error_message || j.progress_message}</Typography></TableCell>
                    <TableCell align="right">{j.attempts}</TableCell>
                    <TableCell sx={{ whiteSpace: "nowrap" }}>
                      {["queued", "running"].includes(j.job_status) && <Button size="small" onClick={() => act(j, "cancel")}>Cancel</Button>}
                      {["failed", "cancelled"].includes(j.job_status) && <Button size="small" onClick={() => act(j, "retry")}>Retry</Button>}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Box>
          <TablePagination component="div" count={data?.total || 0} page={page} rowsPerPage={50} rowsPerPageOptions={[50]} onPageChange={(_e, p) => setPage(p)} />
        </>
      )}
    </Paper>
  );
}

export default function Users() {
  const [tab, setTab] = useState(0);
  return (
    <>
      <PageHeader icon={<PageIcon />} title="Users & audit" subtitle="Role-based access within this workspace; every sensitive action is logged" />
      <Tabs value={tab} onChange={(_e, v) => setTab(v)} sx={{ mb: 2 }}>
        <Tab label="Members" /><Tab label="Audit log" /><Tab label="Processing jobs" />
      </Tabs>
      {tab === 0 && <Members />}
      {tab === 1 && <Audit />}
      {tab === 2 && <Jobs />}
    </>
  );
}
