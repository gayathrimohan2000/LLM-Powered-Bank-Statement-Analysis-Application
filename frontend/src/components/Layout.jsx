import { Suspense, useEffect, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  Avatar, Badge, Box, Divider, Drawer, IconButton, ListItemIcon, Menu, MenuItem, Select, Stack, Tooltip, Typography, useMediaQuery,
} from "@mui/material";
import { alpha, useTheme } from "@mui/material/styles";
import MenuIcon from "@mui/icons-material/MenuRounded";
import ChevronLeftIcon from "@mui/icons-material/ChevronLeftRounded";
import DashboardIcon from "@mui/icons-material/SpaceDashboardRounded";
import UploadIcon from "@mui/icons-material/CloudUploadRounded";
import FolderIcon from "@mui/icons-material/FolderCopyRounded";
import PersonIcon from "@mui/icons-material/BadgeRounded";
import BankIcon from "@mui/icons-material/AccountBalanceRounded";
import ListIcon from "@mui/icons-material/ReceiptLongRounded";
import CategoryIcon from "@mui/icons-material/DonutSmallRounded";
import InsightsIcon from "@mui/icons-material/AutoAwesomeRounded";
import ReviewIcon from "@mui/icons-material/FactCheckRounded";
import ChatIcon from "@mui/icons-material/ForumRounded";
import TuneIcon from "@mui/icons-material/TuneRounded";
import ReportIcon from "@mui/icons-material/SummarizeRounded";
import SettingsIcon from "@mui/icons-material/PsychologyRounded";
import UsersIcon from "@mui/icons-material/GroupsRounded";
import DarkIcon from "@mui/icons-material/DarkModeRounded";
import LightIcon from "@mui/icons-material/LightModeRounded";
import LogoutIcon from "@mui/icons-material/LogoutRounded";
import BellIcon from "@mui/icons-material/NotificationsNoneRounded";
import LogoIcon from "@mui/icons-material/QueryStatsRounded";
import WorkspaceIcon from "@mui/icons-material/WorkspacesRounded";
import CasesIcon from "@mui/icons-material/WorkRounded";
import SwitchIcon from "@mui/icons-material/UnfoldMoreRounded";
import CheckIcon from "@mui/icons-material/CheckRounded";
import { useDispatch, useSelector } from "react-redux";
import api from "../api/client";
import { caseInfo, closeCase, dataChanged, loggedIn, logout, openCase, switchWorkspace, toggleMode, toggleSidebar } from "../store";
import { ROLE_LABEL, useCan } from "../utils/permissions";
import { BRAND } from "../theme";
import { Loading, useApi } from "./common";
import AccountDialog from "./AccountDialog";
import ErrorBoundary from "./ErrorBoundary";
import KeyIcon from "@mui/icons-material/KeyRounded";

// Case pages (everything but Cases and Settings) work on the open case only, and are listed only while a case is open.
// [path, label, icon, permission]: an item is shown only to roles that hold the permission (PAGE_PERMISSION guards the
// route as well, and the server enforces it on every request).
export const NAV_GROUPS = [
  { label: "Cases", items: [["/", "All cases", CasesIcon, "view"]] },
  { label: "Case", needsCase: true, items: [["/dashboard", "Case dashboard", DashboardIcon, "view"], ["/insights", "AI Insights", InsightsIcon, "view"],
    ["/assistant", "AI Assistant", ChatIcon, "chat"]] },
  { label: "Data", needsCase: true, items: [["/upload", "Upload", UploadIcon, "upload"], ["/statements", "Statements", FolderIcon, "view"],
    ["/transactions", "Transactions", ListIcon, "view"], ["/accounts", "Bank Accounts", BankIcon, "view"], ["/persons", "People", PersonIcon, "view"]] },
  { label: "Analysis", needsCase: true, items: [["/categories", "AI Categories", CategoryIcon, "view"], ["/review", "Manual Review", ReviewIcon, "review"],
    ["/reports", "Reports", ReportIcon, "export"]] },
  { label: "Settings", items: [["/category-management", "Categories", TuneIcon, "manage_categories"], ["/settings", "AI Model", SettingsIcon, "manage_settings"],
    ["/users", "Users & Audit", UsersIcon, "manage_users"]] },
];
export const NAV = NAV_GROUPS.flatMap((g) => g.items);
export const PAGE_PERMISSION = Object.fromEntries(NAV.map(([to, , , perm]) => [to, perm]));
const WIDE = 260;
const NARROW = 76;

function Brand({ open }) {
  return (
    <Stack direction="row" alignItems="center" spacing={1.5} sx={{ px: open ? 2.5 : 0, justifyContent: open ? "flex-start" : "center", height: 64, flexShrink: 0 }}>
      <Box sx={{ width: 38, height: 38, borderRadius: 2.5, background: BRAND.gradient, display: "grid", placeItems: "center",
        boxShadow: "0 6px 20px rgba(99,102,241,.45)", flexShrink: 0 }}>
        <LogoIcon sx={{ color: "#fff", fontSize: 22 }} />
      </Box>
      {open && (
        <Box sx={{ lineHeight: 1 }}>
          <Typography sx={{ color: "#fff", fontWeight: 750, fontSize: 16, letterSpacing: "-0.02em" }}>Bank Statement AI</Typography>
          <Typography sx={{ color: "rgba(255,255,255,.5)", fontSize: 11.5, fontWeight: 500 }}>Private · runs offline</Typography>
        </Box>
      )}
    </Stack>
  );
}

function SidebarContent({ open, pending, onNavigate }) {
  const { pathname } = useLocation();
  const activeJobs = useSelector((s) => s.ui.activeJobs);
  const { caseId, info } = useSelector((s) => s.case);
  const can = useCan();
  const groups = NAV_GROUPS.filter((g) => !g.needsCase || caseId)
    .map((g) => ({ ...g, items: g.items.filter(([, , , perm]) => can(perm)) }))
    .filter((g) => g.items.length);
  return (
    <Box sx={{ height: "100%", display: "flex", flexDirection: "column", background: BRAND.sidebar, color: "#cbd5e1" }}>
      <Brand open={open} />
      <Box sx={{ flex: 1, minHeight: 0, overflowY: "auto", overflowX: "hidden", px: 1.5, pb: 1,
        scrollbarWidth: "thin", scrollbarColor: "rgba(255,255,255,.15) transparent",
        "&::-webkit-scrollbar": { width: 6 }, "&::-webkit-scrollbar-thumb": { background: "rgba(255,255,255,.15)", borderRadius: 3 },
        "&::-webkit-scrollbar-track": { background: "transparent" } }}>
        {groups.map((g) => (
          <Box key={g.label} sx={{ mt: 1.25 }}>
            {open ? (
              <Typography noWrap sx={{ px: 1.5, mb: 0.5, fontSize: 10.5, fontWeight: 700, letterSpacing: "0.08em", textTransform: "uppercase",
                color: "rgba(255,255,255,.35)" }} title={g.label === "Case" ? info?.name : undefined}>
                {g.label === "Case" && info ? `${info.case_number} · ${info.name}` : g.label}
              </Typography>
            ) : <Divider sx={{ borderColor: "rgba(255,255,255,.08)", mx: 1, mb: 1 }} />}
            {g.items.map(([to, text, Icon]) => {
              const active = to === "/" ? pathname === "/" : pathname.startsWith(to);
              const icon = <Icon sx={{ fontSize: 21 }} />;
              return (
                <Tooltip key={to} title={open ? "" : text} placement="right" arrow>
                  <Box component={NavLink} to={to} onClick={onNavigate}
                    sx={{
                      display: "flex", alignItems: "center", gap: 1.5, px: 1.5, py: 0.85, mb: 0.25, borderRadius: 2.5, textDecoration: "none",
                      justifyContent: open ? "flex-start" : "center",
                      color: active ? "#fff" : "rgba(226,232,240,.72)",
                      background: active ? "linear-gradient(135deg, rgba(99,102,241,.95), rgba(139,92,246,.85))" : "transparent",
                      boxShadow: active ? "0 6px 18px rgba(99,102,241,.35)" : "none",
                      transition: "background .15s, color .15s",
                      "&:hover": { background: active ? undefined : "rgba(255,255,255,.06)", color: "#fff" },
                    }}>
                    {to === "/review" && pending > 0 && !open ? <Badge color="warning" variant="dot">{icon}</Badge> : icon}
                    {open && <Typography sx={{ fontSize: 14, fontWeight: active ? 650 : 500, flex: 1 }} noWrap>{text}</Typography>}
                    {open && to === "/review" && pending > 0 && (
                      <Box sx={{ px: 0.9, py: 0.1, borderRadius: 5, fontSize: 11, fontWeight: 700,
                        bgcolor: active ? "rgba(255,255,255,.25)" : "#f59e0b", color: active ? "#fff" : "#1f1300" }}>
                        {pending > 999 ? "999+" : pending}
                      </Box>
                    )}
                  </Box>
                </Tooltip>
              );
            })}
          </Box>
        ))}
      </Box>
      <Tooltip placement="right" title="AI runs on this machine. Statement data never leaves it. Pages update by themselves when data changes.">
        <Stack direction="row" spacing={1} alignItems="center" justifyContent={open ? "flex-start" : "center"}
          sx={{ mx: 1.5, mb: 1.5, mt: 0.5, px: 1.5, py: 1, borderRadius: 2.5, flexShrink: 0, bgcolor: "rgba(255,255,255,.05)", border: "1px solid rgba(255,255,255,.08)" }}>
          <Box sx={{ width: 8, height: 8, borderRadius: "50%", flexShrink: 0, bgcolor: activeJobs ? "#fbbf24" : "#34d399",
            boxShadow: `0 0 0 3px ${activeJobs ? "rgba(251,191,36,.2)" : "rgba(52,211,153,.2)"}`,
            animation: activeJobs ? "bsaPulse 1.4s ease-in-out infinite" : "none", "@keyframes bsaPulse": { "50%": { opacity: 0.35 } } }} />
          {open && (
            <Typography noWrap sx={{ color: "rgba(255,255,255,.75)", fontSize: 12, fontWeight: 600 }}>
              {activeJobs ? `Processing · ${activeJobs} job${activeJobs === 1 ? "" : "s"}` : "Local AI · private & up to date"}
            </Typography>
          )}
        </Stack>
      </Tooltip>
    </Box>
  );
}

export default function Layout() {
  const dispatch = useDispatch();
  const navigate = useNavigate();
  const theme = useTheme();
  const mobile = useMediaQuery(theme.breakpoints.down("md"));
  const { sidebarOpen, mode } = useSelector((s) => s.ui);
  const { user, workspaces, workspaceId } = useSelector((s) => s.auth);
  const { pathname } = useLocation();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [menu, setMenu] = useState(null);
  const [caseMenu, setCaseMenu] = useState(null);
  const [account, setAccount] = useState(false);
  const { caseId, info } = useSelector((s) => s.case);
  const can = useCan();
  const { data: reviewStats } = useApi(caseId && can("review") ? "/review/stats" : null, null, { interval: 30000, enabled: !!caseId && can("review") });
  // Keep role and permissions current: an admin may change this user's role, or remove them from the workspace,
  // while they are signed in. Refresh on load, every 2 minutes and when the tab regains focus (also renews the token).
  useEffect(() => {
    let alive = true;
    const refresh = async () => {
      try {
        const r = await api.get("/auth/me");
        if (!alive) return;
        const stillMember = r.data.workspaces.some((w) => w.workspace_id === workspaceId);
        dispatch(loggedIn(r.data));
        if (!stillMember) {
          dispatch(closeCase());
          navigate("/");
        }
      } catch { /* 401 signs out through the API client; anything else: retry later */ }
    };
    refresh();
    const t = setInterval(refresh, 120000);
    window.addEventListener("focus", refresh);
    return () => { alive = false; clearInterval(t); window.removeEventListener("focus", refresh); };
  }, [dispatch, workspaceId]); // eslint-disable-line react-hooks/exhaustive-deps
  const caseList = useApi(caseMenu ? "/cases" : null, { page_size: 20, status: "open" }, { enabled: !!caseMenu, live: false });
  // The open case may have been renamed, closed or deleted elsewhere: refresh its name, or leave it if it is gone.
  useEffect(() => {
    if (!caseId) return;
    api.get(`/cases/${caseId}`).then((r) => dispatch(caseInfo(r.data)))
      .catch((e) => { if (e?.response?.status === 404) dispatch(closeCase()); });
  }, [caseId, dispatch]);
  // Live updates: poll a cheap change stamp; when it moves, every page refetches its data quietly (no reload).
  const activeJobs = useSelector((s) => s.ui.activeJobs);
  useEffect(() => {
    let stamp = null;
    let alive = true;
    const tick = async () => {
      try {
        const r = await api.get("/changes");
        if (!alive) return;
        dispatch(dataChanged({ changed: stamp !== null && r.data.stamp !== stamp, activeJobs: r.data.active_jobs }));
        stamp = r.data.stamp;
      } catch { /* offline or signed out: try again next tick */ }
    };
    tick();
    const t = setInterval(tick, activeJobs ? 3000 : 6000);
    return () => { alive = false; clearInterval(t); };
  }, [dispatch, workspaceId, caseId, activeJobs > 0]); // eslint-disable-line react-hooks/exhaustive-deps
  const pending = caseId && reviewStats ? Object.values(reviewStats).reduce((a, b) => a + b, 0) : 0;
  const open = mobile ? true : sidebarOpen;
  const width = mobile ? 0 : sidebarOpen ? WIDE : NARROW;
  const current = NAV.find(([to]) => (to === "/" ? pathname === "/" : pathname.startsWith(to)));
  const group = NAV_GROUPS.find((g) => g.items.includes(current));
  const ws = workspaces.find((w) => w.workspace_id === workspaceId);
  const initials = (user?.full_name || "?").split(/\s+/).map((p) => p[0]).slice(0, 2).join("").toUpperCase();

  return (
    <Box sx={{ display: "flex", minHeight: "100vh", bgcolor: "background.default" }}>
      {mobile ? (
        <Drawer open={mobileOpen} onClose={() => setMobileOpen(false)} PaperProps={{ sx: { width: WIDE, bgcolor: "transparent" } }}>
          <SidebarContent open pending={pending} onNavigate={() => setMobileOpen(false)} />
        </Drawer>
      ) : (
        <Box component="nav" sx={{ width, flexShrink: 0, transition: "width .2s" }}>
          <Box sx={{ position: "fixed", top: 0, left: 0, bottom: 0, width, transition: "width .2s", zIndex: 1200 }}>
            <SidebarContent open={open} pending={pending} />
          </Box>
        </Box>
      )}

      <Box sx={{ flex: 1, minWidth: 0, display: "flex", flexDirection: "column" }}>
        <Box component="header" sx={{
          position: "sticky", top: 0, zIndex: 1100, height: { xs: 58, md: 68 }, px: { xs: 1, md: 3 }, display: "flex", alignItems: "center", gap: { xs: 0.5, sm: 1.5 },
          backdropFilter: "saturate(180%) blur(12px)", backgroundColor: alpha(theme.palette.background.default, 0.8),
          borderBottom: 1, borderColor: "divider",
        }}>
          <IconButton onClick={() => (mobile ? setMobileOpen(true) : dispatch(toggleSidebar()))} aria-label="toggle navigation">
            {!mobile && sidebarOpen ? <ChevronLeftIcon /> : <MenuIcon />}
          </IconButton>
          <Box sx={{ flex: 1, minWidth: 0 }}>
            <Typography variant="caption" color="text.secondary" sx={{ fontWeight: 600, display: { xs: "none", sm: "block" }, lineHeight: 1.2 }}>
              {group?.needsCase && info ? `${info.case_number} · ${group.label}` : group?.label || "Workspace"}
            </Typography>
            <Typography sx={{ fontWeight: 700, fontSize: 17, letterSpacing: "-0.01em", lineHeight: 1.25 }} noWrap>{current?.[1] || "Cases"}</Typography>
          </Box>
          <Tooltip title={caseId ? "Switch case" : "Open a case to upload and analyse statements"}>
            <Box component="button" onClick={(e) => setCaseMenu(e.currentTarget)} aria-label="switch case"
              sx={{ display: "flex", alignItems: "center", gap: 1, px: 1.25, py: 0.6, maxWidth: { xs: 150, sm: 280 }, cursor: "pointer",
                border: 1, borderColor: caseId ? "primary.main" : "divider", borderRadius: 2, bgcolor: caseId ? alpha(theme.palette.primary.main, 0.08) : "transparent",
                color: "text.primary", font: "inherit" }}>
              <CasesIcon sx={{ fontSize: 18, color: caseId ? "primary.main" : "text.secondary" }} />
              <Box sx={{ minWidth: 0, textAlign: "left" }}>
                <Typography noWrap sx={{ fontSize: 11, fontWeight: 700, fontFamily: "monospace", color: "primary.main", lineHeight: 1.1 }}>
                  {info?.case_number || "No case open"}
                </Typography>
                {info && <Typography noWrap sx={{ fontSize: 13, fontWeight: 600, lineHeight: 1.2 }}>{info.name}</Typography>}
              </Box>
              <SwitchIcon sx={{ fontSize: 18, color: "text.secondary" }} />
            </Box>
          </Tooltip>
          <Menu anchorEl={caseMenu} open={!!caseMenu} onClose={() => setCaseMenu(null)} PaperProps={{ sx: { mt: 1, minWidth: 280, maxHeight: 420 } }}>
            <Typography variant="caption" color="text.secondary" sx={{ px: 2, fontWeight: 700 }}>OPEN CASES</Typography>
            {(caseList.data?.items || []).map((c) => (
              <MenuItem key={c.case_id} selected={c.case_id === caseId}
                onClick={() => { setCaseMenu(null); if (c.case_id !== caseId) { dispatch(openCase(c)); navigate("/dashboard"); } }}>
                <ListItemIcon>{c.case_id === caseId ? <CheckIcon fontSize="small" /> : null}</ListItemIcon>
                <Box sx={{ minWidth: 0 }}>
                  <Typography noWrap variant="body2" fontWeight={600}>{c.name}</Typography>
                  <Typography variant="caption" color="text.secondary" sx={{ fontFamily: "monospace" }}>{c.case_number}</Typography>
                </Box>
              </MenuItem>
            ))}
            {caseList.data && !caseList.data.items.length && <MenuItem disabled>No open cases</MenuItem>}
            <Divider />
            <MenuItem onClick={() => { setCaseMenu(null); navigate("/"); }}><ListItemIcon><CasesIcon fontSize="small" /></ListItemIcon>All cases…</MenuItem>
            {caseId && (
              <MenuItem onClick={() => { setCaseMenu(null); dispatch(closeCase()); navigate("/"); }}>
                <ListItemIcon><LogoutIcon fontSize="small" /></ListItemIcon>Leave this case
              </MenuItem>
            )}
          </Menu>
          <Select size="small" value={workspaceId || ""} renderValue={() => (ws ? `${ws.name} · ${ROLE_LABEL[ws.role] || ws.role}` : "Workspace")}
            onChange={(e) => { dispatch(switchWorkspace(e.target.value)); window.location.reload(); }}
            startAdornment={<WorkspaceIcon sx={{ fontSize: 18, mr: 1, color: "text.secondary" }} />}
            sx={{ minWidth: 170, display: { xs: "none", sm: "flex" }, "& .MuiSelect-select": { py: 0.9, fontWeight: 600, fontSize: 14 } }}>
            {workspaces.map((w) => (
              <MenuItem key={w.workspace_id} value={w.workspace_id}>
                {w.name}<Typography component="span" variant="caption" color="text.secondary" sx={{ ml: 1 }}>{w.role}</Typography>
              </MenuItem>
            ))}
          </Select>
          <Tooltip title={pending ? `${pending} items need review` : "Nothing to review"}>
            <IconButton disabled={!caseId || !can("review")} onClick={() => navigate("/review")}><Badge color="warning" badgeContent={pending} max={99}><BellIcon /></Badge></IconButton>
          </Tooltip>
          <Tooltip title={mode === "light" ? "Dark mode" : "Light mode"}>
            <IconButton onClick={() => dispatch(toggleMode())}>{mode === "light" ? <DarkIcon /> : <LightIcon />}</IconButton>
          </Tooltip>
          <IconButton onClick={(e) => setMenu(e.currentTarget)} sx={{ p: 0.5 }} aria-label="account menu">
            <Avatar sx={{ width: 34, height: 34, fontSize: 14, fontWeight: 700, background: BRAND.gradient }}>{initials}</Avatar>
          </IconButton>
          <Menu anchorEl={menu} open={!!menu} onClose={() => setMenu(null)} anchorOrigin={{ horizontal: "right", vertical: "bottom" }}
            transformOrigin={{ horizontal: "right", vertical: "top" }} PaperProps={{ sx: { mt: 1, minWidth: 220 } }}>
            <Box sx={{ px: 2, py: 1.25 }}>
              <Typography fontWeight={650}>{user?.full_name}</Typography>
              <Typography variant="body2" color="text.secondary" noWrap>{user?.email}</Typography>
              <Typography variant="caption" color="text.secondary">{ws?.name} · your role: <b>{ROLE_LABEL[ws?.role] || ws?.role}</b></Typography>
            </Box>
            <Divider />
            {workspaces.length > 1 && (
              <Box sx={{ display: { xs: "block", sm: "none" } }}>
                <Typography variant="caption" color="text.secondary" sx={{ px: 2, fontWeight: 700 }}>SWITCH WORKSPACE</Typography>
                {workspaces.map((w) => (
                  <MenuItem key={w.workspace_id} selected={w.workspace_id === workspaceId}
                    onClick={() => { setMenu(null); if (w.workspace_id !== workspaceId) { dispatch(switchWorkspace(w.workspace_id)); window.location.reload(); } }}>
                    <ListItemIcon><WorkspaceIcon fontSize="small" /></ListItemIcon>{w.name}
                  </MenuItem>
                ))}
                <Divider />
              </Box>
            )}
            <MenuItem onClick={() => { setMenu(null); setAccount(true); }}><ListItemIcon><KeyIcon fontSize="small" /></ListItemIcon>Password & sessions</MenuItem>
            {can("manage_users") && (
              <MenuItem onClick={() => { setMenu(null); navigate("/users"); }}><ListItemIcon><UsersIcon fontSize="small" /></ListItemIcon>Users & audit</MenuItem>
            )}
            {can("manage_settings") && (
              <MenuItem onClick={() => { setMenu(null); navigate("/settings"); }}><ListItemIcon><SettingsIcon fontSize="small" /></ListItemIcon>AI model</MenuItem>
            )}
            <Divider />
            <MenuItem onClick={() => dispatch(logout())}><ListItemIcon><LogoutIcon fontSize="small" /></ListItemIcon>Sign out</MenuItem>
          </Menu>
        </Box>
        <Box component="main" sx={{ flex: 1, p: { xs: 1.25, sm: 2, md: 3 }, maxWidth: 1680, width: "100%", mx: "auto" }}>
          <ErrorBoundary resetKey={pathname}>
            <Suspense fallback={<Loading />}>
              <Outlet />
            </Suspense>
          </ErrorBoundary>
        </Box>
      </Box>
      <AccountDialog open={account} onClose={() => setAccount(false)} />
    </Box>
  );
}
