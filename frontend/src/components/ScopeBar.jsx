import { useState } from "react";
import { Autocomplete, Avatar, Box, Button, ButtonBase, Chip, Collapse, List, ListItemButton, MenuItem, Paper, Popover, Stack, TextField, Typography } from "@mui/material";
import ExpandIcon from "@mui/icons-material/ExpandMoreRounded";
import { alpha } from "@mui/material/styles";
import TuneIcon from "@mui/icons-material/TuneRounded";
import RestartIcon from "@mui/icons-material/RestartAltRounded";
import LayersIcon from "@mui/icons-material/LayersRounded";
import { useDispatch, useSelector } from "react-redux";
import { resetScope, setScope } from "../store";
import { useApi } from "./common";
import { BRAND } from "../theme";

/** Stable colour per bank name (fixed palette, so a bank keeps its colour everywhere). */
const BANK_TINTS = ["#4f46e5", "#0ea5e9", "#10b981", "#f59e0b", "#ec4899", "#8b5cf6", "#14b8a6", "#ef4444"];
export function bankTint(name = "") {
  let h = 0;
  for (const ch of name) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return BANK_TINTS[h % BANK_TINTS.length];
}
export function bankInitials(name = "") {
  const words = name.replace(/\b(bank|of|the|ltd|limited)\b/gi, " ").trim().split(/\s+/).filter(Boolean);
  return (words.length > 1 ? words[0][0] + words[1][0] : (words[0] || name || "?").slice(0, 2)).toUpperCase();
}

export function BankAvatar({ name, size = 34 }) {
  const tint = bankTint(name);
  return (
    <Avatar variant="rounded" sx={{ width: size, height: size, fontSize: size * 0.38, fontWeight: 800, borderRadius: size * 0.08,
      color: tint, bgcolor: alpha(tint, 0.14) }}>{bankInitials(name)}</Avatar>
  );
}

/** Searchable single-select over {id, label} options ("" = none). Scales to hundreds of statements or accounts. */
export function Pick({ label, options, value, onChange, allLabel, width = 240 }) {
  const all = { id: "", label: allLabel };
  const opts = [all, ...(options || [])];
  return (
    <Autocomplete size="small" options={opts} value={opts.find((o) => o.id === (value || "")) || all} disableClearable
      isOptionEqualToValue={(a, b) => a.id === b.id} getOptionLabel={(o) => o.label}
      onChange={(_e, o) => onChange(o?.id || "")} sx={{ width: { xs: "100%", md: width } }}
      renderOption={(props, o) => <li {...props} key={o.id || "all"}><Typography variant="body2" noWrap>{o.label}</Typography></li>}
      renderInput={(p) => <TextField {...p} label={label} />} />
  );
}

const CHIP_ACCOUNTS = 4;
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;

/** Compact bank selector: one button showing the current choice; a searchable list of every bank behind it.
 * Takes the same space for 2 banks or 200. */
function BankSelect({ banks, value, onChange }) {
  const [anchor, setAnchor] = useState(null);
  const [q, setQ] = useState("");
  const chosen = banks.find((b) => b.bank_id === value);
  const totalAccounts = banks.reduce((n, b) => n + b.account_count, 0);
  const close = () => { setAnchor(null); setQ(""); };
  const shown = banks.filter((b) => b.bank_name.toLowerCase().includes(q.toLowerCase()));
  const allIcon = <Avatar variant="rounded" sx={{ width: 28, height: 28, borderRadius: 1, background: BRAND.gradient }}><LayersIcon sx={{ fontSize: 16 }} /></Avatar>;
  return (
    <>
      <ButtonBase onClick={(e) => setAnchor(e.currentTarget)} sx={{
        height: 40, px: 1, pr: 0.75, gap: 1, borderRadius: 2, border: "1px solid", borderColor: anchor ? "primary.main" : "divider",
        justifyContent: "flex-start", textAlign: "left", width: { xs: "100%", sm: 260 }, "&:hover": { borderColor: "text.primary" },
      }}>
        {chosen ? <BankAvatar name={chosen.bank_name} size={28} /> : allIcon}
        <Box sx={{ minWidth: 0, flex: 1, lineHeight: 1.1 }}>
          <Typography noWrap sx={{ fontWeight: 700, fontSize: 13.5 }}>{chosen ? chosen.bank_name : "All banks"}</Typography>
          <Typography noWrap sx={{ fontSize: 11, color: "text.secondary" }}>
            {chosen ? plural(chosen.account_count, "account") : `${plural(banks.length, "bank")} · ${plural(totalAccounts, "account")}`}
          </Typography>
        </Box>
        <ExpandIcon fontSize="small" sx={{ color: "text.secondary", transform: anchor ? "rotate(180deg)" : "none", transition: "transform .15s" }} />
      </ButtonBase>
      <Popover open={!!anchor} anchorEl={anchor} onClose={close} anchorOrigin={{ vertical: "bottom", horizontal: "left" }}
        PaperProps={{ sx: { p: 1, mt: 0.75, width: 320, maxWidth: "calc(100vw - 24px)" } }}>
        {banks.length > 6 && <TextField size="small" fullWidth autoFocus placeholder={`Search ${banks.length} banks`} value={q}
          onChange={(e) => setQ(e.target.value)} sx={{ mb: 0.5 }} />}
        <List dense sx={{ maxHeight: 360, overflowY: "auto" }}>
          {!q && (
            <ListItemButton selected={!value} sx={{ borderRadius: 2, gap: 1.25 }} onClick={() => { onChange(""); close(); }}>
              {allIcon}
              <Box sx={{ flex: 1 }}><Typography variant="body2" fontWeight={700}>All banks</Typography>
                <Typography variant="caption" color="text.secondary">{plural(banks.length, "bank")} · {plural(totalAccounts, "account")}</Typography></Box>
            </ListItemButton>
          )}
          {shown.map((b) => (
            <ListItemButton key={b.bank_id} selected={value === b.bank_id} sx={{ borderRadius: 2, gap: 1.25 }}
              onClick={() => { onChange(b.bank_id); close(); }}>
              <BankAvatar name={b.bank_name} size={28} />
              <Box sx={{ minWidth: 0, flex: 1 }}><Typography variant="body2" fontWeight={600} noWrap>{b.bank_name}</Typography>
                <Typography variant="caption" color="text.secondary">{plural(b.account_count, "account")}</Typography></Box>
            </ListItemButton>
          ))}
          {shown.length === 0 && <Typography variant="body2" color="text.secondary" sx={{ p: 1.5 }}>No bank matches "{q}".</Typography>}
        </List>
      </Popover>
    </>
  );
}

/** Bank selector plus the chosen bank's accounts (chips for a few, a searchable picker for many), then any trailing
 * controls, all in one wrapping row. Bound to the global scope, so the choice follows every page. */
export function BankFilter({ showAccounts = true, trailing }) {
  const scope = useSelector((s) => s.scope);
  const dispatch = useDispatch();
  const { data: opts } = useApi("/dashboard/options");
  const { data: banks } = useApi("/banks");
  const set = (patch) => dispatch(setScope(patch));
  const pickBank = (bankId) => set({ view: bankId ? "bank" : "consolidated", bank_id: bankId, account_id: "", statement_id: "" });
  const pickAccount = (accountId) => set(accountId ? { view: "account", account_id: accountId, statement_id: "" }
    : { view: scope.bank_id ? "bank" : "consolidated", account_id: "", statement_id: "" });
  const accounts = (opts?.accounts || []).filter((a) => !scope.bank_id || a.bank_id === scope.bank_id);
  const all = [...(banks || [])].sort((a, b) => a.bank_name.localeCompare(b.bank_name));
  const shortLabel = (a) => a.label.replace(/^.*?(XXXX)/, "$1");
  const showAcc = showAccounts && scope.bank_id && accounts.length > 0;
  return (
    <Stack direction="row" spacing={1} alignItems="center" useFlexGap flexWrap="wrap">
      <BankSelect banks={all} value={scope.bank_id} onChange={pickBank} />
      {showAcc && (accounts.length > CHIP_ACCOUNTS ? (
        <Pick label={`Account (${accounts.length})`} allLabel="All accounts" options={accounts.map((a) => ({ id: a.id, label: shortLabel(a) }))}
          value={scope.account_id} onChange={pickAccount} width={220} />
      ) : (
        <Stack direction="row" spacing={0.75} useFlexGap flexWrap="wrap" alignItems="center">
          <Chip label="All accounts" size="small" onClick={() => pickAccount("")} color={!scope.account_id ? "primary" : "default"}
            variant={!scope.account_id ? "filled" : "outlined"} />
          {accounts.map((a) => (
            <Chip key={a.id} size="small" label={shortLabel(a)} onClick={() => pickAccount(a.id)}
              color={scope.account_id === a.id ? "primary" : "default"} variant={scope.account_id === a.id ? "filled" : "outlined"}
              sx={{ fontVariantNumeric: "tabular-nums" }} />
          ))}
        </Stack>
      ))}
      {trailing}
    </Stack>
  );
}

/**
 * Filters above the data, shared by Overview, Transactions, AI Categories, Insights and Reports.
 * Row 1: bank selector (All banks / each bank). Row 2: the selected bank's accounts, dates, currency.
 * "More filters" adds person, statement and category scopes.
 */
export default function ScopeBar() {
  const scope = useSelector((s) => s.scope);
  const dispatch = useDispatch();
  const { data: opts } = useApi("/dashboard/options");
  const [more, setMore] = useState(Boolean(scope.person_id || scope.statement_id || scope.category_id));
  const set = (patch) => dispatch(setScope(patch));

  const accounts = (opts?.accounts || []).filter((a) => !scope.bank_id || a.bank_id === scope.bank_id);
  const statements = (opts?.statements || []).filter((s) => accounts.some((a) => a.id === s.account_id));
  const advancedCount = [scope.person_id, scope.statement_id, scope.category_id].filter(Boolean).length;

  return (
    <Paper sx={{ p: { xs: 1.25, md: 1.5 }, mb: 2.5 }}>
      <BankFilter trailing={
        <Stack direction="row" spacing={1} alignItems="center" useFlexGap flexWrap="wrap" sx={{ ml: { lg: "auto" }, width: { xs: "100%", lg: "auto" } }}>
          <TextField size="small" type="date" label="From" InputLabelProps={{ shrink: true }} value={scope.date_from} sx={{ width: { xs: "calc(50% - 4px)", sm: 150 } }}
            onChange={(e) => set({ date_from: e.target.value })} />
          <TextField size="small" type="date" label="To" InputLabelProps={{ shrink: true }} value={scope.date_to} sx={{ width: { xs: "calc(50% - 4px)", sm: 150 } }}
            onChange={(e) => set({ date_to: e.target.value })} />
          <TextField select size="small" label="Currency" value={scope.currency} sx={{ width: 130 }} onChange={(e) => set({ currency: e.target.value })}>
            <MenuItem value="">All</MenuItem>
            {(opts?.currencies || []).map((c) => <MenuItem key={c} value={c}>{c}</MenuItem>)}
          </TextField>
          <Button size="small" variant={more ? "outlined" : "text"} startIcon={<TuneIcon />} onClick={() => setMore(!more)}>
            More{advancedCount ? ` (${advancedCount})` : ""}
          </Button>
          <Button size="small" color="inherit" startIcon={<RestartIcon />} onClick={() => dispatch(resetScope())}>Reset</Button>
        </Stack>
      } />

      <Collapse in={more} unmountOnExit>
        <Stack direction={{ xs: "column", md: "row" }} spacing={1.25} useFlexGap flexWrap="wrap" sx={{ mt: 1.25, pt: 1.25, borderTop: 1, borderColor: "divider" }}>
          <Pick label="Person" allLabel="Everyone" options={opts?.persons} value={scope.person_id} onChange={(v) => set({ person_id: v })} />
          <Pick label={`Statement (${statements.length})`} allLabel="All statements" options={statements} value={scope.statement_id}
            onChange={(v) => set({ statement_id: v })} width={380} />
          <Pick label="Category" allLabel="All categories" options={opts?.categories} value={scope.category_id} onChange={(v) => set({ category_id: v })} />
        </Stack>
      </Collapse>
    </Paper>
  );
}
