import { useState } from "react";
import { Alert, Box, Button, IconButton, InputAdornment, Paper, Stack, TextField, ToggleButton, ToggleButtonGroup, Typography } from "@mui/material";
import LogoIcon from "@mui/icons-material/QueryStatsRounded";
import LockIcon from "@mui/icons-material/LockRounded";
import AutoIcon from "@mui/icons-material/AutoAwesomeRounded";
import ChartIcon from "@mui/icons-material/InsightsRounded";
import DocIcon from "@mui/icons-material/DocumentScannerRounded";
import Visibility from "@mui/icons-material/VisibilityRounded";
import VisibilityOff from "@mui/icons-material/VisibilityOffRounded";
import { useDispatch } from "react-redux";
import api, { errorText } from "../api/client";
import { loggedIn } from "../store";
import { BRAND } from "../theme";

const FEATURES = [
  [DocIcon, "Any statement format", "CSV, Excel, JSON, XML, PDF, scanned PDFs and text, with several accounts per file."],
  [AutoIcon, "AI that shows its work", "Every category comes with a confidence and a reason; uncertain cases wait for you."],
  [ChartIcon, "Figures you can trust", "All totals are computed by the database, never by the model."],
  [LockIcon, "Private by design", "The AI model runs on this machine. Nothing is sent to the cloud."],
];

export default function Login() {
  const dispatch = useDispatch();
  const [tab, setTab] = useState("login");
  const [form, setForm] = useState({ email: "", password: "", full_name: "", workspace_name: "My Workspace" });
  const [show, setShow] = useState(false);
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = tab === "login"
        ? await api.post("/auth/login", { email: form.email, password: form.password })
        : await api.post("/auth/register", form);
      dispatch(loggedIn(r.data));
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Box sx={{ minHeight: "100vh", display: "grid", gridTemplateColumns: { xs: "1fr", md: "1.05fr 1fr" }, bgcolor: "background.default" }}>
      <Box sx={{ display: { xs: "none", md: "flex" }, flexDirection: "column", justifyContent: "space-between", p: 6, position: "relative",
        overflow: "hidden", background: BRAND.sidebar, color: "#fff" }}>
        <Box sx={{ position: "absolute", width: 520, height: 520, borderRadius: "50%", background: BRAND.gradient, filter: "blur(120px)",
          opacity: 0.35, top: -160, right: -180 }} />
        <Box sx={{ position: "absolute", width: 380, height: 380, borderRadius: "50%", background: "#0ea5e9", filter: "blur(120px)",
          opacity: 0.18, bottom: -120, left: -100 }} />
        <Stack direction="row" spacing={1.5} alignItems="center" sx={{ position: "relative" }}>
          <Box sx={{ width: 42, height: 42, borderRadius: 2.5, background: BRAND.gradient, display: "grid", placeItems: "center" }}>
            <LogoIcon sx={{ color: "#fff" }} />
          </Box>
          <Typography sx={{ fontWeight: 750, fontSize: 18 }}>Bank Statement AI</Typography>
        </Stack>
        <Box sx={{ position: "relative", maxWidth: 520 }}>
          <Typography sx={{ fontSize: 40, fontWeight: 800, letterSpacing: "-0.035em", lineHeight: 1.1 }}>
            Understand every transaction across all your bank statements.
          </Typography>
          <Typography sx={{ mt: 2, color: "rgba(255,255,255,.65)", fontSize: 16 }}>
            Upload statements from any bank. A local AI reads them, links people and accounts, and categorises every transaction.
          </Typography>
          <Stack spacing={2.25} sx={{ mt: 5 }}>
            {FEATURES.map(([Icon, title, text]) => (
              <Stack key={title} direction="row" spacing={2} alignItems="flex-start">
                <Box sx={{ width: 38, height: 38, borderRadius: 2.5, display: "grid", placeItems: "center", bgcolor: "rgba(255,255,255,.08)",
                  border: "1px solid rgba(255,255,255,.12)", flexShrink: 0 }}>
                  <Icon sx={{ fontSize: 20, color: "#c4b5fd" }} />
                </Box>
                <Box>
                  <Typography fontWeight={650}>{title}</Typography>
                  <Typography sx={{ color: "rgba(255,255,255,.6)", fontSize: 14 }}>{text}</Typography>
                </Box>
              </Stack>
            ))}
          </Stack>
        </Box>
        <Typography sx={{ position: "relative", color: "rgba(255,255,255,.4)", fontSize: 12.5 }}>Runs fully offline · Encrypted at rest</Typography>
      </Box>

      <Box sx={{ display: "grid", placeItems: "center", p: { xs: 2, sm: 4 } }}>
        <Paper sx={{ p: { xs: 3, sm: 5 }, width: "100%", maxWidth: 460 }}>
          <Stack direction="row" spacing={1.25} alignItems="center" sx={{ mb: 3, display: { md: "none" } }}>
            <Box sx={{ width: 36, height: 36, borderRadius: 2, background: BRAND.gradient, display: "grid", placeItems: "center" }}>
              <LogoIcon sx={{ color: "#fff", fontSize: 20 }} />
            </Box>
            <Typography fontWeight={750}>Bank Statement AI</Typography>
          </Stack>
          <Typography variant="h4" sx={{ fontSize: 28 }}>{tab === "login" ? "Welcome back" : "Create your account"}</Typography>
          <Typography color="text.secondary" sx={{ mt: 0.75, mb: 3 }}>
            {tab === "login" ? "Sign in to continue to your workspace." : "You'll be the owner of a new private workspace."}
          </Typography>
          <ToggleButtonGroup exclusive fullWidth value={tab} onChange={(_e, v) => { if (v) { setTab(v); setError(null); } }} sx={{ mb: 3 }}>
            <ToggleButton value="login">Sign in</ToggleButton>
            <ToggleButton value="register">Create account</ToggleButton>
          </ToggleButtonGroup>
          <form onSubmit={submit}>
            <Stack spacing={2}>
              {tab === "register" && <TextField label="Full name" required value={form.full_name} onChange={set("full_name")} />}
              <TextField label="Email" type="email" required autoComplete="username" value={form.email} onChange={set("email")} />
              <TextField label="Password" type={show ? "text" : "password"} required
                autoComplete={tab === "login" ? "current-password" : "new-password"}
                helperText={tab === "register" ? "At least 10 characters" : ""} value={form.password} onChange={set("password")}
                InputProps={{ endAdornment: (
                  <InputAdornment position="end">
                    <IconButton size="small" onClick={() => setShow(!show)} aria-label="show password">{show ? <VisibilityOff /> : <Visibility />}</IconButton>
                  </InputAdornment>
                ) }} />
              {tab === "register" && (
                <TextField label="Workspace name" required value={form.workspace_name} onChange={set("workspace_name")}
                  helperText="Creates a new, private workspace with you as its owner. To join an existing workspace, ask its owner or an admin to add you." />
              )}
              {error && <Alert severity="error">{error}</Alert>}
              <Button type="submit" variant="contained" size="large" disabled={busy} sx={{ py: 1.4 }}>
                {busy ? "Please wait…" : tab === "login" ? "Sign in" : "Create account"}
              </Button>
            </Stack>
          </form>
        </Paper>
      </Box>
    </Box>
  );
}
