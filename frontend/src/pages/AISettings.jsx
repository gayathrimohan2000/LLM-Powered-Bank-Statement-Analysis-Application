import { useEffect, useState } from "react";
import PageIcon from "@mui/icons-material/PsychologyRounded";
import {
  Alert, Box, Button, Chip, FormControlLabel, Grid2 as Grid, MenuItem, Paper, Stack, Switch, Tab, Table, TableBody, TableCell, TableHead, TableRow,
  Tabs, TextField, Typography,
} from "@mui/material";
import api, { errorText } from "../api/client";
import { ErrorAlert, Loading, PageHeader, useApi } from "../components/common";
import PromptManagement from "../components/PromptManagement";
import { datetime } from "../utils/format";

const FIELDS = [
  ["temperature", "Temperature", 0.05, "Lower = more deterministic. 0–0.2 recommended for extraction."],
  ["num_ctx", "Context window (tokens)", 1024, "Larger uses more memory."],
  ["review_threshold", "Review threshold", 0.05, "Classifications below this confidence go to manual review."],
  ["transfer_threshold", "Transfer threshold", 0.05, "Minimum confidence to auto-confirm an own-account transfer."],
  ["batch_size", "Classification batch size", 1, "Transactions per LLM request."],
  ["max_concurrency", "Max concurrency", 1, "Parallel LLM requests per worker."],
  ["request_timeout_seconds", "Request timeout (s)", 10, ""],
  ["max_retries", "Max retries", 1, "Retries after an invalid or failed response."],
  ["chunk_size_lines", "Text chunk size (lines)", 5, "Lines per request for unstructured statements."],
];

export default function AISettings() {
  const { data, error, loading, reload } = useApi("/settings/ai");
  const { data: models, reload: reloadModels } = useApi("/settings/ai/models");
  const { data: benches, reload: reloadBenches } = useApi("/settings/ai/benchmarks");
  const [form, setForm] = useState(null);
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState(null);
  const [tab, setTab] = useState("model");
  useEffect(() => { if (data) setForm({ ...data }); }, [data]);

  const save = async () => {
    setBusy("save");
    try {
      const body = { model_name: form.model_name, enable_cache: form.enable_cache, prompt_engine: form.prompt_engine || "json" };
      FIELDS.forEach(([k]) => { body[k] = Number(form[k]); });
      await api.put("/settings/ai", body);
      setMsg({ type: "success", text: "Settings saved. New jobs use them immediately." });
      reload(true);
    } catch (e) {
      setMsg({ type: "error", text: errorText(e) });
    } finally {
      setBusy(null);
    }
  };
  const test = async () => {
    setBusy("test");
    try {
      const r = await api.post("/settings/ai/test");
      setMsg(r.data.ok ? { type: "success", text: `${r.data.model} answered in ${r.data.latency_ms} ms using ${r.data.prompt_version || "prompt"}: “${r.data.reply}”` } : { type: "error", text: r.data.error });
      reloadModels(true);
    } catch (e) {
      setMsg({ type: "error", text: errorText(e) });
    } finally {
      setBusy(null);
    }
  };
  const bench = async () => {
    setBusy("bench");
    try {
      await api.post("/settings/ai/benchmark");
      reloadBenches(true);
      reloadModels(true);
    } catch (e) {
      setMsg({ type: "error", text: errorText(e) });
    } finally {
      setBusy(null);
    }
  };

  return (
    <>
      <PageHeader icon={<PageIcon />} title="AI model settings" subtitle="All inference runs on the local Ollama server. No statement data leaves this machine." />
      <ErrorAlert error={error} />
      <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ mb: 2 }}>
        <Tab value="model" label="Model" />
        <Tab value="prompts" label="Prompts" />
      </Tabs>
      {tab === "prompts" && <PromptManagement />}
      {tab === "model" && msg && <Alert severity={msg.type} onClose={() => setMsg(null)} sx={{ mb: 2 }}>{msg.text}</Alert>}
      {tab === "model" && <Grid container spacing={2}>
        <Grid size={{ xs: 12, lg: 7 }}>
          <Paper sx={{ p: 2 }}>
            {loading || !form ? <Loading /> : (
              <Stack spacing={2}>
                <TextField select={!!models?.models?.length} label="Model" value={form.model_name}
                  onChange={(e) => setForm({ ...form, model_name: e.target.value })}
                  helperText="Install models with `ollama pull <name>`. Check each model's licence before commercial use.">
                  {(models?.models || []).map((m) => (
                    <MenuItem key={m.name} value={m.name}>{m.name} · {m.parameter_size || "?"} · {m.quantization || ""} · {m.size_mb} MB</MenuItem>
                  ))}
                  {!!models?.models?.length && !models.models.find((m) => m.name === form.model_name) && (
                    <MenuItem value={form.model_name}>{form.model_name} (not installed)</MenuItem>
                  )}
                </TextField>
                <Box sx={{ display: "grid", gap: 2, gridTemplateColumns: { xs: "1fr", sm: "1fr 1fr" } }}>
                  {FIELDS.map(([k, l, step, help]) => (
                    <TextField key={k} type="number" label={l} value={form[k]} inputProps={{ step }} helperText={help}
                      onChange={(e) => setForm({ ...form, [k]: e.target.value })} />
                  ))}
                </Box>
                <TextField select label="Prompt engine" value={form.prompt_engine || "json"}
                  onChange={(e) => setForm({ ...form, prompt_engine: e.target.value })}
                  helperText="Structured JSON prompts (default, editable in the Prompts tab). The legacy text prompts are kept only for A/B comparison.">
                  <MenuItem value="json">Structured JSON prompts</MenuItem>
                  <MenuItem value="legacy_text">Legacy text prompts (comparison baseline)</MenuItem>
                </TextField>
                <FormControlLabel control={<Switch checked={!!form.enable_cache} onChange={(e) => setForm({ ...form, enable_cache: e.target.checked })} />}
                  label="Reuse confident classifications for identical narrations (keyed hash cache; narrations are not stored)" />
                <Stack direction="row" spacing={1}>
                  <Button variant="contained" onClick={save} disabled={!!busy}>Save</Button>
                  <Button onClick={test} disabled={!!busy}>{busy === "test" ? "Testing…" : "Test connection"}</Button>
                </Stack>
                <Typography variant="caption" color="text.secondary">Last updated {datetime(form.updated_at)}</Typography>
              </Stack>
            )}
          </Paper>
        </Grid>
        <Grid size={{ xs: 12, lg: 5 }}>
          <Paper sx={{ p: 2, mb: 2 }}>
            <Typography variant="subtitle1" fontWeight={600} gutterBottom>Local Ollama</Typography>
            {!models ? <Loading /> : !models.available ? <Alert severity="error">{models.error}</Alert> : (
              <>
                <Typography variant="body2" gutterBottom>Configured: <b>{models.configured}</b></Typography>
                <Typography variant="body2">Installed models: {models.models.map((m) => m.name).join(", ") || "none"}</Typography>
                <Typography variant="body2">Loaded in memory: {models.running.map((m) => `${m.name} (${m.memory_mb} MB)`).join(", ") || "none"}</Typography>
              </>
            )}
          </Paper>
          <Paper sx={{ p: 2 }}>
            <Stack direction="row" justifyContent="space-between" alignItems="center">
              <Typography variant="subtitle1" fontWeight={600}>Benchmark</Typography>
              <Button size="small" variant="outlined" onClick={bench} disabled={!!busy}>{busy === "bench" ? "Running… (may take minutes)" : "Run benchmark"}</Button>
            </Stack>
            <Typography variant="caption" color="text.secondary">
              Classifies a built-in set of labelled narrations with the configured model and measures accuracy, latency and memory.
            </Typography>
            {benches?.length > 0 && (
              <Table size="small" sx={{ mt: 1 }}>
                <TableHead><TableRow><TableCell>Model</TableCell><TableCell align="right">Accuracy</TableCell><TableCell align="right">Avg latency</TableCell>
                  <TableCell align="right">Memory</TableCell><TableCell>When</TableCell></TableRow></TableHead>
                <TableBody>
                  {benches.map((b) => (
                    <TableRow key={b.benchmark_id}>
                      <TableCell>{b.model_name} <Chip size="small" label={`n=${b.sample_size}`} /></TableCell>
                      <TableCell align="right">{b.category_accuracy !== null ? `${(b.category_accuracy * 100).toFixed(0)}%` : "—"}</TableCell>
                      <TableCell align="right">{b.avg_latency_ms ? `${(b.avg_latency_ms / 1000).toFixed(1)} s` : "—"}</TableCell>
                      <TableCell align="right">{b.model_memory_mb ? `${b.model_memory_mb} MB` : "—"}</TableCell>
                      <TableCell>{datetime(b.created_at)}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            )}
          </Paper>
        </Grid>
      </Grid>}
    </>
  );
}
