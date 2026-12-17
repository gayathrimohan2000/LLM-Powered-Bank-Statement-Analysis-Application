import { useState } from "react";
import { Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, Divider, TextField, Typography } from "@mui/material";
import { useDispatch } from "react-redux";
import api, { errorText } from "../api/client";
import { loggedIn, logout } from "../store";

/** Change password (ends every other session) and sign out everywhere. */
export default function AccountDialog({ open, onClose }) {
  const dispatch = useDispatch();
  const [form, setForm] = useState({ current: "", next: "", again: "" });
  const [error, setError] = useState(null);
  const [done, setDone] = useState(false);
  const [busy, setBusy] = useState(false);
  const mismatch = form.again && form.next !== form.again;
  const close = () => {
    setForm({ current: "", next: "", again: "" });
    setError(null);
    setDone(false);
    onClose();
  };
  const change = async () => {
    setBusy(true);
    setError(null);
    try {
      const r = await api.post("/auth/change-password", { current_password: form.current, new_password: form.next });
      dispatch(loggedIn(r.data)); // the new token replaces the old one, which no longer works
      setDone(true);
      setForm({ current: "", next: "", again: "" });
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  const everywhere = async () => {
    if (!window.confirm("Sign out on every device, including this one?")) return;
    try {
      await api.post("/auth/logout-all");
    } finally {
      dispatch(logout());
    }
  };
  return (
    <Dialog open={open} onClose={close} fullWidth maxWidth="xs">
      <DialogTitle>Account security</DialogTitle>
      <DialogContent>
        {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
        {done && <Alert severity="success" sx={{ mb: 2 }}>Password changed. You were signed out on every other device.</Alert>}
        <Typography variant="subtitle2" sx={{ mb: 1 }}>Change password</Typography>
        <TextField fullWidth type="password" label="Current password" autoComplete="current-password" sx={{ mb: 1.5 }}
          value={form.current} onChange={(e) => setForm({ ...form, current: e.target.value })} />
        <TextField fullWidth type="password" label="New password (at least 10 characters)" autoComplete="new-password" sx={{ mb: 1.5 }}
          value={form.next} onChange={(e) => setForm({ ...form, next: e.target.value })} />
        <TextField fullWidth type="password" label="Repeat new password" autoComplete="new-password" error={!!mismatch}
          helperText={mismatch ? "Does not match" : " "} value={form.again} onChange={(e) => setForm({ ...form, again: e.target.value })} />
        <Button fullWidth variant="contained" sx={{ mt: 1 }} onClick={change}
          disabled={busy || !form.current || form.next.length < 10 || form.next !== form.again}>Change password</Button>
        <Divider sx={{ my: 2.5 }} />
        <Typography variant="subtitle2">Sign out everywhere</Typography>
        <Typography variant="body2" color="text.secondary" sx={{ mb: 1 }}>
          Ends every session of your account, on all devices. Use it if a device was lost or shared.
        </Typography>
        <Button color="error" variant="outlined" onClick={everywhere}>Sign out everywhere</Button>
      </DialogContent>
      <DialogActions><Button onClick={close}>Close</Button></DialogActions>
    </Dialog>
  );
}
