import { useEffect, useMemo, useState } from "react";
import {
  Alert, Box, Button, Chip, Divider, FormControl, InputLabel, List, ListItemButton, ListItemText, MenuItem, Paper, Select, Stack, Tab,
  Table, TableBody, TableCell, TableHead, TableRow, Tabs, TextField, Tooltip, Typography,
} from "@mui/material";
import CheckCircleIcon from "@mui/icons-material/CheckCircleRounded";
import ErrorIcon from "@mui/icons-material/ErrorRounded";
import api, { errorText } from "../api/client";
import { ErrorAlert, Loading, useApi } from "./common";
import { datetime } from "../utils/format";

const mono = { fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace", fontSize: 12.5 };
const pretty = (v) => JSON.stringify(v, null, 2);

function JsonBox({ value, maxHeight = 360 }) {
  return (
    <Box component="pre" sx={{ ...mono, m: 0, p: 1.5, bgcolor: "action.hover", borderRadius: 1.5, overflow: "auto", maxHeight, whiteSpace: "pre-wrap", wordBreak: "break-word" }}>
      {typeof value === "string" ? value : pretty(value)}
    </Box>
  );
}

function parse(text) {
  try {
    return [JSON.parse(text), null];
  } catch (e) {
    return [null, e.message];
  }
}

/** Editable form for the text parts of a prompt; schemas are view-only (backend contract). */
function OverviewEditor({ doc, setDoc, readOnly }) {
  const lines = (arr) => (arr || []).join("\n");
  const set = (k, v) => setDoc({ ...doc, [k]: v });
  const [ctxText, setCtxText] = useState(pretty(doc.context));
  const [ehText, setEhText] = useState(pretty(doc.error_handling));
  const jsonField = (text, setText, key) => (
    <TextField label={key} value={text} multiline minRows={4} fullWidth disabled={readOnly} InputProps={{ sx: mono }}
      error={!!parse(text)[1]} helperText={parse(text)[1] || "JSON object"}
      onChange={(e) => { setText(e.target.value); const [v] = parse(e.target.value); if (v) set(key, v); }} />
  );
  return (
    <Stack spacing={2}>
      <TextField label="Role" value={doc.role} multiline fullWidth disabled={readOnly} onChange={(e) => set("role", e.target.value)} />
      <TextField label="Objective" value={doc.objective} multiline fullWidth disabled={readOnly} onChange={(e) => set("objective", e.target.value)} />
      <TextField label="Instructions (one per line)" value={lines(doc.instructions)} multiline minRows={5} fullWidth disabled={readOnly}
        onChange={(e) => set("instructions", e.target.value.split("\n").filter((x) => x.trim()))} />
      <TextField label="Validation rules (one per line; enforced by the backend)" value={lines(doc.validation_rules)} multiline minRows={3} fullWidth
        disabled={readOnly} onChange={(e) => set("validation_rules", e.target.value.split("\n").filter((x) => x.trim()))} />
      {jsonField(ctxText, setCtxText, "context")}
      {jsonField(ehText, setEhText, "error_handling")}
    </Stack>
  );
}

function ComparisonTable({ comparison }) {
  if (!comparison) return null;
  const color = { match: "success", different: "error", missing: "warning", not_compared: "default" };
  return (
    <>
      <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 1 }}>
        <Chip size="small" color={comparison.matches ? "success" : "warning"} label={comparison.matches ? "Matches expected" : "Differs from expected"} />
        <Typography variant="body2">{comparison.matching_fields}/{comparison.compared_fields} compared fields match
          {comparison.match_rate !== null && ` (${Math.round(comparison.match_rate * 100)}%)`}. Free-text fields are shown, not scored.</Typography>
      </Stack>
      <Box sx={{ maxHeight: 360, overflow: "auto" }}>
        <Table size="small" stickyHeader>
          <TableHead><TableRow><TableCell>Field</TableCell><TableCell>Expected</TableCell><TableCell>Actual</TableCell><TableCell>Result</TableCell></TableRow></TableHead>
          <TableBody>
            {comparison.fields.map((f) => (
              <TableRow key={f.path}>
                <TableCell sx={mono}>{f.path}</TableCell>
                <TableCell sx={mono}>{f.expected === undefined ? "—" : JSON.stringify(f.expected)}</TableCell>
                <TableCell sx={mono}>{f.actual === undefined ? "—" : JSON.stringify(f.actual)}</TableCell>
                <TableCell><Chip size="small" color={color[f.status]} label={f.status.replace("_", " ")} /></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Box>
    </>
  );
}

function TestPanel({ promptId, doc, draftChanged, canEdit }) {
  const [exampleIndex, setExampleIndex] = useState(0);
  const [input, setInput] = useState(pretty(doc.examples?.[0]?.input || {}));
  const [expected, setExpected] = useState(pretty(doc.examples?.[0]?.output || {}));
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const { data: history, reload } = useApi(`/settings/ai/prompts/${promptId}/tests`, null, { live: false });
  useEffect(() => {
    setExampleIndex(0);
    setInput(pretty(doc.examples?.[0]?.input || {}));
    setExpected(pretty(doc.examples?.[0]?.output || {}));
    setResult(null);
  }, [promptId]); // eslint-disable-line react-hooks/exhaustive-deps

  const pick = (i) => {
    setExampleIndex(i);
    setInput(pretty(doc.examples[i].input));
    setExpected(pretty(doc.examples[i].output));
  };
  const run = async () => {
    const [inp, e1] = parse(input);
    const [exp, e2] = expected.trim() ? parse(expected) : [null, null];
    if (e1 || e2) { setError(`Invalid JSON: ${e1 || e2}`); return; }
    setBusy(true); setError(null); setResult(null);
    try {
      const body = { input: inp, expected: exp };
      if (draftChanged) body.content = doc;
      const r = await api.post(`/settings/ai/prompts/${promptId}/test`, body);
      setResult(r.data);
      reload(true);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Stack spacing={2}>
      {!canEdit && <Alert severity="info">Only workspace owners and admins can run prompt tests.</Alert>}
      <Stack direction={{ xs: "column", sm: "row" }} spacing={1} alignItems={{ sm: "center" }}>
        <FormControl size="small" sx={{ minWidth: 260 }}>
          <InputLabel>Load example</InputLabel>
          <Select label="Load example" value={exampleIndex} onChange={(e) => pick(e.target.value)}>
            {(doc.examples || []).map((ex, i) => <MenuItem key={i} value={i}>{ex.name}</MenuItem>)}
          </Select>
        </FormControl>
        <Typography variant="caption" color="text.secondary">
          {draftChanged ? "Tests your unsaved edits (draft)." : "Tests the active version."} Runs on the local model; nothing is stored in statement tables.
        </Typography>
      </Stack>
      <Box sx={{ display: "grid", gap: 2, gridTemplateColumns: { xs: "1fr", md: "1fr 1fr" } }}>
        <TextField label="Input (injected data, JSON)" value={input} onChange={(e) => setInput(e.target.value)} multiline minRows={10} maxRows={22}
          InputProps={{ sx: mono }} error={!!parse(input)[1]} helperText={parse(input)[1] || "Validated against input_schema"} />
        <TextField label="Expected output (optional, JSON)" value={expected} onChange={(e) => setExpected(e.target.value)} multiline minRows={10} maxRows={22}
          InputProps={{ sx: mono }} error={!!(expected.trim() && parse(expected)[1])} helperText="Compared field by field with the actual output" />
      </Box>
      <Box><Button variant="contained" onClick={run} disabled={busy || !canEdit}>{busy ? "Running on local model…" : "Run test"}</Button></Box>
      <ErrorAlert error={error} />
      {result && (
        <Paper variant="outlined" sx={{ p: 2 }}>
          <Stack direction="row" spacing={1} flexWrap="wrap" useFlexGap sx={{ mb: 1.5 }}>
            <Chip size="small" icon={result.schema_valid ? <CheckCircleIcon /> : <ErrorIcon />} color={result.schema_valid ? "success" : "error"}
              label={result.schema_valid ? "Schema-valid JSON" : "Invalid response"} />
            <Chip size="small" label={`${((result.duration_ms || 0) / 1000).toFixed(1)} s`} />
            <Chip size="small" label={`${result.prompt_tokens ?? "?"} in / ${result.output_tokens ?? "?"} out tokens`} />
            <Chip size="small" label={`attempts: ${result.attempts ?? "?"}`} />
            <Chip size="small" variant="outlined" label={`${result.model_name} ${result.model_version || ""} · v${result.prompt_version}${result.is_draft ? " (draft)" : ""}`} />
          </Stack>
          {result.error && <Alert severity="error" sx={{ mb: 1.5 }}>{result.error}</Alert>}
          <ComparisonTable comparison={result.comparison} />
          <Box sx={{ display: "grid", gap: 2, mt: 2, gridTemplateColumns: { xs: "1fr", md: "1fr 1fr" } }}>
            <Box><Typography variant="subtitle2" gutterBottom>Validated output</Typography><JsonBox value={result.actual || {}} /></Box>
            <Box><Typography variant="subtitle2" gutterBottom>Raw LLM response</Typography><JsonBox value={result.raw_response || "—"} /></Box>
          </Box>
        </Paper>
      )}
      {history?.length > 0 && (
        <>
          <Divider />
          <Typography variant="subtitle2">Recent test runs</Typography>
          <Table size="small">
            <TableHead><TableRow><TableCell>When</TableCell><TableCell>Version</TableCell><TableCell>Valid</TableCell><TableCell>Expected</TableCell>
              <TableCell align="right">Time</TableCell><TableCell align="right">Tokens in/out</TableCell></TableRow></TableHead>
            <TableBody>
              {history.map((h) => (
                <TableRow key={h.run_id} hover sx={{ cursor: "pointer" }} onClick={() => setResult(h)}>
                  <TableCell>{datetime(h.created_at)}</TableCell>
                  <TableCell>{h.prompt_version}{h.is_draft ? " (draft)" : ""}</TableCell>
                  <TableCell>{h.schema_valid ? "yes" : "no"}</TableCell>
                  <TableCell>{h.matches_expected === null ? "—" : h.matches_expected ? "match" : `${Math.round((h.comparison?.match_rate || 0) * 100)}%`}</TableCell>
                  <TableCell align="right">{h.duration_ms ? `${(h.duration_ms / 1000).toFixed(1)} s` : "—"}</TableCell>
                  <TableCell align="right">{h.prompt_tokens ?? "—"} / {h.output_tokens ?? "—"}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </>
      )}
    </Stack>
  );
}

function PromptDetail({ promptId, onChanged }) {
  const { data, error, loading, reload } = useApi(`/settings/ai/prompts/${promptId}`, null, { live: false });
  const [tab, setTab] = useState("overview");
  const [doc, setDoc] = useState(null);
  const [rawText, setRawText] = useState("");
  const [note, setNote] = useState("");
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(false);
  const [editorKey, setEditorKey] = useState(0);
  const loadDoc = (d) => { setDoc(structuredClone(d)); setRawText(pretty(d)); setEditorKey((k) => k + 1); };
  useEffect(() => {
    if (data) { loadDoc(data.active); setMsg(null); }
  }, [data]); // eslint-disable-line react-hooks/exhaustive-deps
  const changed = useMemo(() => data && doc && JSON.stringify(doc) !== JSON.stringify(data.active), [data, doc]);
  if (loading || !data || !doc) return <Loading />;
  const canEdit = data.can_edit;

  const act = async (fn, ok) => {
    setBusy(true); setMsg(null);
    try {
      await fn();
      setMsg({ type: "success", text: ok });
      reload(true); onChanged();
    } catch (e) {
      const d = e?.response?.data?.detail;
      setMsg({ type: "error", text: d?.errors ? `${d.message}: ${d.errors.join("; ")}` : errorText(e) });
    } finally {
      setBusy(false);
    }
  };
  const validate = () => act(async () => {
    const r = await api.post("/settings/ai/prompts/validate", { content: doc });
    if (!r.data.valid) throw { response: { data: { detail: { message: "Not valid", errors: r.data.errors } } } };
  }, "The prompt is valid JSON and satisfies the prompt and output schemas.");
  const save = (activate) => act(() => api.post(`/settings/ai/prompts/${promptId}/versions`, { content: doc, change_note: note || null, activate }),
    activate ? "Saved and activated. New processing jobs use it immediately." : "Saved as an inactive version.");
  const applyRaw = () => {
    const [v, e] = parse(rawText);
    if (e) { setMsg({ type: "error", text: `Invalid JSON: ${e}` }); return; }
    setDoc(v); setEditorKey((k) => k + 1); setMsg({ type: "info", text: "Applied to the editor. Validate or save to keep it." });
  };

  return (
    <Paper sx={{ p: 2 }}>
      <Stack direction={{ xs: "column", md: "row" }} justifyContent="space-between" spacing={1} sx={{ mb: 1 }}>
        <Box>
          <Typography variant="h6">{data.active.title}</Typography>
          <Typography variant="body2" color="text.secondary">{data.active.description}</Typography>
        </Box>
        <Stack direction="row" spacing={1} alignItems="flex-start">
          <Chip size="small" color={data.active_source === "custom" ? "secondary" : "default"} label={`active v${data.active.version}`} />
          <Chip size="small" variant="outlined" label={data.active_source === "custom" ? "custom version" : "file default"} />
          {changed && <Chip size="small" color="warning" label="unsaved changes" />}
        </Stack>
      </Stack>
      <ErrorAlert error={error} />
      {msg && <Alert severity={msg.type} onClose={() => setMsg(null)} sx={{ mb: 1.5, whiteSpace: "pre-wrap" }}>{msg.text}</Alert>}
      <Tabs value={tab} onChange={(_, v) => { setTab(v); if (v === "json") setRawText(pretty(doc)); }} variant="scrollable" sx={{ mb: 2 }}>
        <Tab value="overview" label="Instructions" />
        <Tab value="schemas" label="Input / output schema" />
        <Tab value="examples" label={`Examples (${doc.examples.length})`} />
        <Tab value="json" label="JSON" />
        <Tab value="rendered" label="Sent to model" />
        <Tab value="test" label="Test" />
        <Tab value="versions" label={`Versions (${data.versions.length})`} />
      </Tabs>

      {tab === "overview" && <OverviewEditor key={editorKey} doc={doc} setDoc={setDoc} readOnly={!canEdit} />}
      {tab === "schemas" && (
        <>
          <Alert severity="info" sx={{ mb: 2 }}>Schemas are the backend contract (validated with JSON Schema and Pydantic). They are shown here but can only be changed in the source code.</Alert>
          <Box sx={{ display: "grid", gap: 2, gridTemplateColumns: { xs: "1fr", lg: "1fr 1fr" } }}>
            <Box><Typography variant="subtitle2" gutterBottom>input_schema</Typography><JsonBox value={doc.input_schema} maxHeight={520} /></Box>
            <Box><Typography variant="subtitle2" gutterBottom>output_schema (sent to Ollama as the format constraint)</Typography><JsonBox value={doc.output_schema} maxHeight={520} /></Box>
          </Box>
        </>
      )}
      {tab === "examples" && (
        <Stack spacing={2}>
          {doc.examples.map((ex, i) => (
            <Box key={i}>
              <Stack direction="row" spacing={1} alignItems="center"><Typography variant="subtitle2">{ex.name}</Typography>
                {ex.include_in_prompt && <Chip size="small" label="sent to the model as a demonstration" />}</Stack>
              <Box sx={{ display: "grid", gap: 1, gridTemplateColumns: { xs: "1fr", md: "1fr 1fr" }, mt: 0.5 }}>
                <JsonBox value={ex.input} maxHeight={260} /><JsonBox value={ex.output} maxHeight={260} />
              </Box>
            </Box>
          ))}
          <Typography variant="caption" color="text.secondary">Edit examples in the JSON tab. Every example must validate against both schemas.</Typography>
        </Stack>
      )}
      {tab === "json" && (
        <Stack spacing={1}>
          <TextField value={rawText} onChange={(e) => setRawText(e.target.value)} multiline minRows={18} maxRows={40} fullWidth disabled={!canEdit}
            InputProps={{ sx: mono }} error={!!parse(rawText)[1]} helperText={parse(rawText)[1] || "Full prompt document"} />
          {canEdit && <Box><Button onClick={applyRaw}>Apply JSON to editor</Button></Box>}
        </Stack>
      )}
      {tab === "rendered" && (
        <>
          <Typography variant="body2" color="text.secondary" gutterBottom>
            System message of the active version as sent to the local model. The statement data is sent separately as {"{\"task\", \"input\"}"}.
          </Typography>
          <JsonBox value={(() => { try { return JSON.parse(data.rendered_system_message); } catch { return data.rendered_system_message; } })()} maxHeight={560} />
        </>
      )}
      {tab === "test" && <TestPanel promptId={promptId} doc={doc} draftChanged={changed} canEdit={canEdit} />}
      {tab === "versions" && (
        <Stack spacing={1}>
          <Table size="small">
            <TableHead><TableRow><TableCell>Version</TableCell><TableCell>Note</TableCell><TableCell>Created</TableCell><TableCell>Status</TableCell><TableCell /></TableRow></TableHead>
            <TableBody>
              <TableRow>
                <TableCell>{data.default.version} (file default)</TableCell><TableCell>backend/prompts/{promptId}.json</TableCell><TableCell>—</TableCell>
                <TableCell>{data.active_source === "file" ? <Chip size="small" color="success" label="active" /> : "inactive"}</TableCell>
                <TableCell align="right">{canEdit && data.active_source !== "file" && (
                  <Button size="small" disabled={busy} onClick={() => act(() => api.post(`/settings/ai/prompts/${promptId}/restore-default`), "Default restored.")}>Restore default</Button>)}</TableCell>
              </TableRow>
              {data.versions.map((v) => (
                <TableRow key={v.version_id}>
                  <TableCell>{v.version}</TableCell><TableCell>{v.change_note || "—"}</TableCell><TableCell>{datetime(v.created_at)}</TableCell>
                  <TableCell>{v.is_active ? <Chip size="small" color="success" label="active" /> : "inactive"}</TableCell>
                  <TableCell align="right">{canEdit && !v.is_active && (
                    <Button size="small" disabled={busy} onClick={() => act(() => api.post(`/settings/ai/prompts/${promptId}/versions/${v.version_id}/activate`), `Version ${v.version} activated.`)}>Activate</Button>)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Stack>
      )}

      {canEdit && ["overview", "json", "examples"].includes(tab) && (
        <Stack direction={{ xs: "column", sm: "row" }} spacing={1} sx={{ mt: 2 }} alignItems={{ sm: "center" }}>
          <TextField size="small" label="Change note" value={note} onChange={(e) => setNote(e.target.value)} sx={{ flex: 1 }} />
          <Button onClick={validate} disabled={busy}>Validate</Button>
          <Button onClick={() => loadDoc(data.active)} disabled={busy || !changed}>Discard</Button>
          <Button variant="outlined" onClick={() => save(false)} disabled={busy || !changed}>Save as version</Button>
          <Button variant="contained" onClick={() => save(true)} disabled={busy || !changed}>Save &amp; activate</Button>
        </Stack>
      )}
      {!canEdit && <Alert severity="info" sx={{ mt: 2 }}>Read-only: only workspace owners and admins can edit prompts.</Alert>}
    </Paper>
  );
}

function CallStats() {
  const { data } = useApi("/settings/ai/call-stats", { hours: 24 * 30 });
  if (!data?.prompts?.length) return <Typography variant="body2" color="text.secondary">No LLM calls recorded yet.</Typography>;
  return (
    <Box sx={{ overflowX: "auto" }}>
      <Table size="small">
        <TableHead><TableRow><TableCell>Prompt</TableCell><TableCell>Version</TableCell><TableCell align="right">Calls</TableCell>
          <TableCell align="right">Valid 1st try</TableCell><TableCell align="right">Failed</TableCell><TableCell align="right">Avg time</TableCell>
          <TableCell align="right">Tokens in/out</TableCell></TableRow></TableHead>
        <TableBody>
          {data.prompts.map((r) => (
            <TableRow key={`${r.prompt_id}${r.prompt_version}${r.engine}`}>
              <TableCell>{r.prompt_id}{r.engine !== "json" && <Chip size="small" sx={{ ml: 1 }} label={r.engine} />}</TableCell>
              <TableCell>{r.prompt_version}</TableCell>
              <TableCell align="right">{r.calls}</TableCell>
              <TableCell align="right">{r.calls ? `${Math.round((100 * r.first_attempt_ok) / r.calls)}%` : "—"}</TableCell>
              <TableCell align="right">{r.failed}</TableCell>
              <TableCell align="right">{r.calls ? `${(r.duration_ms / r.calls / 1000).toFixed(1)} s` : "—"}</TableCell>
              <TableCell align="right">{r.prompt_tokens} / {r.output_tokens}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </Box>
  );
}

export default function PromptManagement() {
  const { data, error, loading, reload } = useApi("/settings/ai/prompts", null, { live: false });
  const [selected, setSelected] = useState(null);
  useEffect(() => { if (data && !selected) setSelected(data.prompts[0]?.prompt_id); }, [data, selected]);
  return (
    <Stack spacing={2}>
      <Alert severity="info">
        Every AI step uses one of these structured JSON prompts. Edits are saved as versions of this workspace only, validated
        against the prompt and output schemas, and used by the next processing job without any code change.
      </Alert>
      <ErrorAlert error={error} />
      <Box sx={{ display: "grid", gap: 2, gridTemplateColumns: { xs: "1fr", lg: "300px 1fr" } }}>
        <Paper sx={{ p: 1, alignSelf: "start" }}>
          {loading || !data ? <Loading /> : (
            <List dense disablePadding>
              {data.prompts.map((p) => (
                <ListItemButton key={p.prompt_id} selected={selected === p.prompt_id} onClick={() => setSelected(p.prompt_id)} sx={{ borderRadius: 1.5 }}>
                  <ListItemText primary={p.title} secondary={
                    <Tooltip title={p.description || ""}><span>{p.prompt_id} · v{p.active_version}{p.active_source === "custom" ? " · custom" : ""}</span></Tooltip>} />
                </ListItemButton>
              ))}
            </List>
          )}
        </Paper>
        {selected && <PromptDetail key={selected} promptId={selected} onChanged={() => reload(true)} />}
      </Box>
      <Paper sx={{ p: 2 }}>
        <Typography variant="subtitle1" fontWeight={600} gutterBottom>LLM calls by prompt version (last 30 days)</Typography>
        <CallStats />
      </Paper>
    </Stack>
  );
}
