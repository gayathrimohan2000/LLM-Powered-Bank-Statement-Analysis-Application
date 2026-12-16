import { useEffect, useRef, useState } from "react";
import {
  Alert, Box, Button, Chip, IconButton, LinearProgress, Paper, Stack, Table, TableBody, TableCell, TableHead, TablePagination, TableRow,
  TextField, Tooltip, Typography,
} from "@mui/material";
import CloudUploadOutlinedIcon from "@mui/icons-material/CloudUploadOutlined";
import ReplayIcon from "@mui/icons-material/Replay";
import StopCircleOutlinedIcon from "@mui/icons-material/StopCircleOutlined";
import DeleteOutlineIcon from "@mui/icons-material/DeleteOutline";
import { alpha } from "@mui/material/styles";
import { useDispatch, useSelector } from "react-redux";
import { BRAND } from "../theme";
import api, { errorText } from "../api/client";
import { SearchField, TableCard } from "../components/bits";
import { EmptyState, ErrorAlert, PageHeader, StatusChip, useApi } from "../components/common";
import { addUploads, clearUploads } from "../store";
import { bytes, datetime } from "../utils/format";

const ACCEPT = ".csv,.xls,.xlsx,.json,.xml,.pdf,.txt";
const ACTIVE = new Set(["uploaded", "queued", "extracting", "understanding", "validating", "finalizing", "classifying"]);

function FileProgress({ st }) {
  const f = st.file;
  const job = st.jobs?.[0];
  const pct = job?.total_records ? Math.round((job.processed_records / job.total_records) * 100) : null;
  return (
    <Paper variant="outlined" sx={{ p: 1.5 }}>
      <Stack direction="row" justifyContent="space-between" alignItems="center" spacing={1}>
        <Typography variant="body2" fontWeight={600} noWrap title={f.file_name}>{f.file_name}</Typography>
        <StatusChip value={f.processing_status} />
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

  const send = async (fileList) => {
    const files = Array.from(fileList || []);
    if (!files.length) return;
    const form = new FormData();
    files.forEach((f) => form.append("files", f));
    setBusy(true);
    setError(null);
    setProgress(0);
    try {
      const r = await api.post("/files/upload", form, { onUploadProgress: (e) => setProgress(e.total ? Math.round((e.loaded / e.total) * 100) : 0) });
      setResults(r.data);
      const accepted = r.data.filter((x) => x.accepted && x.file).map((x) => x.file.file_id);
      if (accepted.length) dispatch(addUploads(accepted));
      history.reload(true);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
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
      <PageHeader icon={<CloudUploadOutlinedIcon />} title="Upload statements" subtitle="Files are encrypted at rest and read by the AI model on this machine." />
      <ErrorAlert error={error} />
      <Paper
        variant="outlined"
        onDragOver={(e) => { e.preventDefault(); setDrag(true); }}
        onDragLeave={() => setDrag(false)}
        onDrop={(e) => { e.preventDefault(); setDrag(false); send(e.dataTransfer.files); }}
        onClick={() => !busy && input.current?.click()}
        sx={{ p: { xs: 4, md: 6 }, textAlign: "center", cursor: "pointer", borderStyle: "dashed", borderWidth: 2, borderRadius: 5, mb: 3,
          borderColor: drag ? "primary.main" : "divider", transition: "all .15s",
          background: (t) => (drag ? alpha(t.palette.primary.main, 0.06)
            : `radial-gradient(circle at 50% 0%, ${alpha(t.palette.primary.main, 0.07)}, transparent 60%), ${t.palette.background.paper}`),
          "&:hover": { borderColor: "primary.main" } }}
      >
        <input ref={input} type="file" multiple accept={ACCEPT} hidden onChange={(e) => { send(e.target.files); e.target.value = ""; }} />
        <Box sx={{ width: 68, height: 68, mx: "auto", mb: 2, borderRadius: 4, display: "grid", placeItems: "center", background: BRAND.gradient,
          boxShadow: "0 12px 30px rgba(99,102,241,.35)" }}>
          <CloudUploadOutlinedIcon sx={{ fontSize: 34, color: "#fff" }} />
        </Box>
        <Typography variant="h6">Drop statements here, or <Box component="span" sx={{ color: "primary.main" }}>browse files</Box></Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>Upload several at once · one file may contain several accounts or periods</Typography>
        <Stack direction="row" spacing={0.75} justifyContent="center" flexWrap="wrap" useFlexGap sx={{ mt: 2 }}>
          {["CSV", "XLS", "XLSX", "JSON", "XML", "PDF", "Scanned PDF", "TXT"].map((f) => <Chip key={f} size="small" label={f} variant="outlined" />)}
        </Stack>
        {busy && <LinearProgress variant="determinate" value={progress} sx={{ mt: 3, maxWidth: 420, mx: "auto" }} />}
      </Paper>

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
            {recent.map((id) => (live[id] ? <FileProgress key={id} st={live[id]} /> : null))}
          </Box>
        </Box>
      )}

      <ErrorAlert error={history.error} />
      <TableCard title="All uploaded files" count={history.data ? `${history.data.total} files` : undefined}
        toolbar={<SearchField value={search} onChange={(e) => { setSearch(e.target.value); setPage(0); }} placeholder="Search file name" />}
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
                          <Typography variant="body2" fontWeight={600} noWrap title={f.file_name}>{f.file_name}</Typography>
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
                          <Tooltip title="Cancel processing"><IconButton size="small" onClick={() => act(() => api.post(`/files/${f.file_id}/cancel`))}>
                            <StopCircleOutlinedIcon fontSize="small" /></IconButton></Tooltip>
                        )}
                        <Tooltip title="Delete file and its statements"><IconButton size="small" onClick={() => {
                          if (window.confirm(`Delete ${f.file_name}? Transactions also proven by other statements are kept.`)) {
                            act(() => api.delete(`/files/${f.file_id}`));
                          }
                        }}><DeleteOutlineIcon fontSize="small" /></IconButton></Tooltip>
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
