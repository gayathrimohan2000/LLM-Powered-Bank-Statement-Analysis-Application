import { useState } from "react";
import { useSelector } from "react-redux";
import { alpha } from "@mui/material/styles";
import { tintFor } from "../components/bits";
import PageIcon from "@mui/icons-material/TuneRounded";
import {
  Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, IconButton, MenuItem,
  Paper, Stack, Switch, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography,
} from "@mui/material";
import ExpandMoreIcon from "@mui/icons-material/ExpandMore";
import CloseIcon from "@mui/icons-material/Close";
import api, { errorText } from "../api/client";
import { EmptyState, ErrorAlert, Loading, PageHeader, useApi } from "../components/common";
import { datetime } from "../utils/format";

const TYPES = ["income", "expense", "liability", "business", "investment", "transfer", "cash", "refund", "neutral"];
const DIRS = ["debit", "credit", "both"];

function CategoryForm({ initial, onClose, onSaved }) {
  const [form, setForm] = useState(initial || { category_name: "", description: "", category_type: "expense", allowed_direction: "debit" });
  const [err, setErr] = useState(null);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const save = async () => {
    try {
      const body = { category_name: form.category_name, description: form.description || null, category_type: form.category_type,
        allowed_direction: form.allowed_direction };
      if (initial?.category_id) await api.patch(`/categories/${initial.category_id}`, body);
      else await api.post("/categories", body);
      onSaved();
    } catch (e) {
      setErr(errorText(e));
    }
  };
  return (
    <Dialog open onClose={onClose} maxWidth="sm" fullWidth>
      <DialogTitle>{initial?.category_id ? "Edit category" : "New category"}</DialogTitle>
      <DialogContent>
        <ErrorAlert error={err} />
        <Stack spacing={2} sx={{ mt: 1 }}>
          <TextField label="Name" value={form.category_name} onChange={set("category_name")} />
          <TextField label="Description (shown to the AI)" multiline minRows={2} value={form.description || ""} onChange={set("description")} />
          <Stack direction="row" spacing={1}>
            <TextField select label="Type" value={form.category_type} onChange={set("category_type")} sx={{ flex: 1 }}
              helperText="Income/expense totals follow the type">
              {TYPES.map((t) => <MenuItem key={t} value={t}>{t}</MenuItem>)}
            </TextField>
            <TextField select label="Allowed direction" value={form.allowed_direction} onChange={set("allowed_direction")} sx={{ flex: 1 }}>
              {DIRS.map((t) => <MenuItem key={t} value={t}>{t}</MenuItem>)}
            </TextField>
          </Stack>
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose}>Cancel</Button>
        <Button variant="contained" disabled={!form.category_name.trim()} onClick={save}>Save</Button>
      </DialogActions>
    </Dialog>
  );
}

function Suggestions({ categories, onChanged }) {
  // suggestions come from one case's transactions: shown for the open case only (categories themselves are workspace-wide)
  const { caseId, info } = useSelector((st) => st.case);
  const { data, reload } = useApi(caseId ? "/categories/suggestions" : null, null, { enabled: !!caseId });
  const [err, setErr] = useState(null);
  const [choice, setChoice] = useState({});
  const decide = async (s, action) => {
    const c = choice[s.suggestion_id] || {};
    try {
      await api.post(`/categories/suggestions/${s.suggestion_id}`, { action, name: c.name || null, parent_category_id: c.parent || null,
        category_type: c.type || null, allowed_direction: c.direction || null });
      reload(true);
      onChanged();
    } catch (e) {
      setErr(errorText(e));
    }
  };
  if (!data?.length) return null;
  const set = (id, k, v) => setChoice({ ...choice, [id]: { ...(choice[id] || {}), [k]: v } });
  return (
    <Paper sx={{ p: 2, mb: 2 }}>
      <Typography variant="subtitle1" fontWeight={600} gutterBottom>AI category suggestions · {info?.case_number} {info?.name}</Typography>
      <ErrorAlert error={err} />
      <Table size="small">
        <TableHead><TableRow><TableCell>Suggestion</TableCell><TableCell>Reason</TableCell><TableCell align="right">Seen</TableCell>
          <TableCell>Add as</TableCell><TableCell /></TableRow></TableHead>
        <TableBody>
          {data.map((s) => {
            const c = choice[s.suggestion_id] || {};
            return (
              <TableRow key={s.suggestion_id}>
                <TableCell>{s.suggested_category}{s.suggested_subcategory ? ` › ${s.suggested_subcategory}` : ""}<br />
                  <Typography variant="caption" color="text.secondary">{datetime(s.created_at)}</Typography></TableCell>
                <TableCell sx={{ maxWidth: 300 }}><Typography variant="caption">{s.reason}</Typography></TableCell>
                <TableCell align="right">{s.occurrences}</TableCell>
                <TableCell>
                  <Stack direction="row" spacing={1}>
                    <TextField size="small" label="Name" value={c.name ?? s.suggested_subcategory ?? s.suggested_category}
                      onChange={(e) => set(s.suggestion_id, "name", e.target.value)} />
                    <TextField select size="small" label="Under" value={c.parent || ""} sx={{ minWidth: 170 }}
                      onChange={(e) => set(s.suggestion_id, "parent", e.target.value)}>
                      <MenuItem value="">New top-level category</MenuItem>
                      {categories.map((x) => <MenuItem key={x.category_id} value={x.category_id}>{x.category_name}</MenuItem>)}
                    </TextField>
                    {!c.parent && (
                      <TextField select size="small" label="Type" value={c.type || "expense"} onChange={(e) => set(s.suggestion_id, "type", e.target.value)}>
                        {TYPES.map((t) => <MenuItem key={t} value={t}>{t}</MenuItem>)}
                      </TextField>
                    )}
                  </Stack>
                </TableCell>
                <TableCell sx={{ whiteSpace: "nowrap" }}>
                  <Button size="small" variant="contained" onClick={() => decide(s, "approve")}>Approve</Button>
                  <Button size="small" color="error" onClick={() => decide(s, "reject")}>Reject</Button>
                </TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </Paper>
  );
}

export default function CategoryManagement() {
  const { data, error, loading, reload } = useApi("/categories", { include_inactive: true });
  const [editing, setEditing] = useState(null);
  const [newSub, setNewSub] = useState({});
  const [err, setErr] = useState(null);
  const call = async (fn) => {
    try {
      await fn();
      setErr(null);
      reload(true);
    } catch (e) {
      setErr(errorText(e));
    }
  };
  return (
    <>
      <PageHeader icon={<PageIcon />} title="Category management" subtitle="The AI classifies only into active categories listed here"
        actions={<Button variant="contained" onClick={() => setEditing({})}>New category</Button>} />
      <ErrorAlert error={error || err} />
      {data && <Suggestions categories={data.filter((c) => c.is_active)} onChanged={() => reload(true)} />}
      {loading && !data ? <Loading /> : !data?.length ? <EmptyState title="No categories" /> : (
        <Paper sx={{ overflow: "hidden" }}>
          <Stack direction="row" alignItems="baseline" spacing={1} sx={{ px: 2, py: 1.75, borderBottom: 1, borderColor: "divider" }}>
            <Typography fontWeight={700}>Taxonomy</Typography>
            <Typography variant="body2" color="text.secondary">{data.filter((c) => c.is_active).length} active · {data.length} total</Typography>
          </Stack>
          {data.map((c) => (
            <Accordion key={c.category_id} disableGutters elevation={0} square
              sx={{ "&:before": { display: "none" }, borderBottom: 1, borderColor: "divider", "&:last-of-type": { borderBottom: 0 } }}>
              <AccordionSummary expandIcon={<ExpandMoreIcon />} sx={{ px: 2 }}>
                <Stack direction="row" spacing={1.5} alignItems="center" sx={{ width: "100%", pr: 1, opacity: c.is_active ? 1 : 0.5, minWidth: 0 }}>
                  <Box sx={{ width: 32, height: 32, borderRadius: 2, display: "grid", placeItems: "center", flexShrink: 0, fontWeight: 800,
                    color: tintFor(c.category_name), bgcolor: alpha(tintFor(c.category_name), 0.12) }}>{c.category_name.slice(0, 1)}</Box>
                  <Box sx={{ flex: 1, minWidth: 0 }}>
                    <Typography fontWeight={700} noWrap>{c.category_name}</Typography>
                    <Typography variant="caption" color="text.secondary">{c.subcategories.length} subcategories{c.is_active ? "" : " · inactive"}</Typography>
                  </Box>
                  <Chip size="small" label={c.category_type} sx={{ textTransform: "capitalize", display: { xs: "none", sm: "flex" } }} />
                  <Chip size="small" variant="outlined" label={c.allowed_direction === "both" ? "In & out" : c.allowed_direction === "credit" ? "Money in" : "Money out"}
                    color={c.allowed_direction === "credit" ? "success" : c.allowed_direction === "debit" ? "warning" : "default"} />
                  {c.is_system && <Chip size="small" variant="outlined" label="System" sx={{ display: { xs: "none", md: "flex" } }} />}
                </Stack>
              </AccordionSummary>
              <AccordionDetails sx={{ px: 2, pt: 0, pb: 2, pl: { md: 8.5 } }}>
                {c.description && <Typography variant="body2" color="text.secondary" gutterBottom>{c.description}</Typography>}
                <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap sx={{ mb: 2 }}>
                  {c.subcategories.map((s) => (
                    <Chip key={s.subcategory_id} label={s.subcategory_name}
                      onDelete={() => window.confirm(`Delete subcategory ${s.subcategory_name}?`) && call(() => api.delete(`/categories/${c.category_id}/subcategories/${s.subcategory_id}`))}
                      deleteIcon={<CloseIcon />} />
                  ))}
                </Stack>
                <Stack direction={{ xs: "column", md: "row" }} spacing={1} alignItems={{ md: "center" }}>
                  <TextField size="small" label="New subcategory" value={newSub[c.category_id] || ""}
                    onChange={(e) => setNewSub({ ...newSub, [c.category_id]: e.target.value })} />
                  <Button size="small" disabled={!newSub[c.category_id]?.trim()} onClick={() => call(async () => {
                    await api.post(`/categories/${c.category_id}/subcategories`, { subcategory_name: newSub[c.category_id].trim() });
                    setNewSub({ ...newSub, [c.category_id]: "" });
                  })}>Add</Button>
                  <Box sx={{ flex: 1 }} />
                  <Stack direction="row" alignItems="center">
                    <Typography variant="body2">Active</Typography>
                    <Switch checked={c.is_active} onChange={(e) => call(() => api.patch(`/categories/${c.category_id}`, { is_active: e.target.checked }))} />
                  </Stack>
                  <Button size="small" onClick={() => setEditing(c)}>Edit</Button>
                  {!c.is_system && (
                    <Button size="small" color="error" onClick={() => window.confirm(`Delete ${c.category_name}? Only unused categories can be deleted.`)
                      && call(() => api.delete(`/categories/${c.category_id}`))}>Delete</Button>
                  )}
                </Stack>
              </AccordionDetails>
            </Accordion>
          ))}
        </Paper>
      )}
      {editing && <CategoryForm initial={editing.category_id ? editing : null} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); reload(true); }} />}
      <Alert severity="info" sx={{ mt: 2 }}>After changing categories, re-run AI categorisation from the Transactions page. Manually verified transactions are never changed.</Alert>
    </>
  );
}
