import { useEffect, useRef, useState } from "react";
import {
  Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, Divider, IconButton, InputAdornment, LinearProgress, Paper, Stack, Table, TableBody, TableCell, TableHead, TablePagination, TableRow,
  TextField, Tooltip, Typography,
} from "@mui/material";
import CloudUploadOutlinedIcon from "@mui/icons-material/CloudUploadOutlined";
import ReplayIcon from "@mui/icons-material/Replay";
import StopCircleOutlinedIcon from "@mui/icons-material/StopCircleOutlined";
import DeleteOutlineIcon from "@mui/icons-material/DeleteOutline";
import FolderIcon from "@mui/icons-material/FolderOpenRounded";
import LockIcon from "@mui/icons-material/LockOutlined";
import CloseIcon from "@mui/icons-material/Close";
import KeyIcon from "@mui/icons-material/KeyRounded";
import VisibilityIcon from "@mui/icons-material/VisibilityOutlined";
import VisibilityOffIcon from "@mui/icons-material/VisibilityOffOutlined";
import CheckIcon from "@mui/icons-material/CheckCircleRounded";
import FileIcon from "@mui/icons-material/InsertDriveFileOutlined";
import CasesIcon from "@mui/icons-material/WorkRounded";
import { useNavigate } from "react-router-dom";
import { alpha } from "@mui/material/styles";
import { useDispatch, useSelector } from "react-redux";
import { BRAND } from "../theme";
import api, { errorText } from "../api/client";
import { SearchField, TableCard } from "../components/bits";
import { EmptyState, ErrorAlert, PageHeader, StatusChip, useApi } from "../components/common";
import { addUploads, clearUploads, removeUpload } from "../store";
import { bytes, datetime } from "../utils/format";
import { useCan } from "../utils/permissions";

const ACCEPT = ".csv,.xls,.xlsx,.json,.xml,.pdf,.txt";
const PER_REQUEST = 20; // server limit per request; a folder is sent in parts that share one batch
const BYTES_PER_REQUEST = 60 * 1024 * 1024;

/** Every file under a dropped folder, with its path inside the folder (subfolders included). */
async function filesFromEntry(entry, prefix = "") {
  if (entry.isFile) {
    const file = await new Promise((res, rej) => entry.file(res, rej));
    return [{ file, path: prefix + file.name }];
  }
  if (!entry.isDirectory) return [];
  const reader = entry.createReader();
  const out = [];
  for (;;) { // readEntries returns at most ~100 entries per call
    const batch = await new Promise((res, rej) => reader.readEntries(res, rej));
    if (!batch.length) break;
    for (const child of batch) out.push(...(await filesFromEntry(child, `${prefix}${entry.name}/`)));
  }
  return out;
}

function chunks(items) {
  const out = [];
  let cur = [];
  let size = 0;
  for (const it of items) {
    if (cur.length && (cur.length >= PER_REQUEST || size + it.file.size > BYTES_PER_REQUEST)) {
      out.push(cur);
      cur = [];
      size = 0;
    }
    cur.push(it);
    size += it.file.size;
  }
  if (cur.length) out.push(cur);
  return out;
}

const OUTCOME = { new: ["New", "success"], modified: ["Modified", "info"], skipped: ["Unchanged · skipped", "default"],
  duplicate: ["Duplicate", "default"], rejected: ["Rejected", "error"], needs_password: ["Needs password", "warning"] };

/** True when the PDF has an /Encrypt entry, i.e. it may need an open password. The server makes the final check. */
async function looksEncrypted(file) {
  if (!/\.pdf$/i.test(file.name)) return false;
  try {
    return new TextDecoder("latin1").decode(await file.arrayBuffer()).includes("/Encrypt");
  } catch {
    return false;
  }
}

let itemKey = 0;
async function toItems(list) {
  return Promise.all(list.map(async ({ file, path }) => ({ key: ++itemKey, file, path, locked: await looksEncrypted(file), password: "", error: null })));
}

const TYPE_COLOR = { pdf: "#ef4444", csv: "#10b981", xls: "#16a34a", xlsx: "#16a34a", json: "#f59e0b", xml: "#0ea5e9", txt: "#64748b" };
const extOf = (name) => (name.includes(".") ? name.split(".").pop().toLowerCase() : "?");

function TypeBadge({ name }) {
  const ext = extOf(name);
  const c = TYPE_COLOR[ext] || "#6366f1";
  return (
    <Box sx={{ width: 38, height: 38, borderRadius: 2, flexShrink: 0, display: "grid", placeItems: "center", fontSize: 10, fontWeight: 800,
      letterSpacing: 0.3, textTransform: "uppercase", color: c, bgcolor: alpha(c, 0.12) }}>{ext.slice(0, 4)}</Box>
  );
}

function PasswordInput({ value, onChange, error, label = "PDF password", autoFocus }) {
  const [show, setShow] = useState(false);
  return (
    <TextField size="small" type={show ? "text" : "password"} placeholder={label} value={value} onChange={onChange} error={error}
      autoComplete="off" autoFocus={autoFocus} sx={{ width: { xs: "100%", sm: 230 } }}
      InputProps={{
        startAdornment: <InputAdornment position="start"><KeyIcon fontSize="small" sx={{ color: "text.disabled" }} /></InputAdornment>,
        endAdornment: (
          <InputAdornment position="end">
            <IconButton size="small" edge="end" tabIndex={-1} onClick={() => setShow((v) => !v)} aria-label={show ? "Hide password" : "Show password"}>
              {show ? <VisibilityOffIcon fontSize="small" /> : <VisibilityIcon fontSize="small" />}
            </IconButton>
          </InputAdornment>
        ),
      }} />
  );
}

function FileRow({ it, onRemove, children }) {
  return (
    <Stack direction={{ xs: "column", sm: "row" }} spacing={1.5} alignItems={{ sm: "center" }}
      sx={{ px: 1.5, py: 1, borderRadius: 2.5, transition: "background .15s", "&:hover": { bgcolor: "action.hover" },
        "&:hover .remove": { opacity: 1 } }}>
      <Stack direction="row" spacing={1.5} alignItems="center" sx={{ flex: 1, minWidth: 0 }}>
        <TypeBadge name={it.file.name} />
        <Box sx={{ minWidth: 0, flex: 1 }}>
          <Typography variant="body2" fontWeight={600} noWrap title={it.file.name}>{it.file.name}</Typography>
          <Typography variant="caption" color="text.secondary" noWrap component="div" title={it.path || ""}>
            {bytes(it.file.size)}{it.path && it.path !== it.file.name ? ` · ${it.path.split("/").slice(0, -1).join(" / ")}` : ""}
          </Typography>
          {it.error && <Typography variant="caption" color="error.main" component="div">{it.error}</Typography>}
        </Box>
      </Stack>
      <Stack direction="row" spacing={0.5} alignItems="center">
        {children}
        <Tooltip title="Don't upload this file">
          <IconButton className="remove" size="small" onClick={onRemove} sx={{ opacity: { xs: 1, sm: 0.35 }, transition: "opacity .15s" }}>
            <CloseIcon fontSize="small" />
          </IconButton>
        </Tooltip>
      </Stack>
    </Stack>
  );
}

/**
 * Confirmation before anything is sent: the files to upload, and a password for each protected PDF.
 * Passwords are used once by the server to unlock the file and are never stored.
 */
function ConfirmUpload({ pending, caseLabel, onChange, onCancel, onConfirm }) {
  const [all, setAll] = useState("");
  if (!pending) return null;
  const { items, folderName } = pending;
  const locked = items.filter((it) => it.locked);
  const plain = items.filter((it) => !it.locked);
  const missing = locked.filter((it) => !it.password).length;
  const set = (key, patch) => onChange({ ...pending, items: items.map((x) => (x.key === key ? { ...x, ...patch } : x)) });
  const remove = (key) => {
    const rest = items.filter((x) => x.key !== key);
    if (rest.length) onChange({ ...pending, items: rest });
    else onCancel(); // nothing left to upload: close instead of showing an empty dialog
  };
  const size = items.reduce((a, it) => a + it.file.size, 0);
  const types = Object.entries(items.reduce((a, it) => ({ ...a, [extOf(it.file.name)]: (a[extOf(it.file.name)] || 0) + 1 }), {}));
  const n = items.length;
  const title = pending.retry ? "Password needed" : folderName ? `Upload folder “${folderName}”` : `Upload ${n} statement${n === 1 ? "" : "s"}`;

  return (
    <Dialog open fullWidth maxWidth="sm" onClose={onCancel} PaperProps={{ sx: { borderRadius: 4, overflow: "hidden" } }}>
      <Box sx={{ px: 3, pt: 3, pb: 2, position: "relative",
        background: (t) => `radial-gradient(circle at 0% 0%, ${alpha(t.palette.primary.main, 0.12)}, transparent 55%)` }}>
        <IconButton onClick={onCancel} size="small" sx={{ position: "absolute", top: 12, right: 12 }} aria-label="Close"><CloseIcon /></IconButton>
        <Stack direction="row" spacing={2} alignItems="center">
          <Box sx={{ width: 48, height: 48, borderRadius: 3, flexShrink: 0, display: "grid", placeItems: "center", background: BRAND.gradient,
            boxShadow: "0 10px 24px rgba(99,102,241,.35)" }}>
            {pending.retry ? <LockIcon sx={{ color: "#fff" }} /> : <CloudUploadOutlinedIcon sx={{ color: "#fff" }} />}
          </Box>
          <Box sx={{ minWidth: 0, pr: 4 }}>
            <Typography variant="h6" fontWeight={700} noWrap>{title}</Typography>
            <Typography variant="body2" color="text.secondary">
              Into case <Box component="span" sx={{ fontFamily: "monospace", fontWeight: 700, color: "primary.main" }}>{caseLabel}</Box>
              {" "}· {n} file{n === 1 ? "" : "s"} · {bytes(size)}
            </Typography>
          </Box>
        </Stack>
        <Stack direction="row" spacing={0.75} sx={{ mt: 2 }} flexWrap="wrap" useFlexGap>
          {types.map(([ext, count]) => (
            <Chip key={ext} size="small" label={`${count} ${ext.toUpperCase()}`}
              sx={{ fontWeight: 600, color: TYPE_COLOR[ext] || "primary.main", bgcolor: alpha(TYPE_COLOR[ext] || "#6366f1", 0.1) }} />
          ))}
          {locked.length > 0 && <Chip size="small" color="warning" variant="outlined" icon={<LockIcon />} label={`${locked.length} protected`} />}
        </Stack>
      </Box>

      <DialogContent sx={{ pt: 1, maxHeight: "55vh" }}>
        {locked.length > 0 && (
          <Box sx={{ mb: 2, borderRadius: 3, border: 1, borderColor: (t) => alpha(t.palette.warning.main, 0.4),
            bgcolor: (t) => alpha(t.palette.warning.main, 0.06), p: 1.5 }}>
            <Stack direction="row" spacing={1} alignItems="flex-start" sx={{ px: 0.5, mb: 1 }}>
              <LockIcon fontSize="small" color="warning" sx={{ mt: 0.25 }} />
              <Box>
                <Typography variant="subtitle2" fontWeight={700}>
                  {locked.length === 1 ? "This PDF is" : `${locked.length} PDFs are`} password protected
                </Typography>
                <Typography variant="caption" color="text.secondary" component="div">
                  The password is usually in the bank&apos;s email (often part of the name and date of birth). It is used once to unlock
                  the file and is never stored.
                </Typography>
              </Box>
            </Stack>
            {locked.length > 1 && (
              <Stack direction={{ xs: "column", sm: "row" }} spacing={1} alignItems={{ sm: "center" }} sx={{ px: 1.5, py: 1 }}>
                <Typography variant="body2" sx={{ flex: 1 }} color="text.secondary">Same password for all?</Typography>
                <PasswordInput value={all} label="Password for all" onChange={(e) => {
                  setAll(e.target.value);
                  onChange({ ...pending, items: items.map((x) => (x.locked ? { ...x, password: e.target.value } : x)) });
                }} />
                <Box sx={{ width: 34 }} />
              </Stack>
            )}
            {locked.map((it, idx) => (
              <FileRow key={it.key} it={it} onRemove={() => remove(it.key)}>
                <PasswordInput value={it.password} error={!!it.error} autoFocus={idx === 0}
                  onChange={(e) => set(it.key, { password: e.target.value })} />
              </FileRow>
            ))}
          </Box>
        )}

        {plain.length > 0 && (
          <>
            {locked.length > 0 && (
              <Typography variant="overline" color="text.secondary" sx={{ px: 1.5 }}>Other files</Typography>
            )}
            {plain.map((it) => (
              <FileRow key={it.key} it={it} onRemove={() => remove(it.key)}>
                {extOf(it.file.name) === "pdf" && (
                  <Button size="small" color="inherit" startIcon={<KeyIcon fontSize="small" />} sx={{ color: "text.secondary" }}
                    onClick={() => set(it.key, { locked: true })}>Add password</Button>
                )}
              </FileRow>
            ))}
          </>
        )}

      </DialogContent>

      <Divider />
      <DialogActions sx={{ px: 3, py: 2, gap: 1 }}>
        <Stack direction="row" spacing={0.75} alignItems="center" sx={{ mr: "auto" }}>
          {missing > 0 ? (
            <>
              <LockIcon fontSize="small" color="warning" />
              <Typography variant="body2" color="warning.main">{missing} password{missing === 1 ? "" : "s"} needed</Typography>
            </>
          ) : n > 0 && (
            <>
              <CheckIcon fontSize="small" color="success" />
              <Typography variant="body2" color="text.secondary">Ready to upload</Typography>
            </>
          )}
        </Stack>
        <Button onClick={onCancel} color="inherit">Cancel</Button>
        <Tooltip title={missing > 0 ? `Enter the password for ${missing === 1 ? "the protected PDF" : `all ${missing} protected PDFs`} first` : ""}>
          <span>
            <Button variant="contained" disableElevation startIcon={<CloudUploadOutlinedIcon />} disabled={missing > 0} onClick={onConfirm}
              sx={{ px: 2.5, color: "#fff", background: BRAND.gradient,
                "&.Mui-disabled": { color: "rgba(255,255,255,.8)", background: BRAND.gradient, opacity: 0.45 } }}>
              Upload {n} file{n === 1 ? "" : "s"}
            </Button>
          </span>
        </Tooltip>
      </DialogActions>
    </Dialog>
  );
}

function FolderSummary({ summary, onClose }) {
  const { batch, results } = summary;
  const notable = results.filter((r) => r.outcome !== "new" && r.outcome !== "skipped");
  return (
    <Paper variant="outlined" sx={{ p: 2, mb: 3 }}>
      <Stack direction="row" spacing={1} alignItems="center" flexWrap="wrap" useFlexGap>
        <FolderIcon color="primary" />
        <Typography fontWeight={700}>{batch.folder_name || "Folder"}</Typography>
        <Typography variant="body2" color="text.secondary">{batch.total_files} files</Typography>
        <Box sx={{ flex: 1 }} />
        <Button size="small" onClick={onClose}>Dismiss</Button>
      </Stack>
      <Stack direction="row" spacing={1} sx={{ mt: 1 }} flexWrap="wrap" useFlexGap>
        <Chip size="small" color="success" label={`${batch.new_files} new`} />
        <Chip size="small" color="info" label={`${batch.modified_files} modified`} />
        <Chip size="small" label={`${batch.skipped_files} unchanged, skipped`} />
        {batch.rejected_files > 0 && <Chip size="small" color="error" variant="outlined" label={`${batch.rejected_files} rejected`} />}
      </Stack>
      <Typography variant="caption" color="text.secondary" component="div" sx={{ mt: 1 }}>
        Every file in the folder and its subfolders belongs to this case. Files already in the case with identical content were skipped;
        new and changed files are being processed. Transactions already in the case are never imported twice.
      </Typography>
      {notable.length > 0 && (
        <Table size="small" sx={{ mt: 1 }}>
          <TableBody>
            {notable.slice(0, 50).map((r, i) => (
              <TableRow key={i}>
                <TableCell sx={{ maxWidth: 420 }}><Typography variant="body2" noWrap title={r.relative_path}>{r.relative_path || r.file_name}</Typography></TableCell>
                <TableCell sx={{ width: 170 }}><Chip size="small" variant="outlined" color={OUTCOME[r.outcome]?.[1] || "default"} label={OUTCOME[r.outcome]?.[0] || r.outcome} /></TableCell>
                <TableCell><Typography variant="caption" color="text.secondary">{r.error}</Typography></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </Paper>
  );
}
const ACTIVE = new Set(["uploaded", "queued", "extracting", "understanding", "validating", "finalizing", "classifying"]);

function FileProgress({ st, onStop, onDelete }) {
  const f = st.file;
  const job = st.jobs?.[st.jobs.length - 1]; // the latest job (extraction, then categorisation)
  const active = ACTIVE.has(f.processing_status);
  const pct = job?.total_records ? Math.round((job.processed_records / job.total_records) * 100) : null;
  return (
    <Paper variant="outlined" sx={{ p: 1.5 }}>
      <Stack direction="row" justifyContent="space-between" alignItems="center" spacing={1}>
        <Typography variant="body2" fontWeight={600} noWrap title={f.file_name} sx={{ flex: 1, minWidth: 0 }}>{f.file_name}</Typography>
        <StatusChip value={f.processing_status} />
        {active && (
          <Tooltip title="Stop processing"><IconButton size="small" color="warning" onClick={() => onStop(f)}>
            <StopCircleOutlinedIcon fontSize="small" /></IconButton></Tooltip>
        )}
        {onDelete && (
          <Tooltip title={active ? "Stop and delete this file" : "Delete this file"}><IconButton size="small" onClick={() => onDelete(f)}>
            <DeleteOutlineIcon fontSize="small" /></IconButton></Tooltip>
        )}
      </Stack>
      {ACTIVE.has(f.processing_status) && <LinearProgress sx={{ my: 1 }} variant={pct === null ? "indeterminate" : "determinate"} value={pct || 0} />}
      <Typography variant="caption" color="text.secondary" component="div">
        {job?.progress_message || f.status_message || ""}
      </Typography>
      <Stack direction="row" spacing={1} sx={{ mt: 0.5 }} flexWrap="wrap" useFlexGap>
        <Chip size="small" label={`${st.transactions_extracted} extracted`} />
        <Chip size="small" label={`${st.transactions_new} new`} />
        <Chip size="small" label={`${st.transactions_classified} categorised`} />
        {st.open_reviews > 0 && <Chip size="small" color="warning" variant="outlined" label={`${st.open_reviews} to review`} />}
        {f.ocr_used && <Chip size="small" variant="outlined" label="OCR" />}
      </Stack>
      {st.segments?.map((s) => (
        <Box key={s.segment_index} sx={{ mt: 1, pl: 1, borderLeft: 2, borderColor: "divider" }}>
          <Typography variant="caption" component="div">
            {s.label || `Segment ${s.segment_index + 1}`} · {s.bank_name || "bank unknown"} {s.account_number_masked || ""} ·{" "}
            {s.holders.filter(Boolean).join(", ") || "holder unknown"} · {s.transaction_count} txns · {s.status.replace(/_/g, " ")}
          </Typography>
          {s.warnings.map((w, i) => <Typography key={i} variant="caption" color="warning.main" component="div">⚠ {w}</Typography>)}
        </Box>
      ))}
    </Paper>
  );
}

export default function Upload() {
  const dispatch = useDispatch();
  const canDelete = useCan()("delete_data");
  const navigate = useNavigate();
  const { info } = useSelector((st) => st.case);
  const closed = info?.status === "closed";
  const [summary, setSummary] = useState(null);
  const [pending, setPending] = useState(null); // files chosen, waiting for confirmation (and passwords) in the modal
  const folderInput = useRef();
  const recent = useSelector((s) => s.ui.uploads);
  const [drag, setDrag] = useState(false);
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState(0);
  const [results, setResults] = useState([]);
  const [error, setError] = useState(null);
  const [live, setLive] = useState({});
  const [page, setPage] = useState(0);
  const [pageSize, setPageSize] = useState(10);
  const [search, setSearch] = useState("");
  const input = useRef();
  const history = useApi("/files", { page: page + 1, page_size: pageSize, search: search || undefined });

  const ids = recent.join(",");
  useEffect(() => {
    if (!ids) return undefined;
    let stop = false;
    const poll = async () => {
      try {
        const r = await api.get("/files/status", { params: { ids } });
        if (stop) return;
        setLive(Object.fromEntries(r.data.map((s) => [s.file.file_id, s])));
        if (r.data.some((s) => ACTIVE.has(s.file.processing_status))) setTimeout(poll, 2500);
        else history.reload(true);
      } catch {
        if (!stop) setTimeout(poll, 5000);
      }
    };
    poll();
    return () => { stop = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [ids]);

  /** Show the chosen files in the confirmation modal; nothing is sent yet. */
  const choose = async (list, folderName = null) => {
    if (!list.length) return;
    setError(null);
    setPending({ id: ++itemKey, mode: folderName ? "folder" : "files", folderName, batchId: null, items: await toItems(list) });
  };

  /**
   * Send the confirmed files. Files sharing a password go together (a request carries one password); a folder keeps
   * one batch across requests. Protected PDFs the server could not open come back to the modal with the reason.
   */
  const upload = async ({ mode, folderName, batchId: startBatch, items }) => {
    setPending(null);
    if (!items.length) return;
    const groups = new Map();
    items.forEach((it) => groups.set(it.locked ? it.password : "", [...(groups.get(it.locked ? it.password : "") || []), it]));
    const total = items.reduce((a, it) => a + it.file.size, 0) || 1;
    let sent = 0;
    let batchId = startBatch;
    let batch = null;
    const all = [];
    const retry = [];
    setBusy(true);
    setError(null);
    setProgress(0);
    setResults([]);
    setSummary(null);
    try {
      for (const [password, group] of groups) {
        for (const part of chunks(group)) {
          const form = new FormData();
          part.forEach((it) => form.append("files", it.file, mode === "folder" ? it.path : it.file.name));
          if (password) form.append("password", password);
          if (mode === "folder") {
            if (folderName) form.append("folder_name", folderName);
            if (batchId) form.append("batch_id", batchId);
          }
          const partSize = part.reduce((a, it) => a + it.file.size, 0);
          const r = await api.post(mode === "folder" ? "/files/upload-folder" : "/files/upload", form, {
            onUploadProgress: (e) => setProgress(Math.round(((sent + (e.total ? (e.loaded / e.total) * partSize : 0)) / total) * 100)),
          });
          sent += partSize;
          const res = mode === "folder" ? r.data.results : r.data;
          if (mode === "folder") { batch = r.data.batch; batchId = batch.batch_id; }
          res.forEach((x, i) => {
            if (x.outcome === "needs_password") retry.push({ ...part[i], locked: true, password: "", error: x.error });
            else all.push(x);
          });
          const accepted = res.filter((x) => x.accepted && x.file).map((x) => x.file.file_id);
          if (accepted.length) dispatch(addUploads(accepted));
        }
      }
    } catch (e) {
      setError(`${errorText(e)}${all.length ? ` (${all.length} of ${items.length} files were sent before this error; upload again to send the rest — files already sent are skipped)` : ""}`);
    } finally {
      setResults(all);
      if (batch) setSummary({ batch, results: all });
      if (retry.length) setPending({ id: ++itemKey, mode, folderName, batchId, items: retry, retry: true });
      setBusy(false);
      history.reload(true);
    }
  };

  const onDrop = async (e) => {
    e.preventDefault();
    setDrag(false);
    if (busy || closed) return;
    const entries = Array.from(e.dataTransfer.items || []).map((i) => i.webkitGetAsEntry?.()).filter(Boolean);
    if (entries.some((en) => en.isDirectory)) {
      try {
        const items = (await Promise.all(entries.map((en) => filesFromEntry(en)))).flat();
        choose(items, items[0]?.path.split("/")[0] || "folder");
      } catch (err) {
        setError(`Could not read the dropped folder: ${err?.message || err}`);
      }
    } else {
      choose(Array.from(e.dataTransfer.files || []).map((file) => ({ file, path: null })));
    }
  };

  const stop = (f) => act(async () => {
    await api.post(`/files/${f.file_id}/cancel`);
    const r = await api.get(`/files/${f.file_id}/status`);
    setLive((prev) => ({ ...prev, [f.file_id]: r.data }));
  });

  const remove = (f) => {
    const running = ACTIVE.has(f.processing_status);
    const msg = `Delete ${f.file_name}?${running ? " Processing will be stopped first." : ""} Transactions also proven by other statements are kept.`;
    if (!window.confirm(msg)) return;
    act(async () => {
      await api.delete(`/files/${f.file_id}`);
      dispatch(removeUpload(f.file_id));
      setLive((prev) => { const next = { ...prev }; delete next[f.file_id]; return next; });
    });
  };

  const act = async (fn) => {
    try {
      await fn();
      history.reload(true);
    } catch (e) {
      setError(errorText(e));
    }
  };

  return (
    <>
      <PageHeader icon={<CloudUploadOutlinedIcon />} title="Upload statements"
        subtitle={<>Into case <Box component="span" sx={{ fontFamily: "monospace", fontWeight: 700, color: "primary.main" }}>{info?.case_number}</Box>{" "}
          · {info?.name}. Files are encrypted at rest and read by the AI model on this machine.</>}
        actions={<Button startIcon={<CasesIcon />} onClick={() => navigate("/")}>Change case</Button>} />
      {closed && <Alert severity="warning" sx={{ mb: 2 }}>This case is closed. Reopen it on the Cases page to upload statements.</Alert>}
      <ErrorAlert error={error} />
      <Paper
        variant="outlined"
        onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
        onDragLeave={() => setDrag(false)}
        onDrop={onDrop}
        sx={{ p: { xs: 4, md: 6 }, textAlign: "center", opacity: closed ? 0.5 : 1, pointerEvents: closed ? "none" : "auto", borderStyle: "dashed", borderWidth: 2, borderRadius: 5, mb: 3,
          borderColor: drag ? "primary.main" : "divider", transition: "all .15s",
          background: (t) => (drag ? alpha(t.palette.primary.main, 0.06)
            : `radial-gradient(circle at 50% 0%, ${alpha(t.palette.primary.main, 0.07)}, transparent 60%), ${t.palette.background.paper}`),
          "&:hover": { borderColor: "primary.main" } }}
      >
        <input ref={input} type="file" multiple accept={ACCEPT} hidden onChange={(e) => { choose(Array.from(e.target.files || []).map((file) => ({ file, path: null }))); e.target.value = ""; }} />
        <input ref={folderInput} type="file" multiple hidden webkitdirectory="" directory=""
          onChange={(e) => {
            const list = Array.from(e.target.files || []).map((f) => ({ file: f, path: f.webkitRelativePath || f.name }));
            choose(list, list[0]?.path.split("/")[0] || "folder");
            e.target.value = "";
          }} />
        <Box sx={{ width: 68, height: 68, mx: "auto", mb: 2, borderRadius: 4, display: "grid", placeItems: "center", background: BRAND.gradient,
          boxShadow: "0 12px 30px rgba(99,102,241,.35)" }}>
          <CloudUploadOutlinedIcon sx={{ fontSize: 34, color: "#fff" }} />
        </Box>
        <Typography variant="h6">Drop statements or a whole folder here</Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
          Every file — including those in subfolders — is added to this case. Uploading the same folder again only processes new or changed files.
        </Typography>
        <Stack direction="row" spacing={1.5} justifyContent="center" sx={{ mt: 2 }}>
          <Button variant="contained" startIcon={<FileIcon />} disabled={busy} onClick={() => input.current?.click()}>Choose files</Button>
          <Button variant="outlined" startIcon={<FolderIcon />} disabled={busy} onClick={() => folderInput.current?.click()}>Choose folder</Button>
        </Stack>
        <Stack direction="row" spacing={0.75} justifyContent="center" flexWrap="wrap" useFlexGap sx={{ mt: 2 }}>
          {["CSV", "XLS", "XLSX", "JSON", "XML", "PDF", "Scanned PDF", "TXT"].map((f) => <Chip key={f} size="small" label={f} variant="outlined" />)}
        </Stack>
        {busy && <LinearProgress variant="determinate" value={progress} sx={{ mt: 3, maxWidth: 420, mx: "auto" }} />}
      </Paper>

      {pending && <ConfirmUpload key={pending.id} pending={pending} caseLabel={info?.case_number} onChange={setPending} onCancel={() => setPending(null)}
        onConfirm={() => upload(pending)} />}

      {summary && <FolderSummary summary={summary} onClose={() => setSummary(null)} />}

      {results.length > 0 && (
        <Stack spacing={1} sx={{ mb: 2 }}>
          {results.filter((r) => !r.accepted || r.error).map((r, i) => (
            <Alert key={i} severity={r.accepted ? "info" : "error"}>{r.file_name}: {r.error}</Alert>
          ))}
        </Stack>
      )}

      {recent.length > 0 && (
        <Box sx={{ mb: 3 }}>
          <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 1 }}>
            <Typography variant="subtitle1" fontWeight={600}>Processing status</Typography>
            <Button size="small" onClick={() => { dispatch(clearUploads()); setLive({}); }}>Clear list</Button>
          </Stack>
          <Box sx={{ display: "grid", gap: 1.5, gridTemplateColumns: { xs: "1fr", md: "1fr 1fr", xl: "1fr 1fr 1fr" } }}>
            {recent.map((id) => (live[id] ? <FileProgress key={id} st={live[id]} onStop={stop} onDelete={canDelete ? remove : null} /> : null))}
          </Box>
        </Box>
      )}

      <ErrorAlert error={history.error} />
      <TableCard title="Files in this case" count={history.data ? `${history.data.total} files` : undefined}
        toolbar={<SearchField value={search} onChange={(e) => { setSearch(e.target.value); setPage(0); }} placeholder="Search file name or folder path" />}
        footer={history.data?.total > 0 && (
          <TablePagination component="div" count={history.data?.total || 0} page={page} rowsPerPage={pageSize}
            onPageChange={(_e, p) => setPage(p)} onRowsPerPageChange={(e) => { setPageSize(+e.target.value); setPage(0); }}
            rowsPerPageOptions={[10, 25, 50]} />
        )}>
        {history.data?.total === 0 ? <Box sx={{ p: 2 }}><EmptyState title="No files uploaded yet" /></Box> : (
              <Table size="small" sx={{ minWidth: 900 }}>
                <TableHead>
                  <TableRow>
                    <TableCell>File</TableCell><TableCell>Read as</TableCell><TableCell align="right">Size</TableCell><TableCell>Status</TableCell>
                    <TableCell>Message</TableCell><TableCell>Uploaded</TableCell><TableCell align="right">Actions</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {(history.data?.items || []).map((f) => (
                    <TableRow key={f.file_id} hover>
                      <TableCell sx={{ maxWidth: 320 }}>
                        <Stack direction="row" spacing={1.25} alignItems="center" sx={{ minWidth: 0 }}>
                          <Box sx={{ width: 34, height: 34, borderRadius: 2, display: "grid", placeItems: "center", flexShrink: 0, fontSize: 10, fontWeight: 800,
                            color: "primary.main", bgcolor: (t) => alpha(t.palette.primary.main, 0.1), textTransform: "uppercase" }}>{(f.file_type || "?").slice(0, 4)}</Box>
                          <Box sx={{ minWidth: 0 }}>
                            <Typography variant="body2" fontWeight={600} noWrap title={f.file_name}>{f.file_name}</Typography>
                            {f.relative_path && f.relative_path !== f.file_name && (
                              <Typography variant="caption" color="text.secondary" noWrap component="div" title={f.relative_path}>{f.relative_path}</Typography>
                            )}
                          </Box>
                        </Stack>
                      </TableCell>
                      <TableCell>{f.ocr_used ? <Chip size="small" label="OCR" variant="outlined" /> : <Typography variant="caption" color="text.secondary">Text</Typography>}</TableCell>
                      <TableCell align="right">{bytes(f.file_size)}</TableCell>
                      <TableCell><StatusChip value={f.processing_status} /></TableCell>
                      <TableCell sx={{ maxWidth: 320 }}><Typography variant="caption" color="text.secondary">{f.status_message}</Typography></TableCell>
                      <TableCell sx={{ whiteSpace: "nowrap", color: "text.secondary" }}>{datetime(f.uploaded_at)}</TableCell>
                      <TableCell align="right" sx={{ whiteSpace: "nowrap" }}>
                        {!ACTIVE.has(f.processing_status) && f.processing_status !== "duplicate" && (
                          <Tooltip title="Re-run extraction"><IconButton size="small" onClick={() => act(async () => {
                            await api.post(`/files/${f.file_id}/retry`);
                            dispatch(addUploads([f.file_id]));
                          })}><ReplayIcon fontSize="small" /></IconButton></Tooltip>
                        )}
                        {ACTIVE.has(f.processing_status) && (
                          <Tooltip title="Stop processing"><IconButton size="small" color="warning" onClick={() => stop(f)}>
                            <StopCircleOutlinedIcon fontSize="small" /></IconButton></Tooltip>
                        )}
                        {canDelete && <Tooltip title={ACTIVE.has(f.processing_status) ? "Stop and delete this file" : "Delete file and its statements"}>
                          <IconButton size="small" onClick={() => remove(f)}><DeleteOutlineIcon fontSize="small" /></IconButton></Tooltip>}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
        )}
      </TableCard>
    </>
  );
}
