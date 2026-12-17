import { Button, Paper, Typography } from "@mui/material";
import LockIcon from "@mui/icons-material/LockRounded";
import { useNavigate } from "react-router-dom";
import { ROLE_LABEL, useCan, useRole } from "../utils/permissions";

/** Page guard: a page the role cannot use explains why instead of failing with errors (the server refuses anyway). */
export default function RequirePermission({ perm, children }) {
  const can = useCan();
  const role = useRole();
  const navigate = useNavigate();
  if (can(perm)) return children;
  return (
    <Paper sx={{ p: { xs: 4, md: 6 }, textAlign: "center", maxWidth: 640, mx: "auto", mt: 4 }}>
      <LockIcon color="disabled" sx={{ fontSize: 48, mb: 1 }} />
      <Typography variant="h6" gutterBottom>Not available for your role</Typography>
      <Typography variant="body2" color="text.secondary">
        You are signed in as <b>{ROLE_LABEL[role] || role}</b> in this workspace, and this page needs a role with more rights.
        An owner or admin can change your role under Users &amp; Audit.
      </Typography>
      <Button sx={{ mt: 2 }} variant="contained" onClick={() => navigate("/")}>Go to cases</Button>
    </Paper>
  );
}
