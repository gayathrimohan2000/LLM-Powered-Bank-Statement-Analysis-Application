/** Small presentational pieces shared by the data tables. */
import { Box, InputAdornment, Paper, Stack, TextField, Tooltip, Typography } from "@mui/material";
import { alpha } from "@mui/material/styles";
import SearchIcon from "@mui/icons-material/SearchRounded";
import InIcon from "@mui/icons-material/SouthWestRounded";
import OutIcon from "@mui/icons-material/NorthEastRounded";
import VerifiedIcon from "@mui/icons-material/VerifiedRounded";
import { BankAvatar } from "./ScopeBar";
import { money } from "../utils/format";

const CAT_TINTS = ["#4f46e5", "#0891b2", "#059669", "#d97706", "#db2777", "#7c3aed", "#0d9488", "#dc2626", "#2563eb", "#65a30d"];
export function tintFor(name = "") {
  let h = 0;
  for (const ch of name) h = (h * 33 + ch.charCodeAt(0)) >>> 0;
  return CAT_TINTS[h % CAT_TINTS.length];
}

/** Category with optional subcategory: a soft tinted pill (colour stays with the category name). */
export function CategoryTag({ name, sub, empty = "Not categorised" }) {
  if (!name) return <Typography variant="caption" color="text.disabled">{empty}</Typography>;
  const tint = tintFor(name);
  return (
    <Box sx={{ minWidth: 0 }}>
      <Box component="span" sx={{ display: "inline-flex", alignItems: "center", gap: 0.75, px: 1, py: 0.25, borderRadius: 1.5, fontSize: 12.5, fontWeight: 600,
        color: tint, bgcolor: alpha(tint, 0.1), maxWidth: "100%", whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>
        <Box component="span" sx={{ width: 6, height: 6, borderRadius: "50%", bgcolor: tint, flexShrink: 0 }} />{name}
      </Box>
      {sub && <Typography variant="caption" color="text.secondary" noWrap component="div" sx={{ mt: 0.25, pl: 0.5 }}>{sub}</Typography>}
    </Box>
  );
}

/** Signed amount: credits green with "+", debits with "−"; always tabular figures. */
export function Amount({ txn, bold = true }) {
  const credit = txn.transaction_type === "credit";
  return (
    <Typography variant="body2" sx={{ fontWeight: bold ? 700 : 500, fontVariantNumeric: "tabular-nums", whiteSpace: "nowrap",
      color: credit ? "success.main" : "text.primary" }}>
      {credit ? "+" : "−"}{money(credit ? txn.credit_amount : txn.debit_amount, txn.currency)}
    </Typography>
  );
}

export function DirectionIcon({ type }) {
  const credit = type === "credit";
  return (
    <Box sx={{ width: 30, height: 30, borderRadius: 2, display: "grid", placeItems: "center", flexShrink: 0,
      color: credit ? "success.main" : "text.secondary", bgcolor: (t) => alpha(credit ? t.palette.success.main : t.palette.text.secondary, 0.1) }}>
      {credit ? <InIcon sx={{ fontSize: 16 }} /> : <OutIcon sx={{ fontSize: 16 }} />}
    </Box>
  );
}

export function BankCell({ bank, last4, sub }) {
  return (
    <Stack direction="row" spacing={1} alignItems="center" sx={{ minWidth: 0 }}>
      <BankAvatar name={bank || "?"} size={26} />
      <Box sx={{ minWidth: 0 }}>
        <Typography variant="body2" fontWeight={600} noWrap>{bank || "Unknown bank"}</Typography>
        <Typography variant="caption" color="text.secondary" noWrap component="div" sx={{ fontVariantNumeric: "tabular-nums" }}>
          {last4 !== undefined ? `XXXX${last4 || "????"}` : ""}{sub ? `${last4 !== undefined ? " · " : ""}${sub}` : ""}
        </Typography>
      </Box>
    </Stack>
  );
}

/** AI confidence as a short bar + number; a check badge for manual verification. */
export function Confidence({ value, review, verified }) {
  if (verified) {
    return <Tooltip title="Manually verified — AI will never change it"><Stack direction="row" spacing={0.5} alignItems="center" justifyContent="flex-end"
      sx={{ color: "success.main" }}><VerifiedIcon sx={{ fontSize: 16 }} /><Typography variant="caption" fontWeight={700}>Verified</Typography></Stack></Tooltip>;
  }
  if (value === null || value === undefined) return <Typography variant="caption" color="text.disabled">—</Typography>;
  const p = Math.round(Number(value) * 100);
  const color = review ? "warning.main" : p >= 85 ? "success.main" : "primary.main";
  return (
    <Tooltip title={review ? "Below the review threshold — check it in Manual Review" : "AI confidence"}>
      <Stack direction="row" spacing={1} alignItems="center" justifyContent="flex-end">
        <Box sx={{ width: 44, height: 5, borderRadius: 3, bgcolor: "action.hover", overflow: "hidden" }}>
          <Box sx={{ width: `${p}%`, height: "100%", bgcolor: color }} />
        </Box>
        <Typography variant="caption" fontWeight={700} sx={{ color, width: 32, textAlign: "right" }}>{p}%</Typography>
      </Stack>
    </Tooltip>
  );
}

/** Table card: a toolbar row (title/count left, filters + actions right) above the table. */
export function TableCard({ title, count, toolbar, actions, children, footer }) {
  return (
    <Paper sx={{ overflow: "hidden" }}>
      <Stack direction={{ xs: "column", md: "row" }} spacing={1.5} alignItems={{ md: "center" }} sx={{ px: 2, py: 1.75, borderBottom: 1, borderColor: "divider" }}
        useFlexGap flexWrap="wrap">
        {(title || count !== undefined) && (
          <Stack direction="row" spacing={1} alignItems="baseline" sx={{ mr: "auto" }}>
            {title && <Typography fontWeight={700}>{title}</Typography>}
            {count !== undefined && <Typography variant="body2" color="text.secondary">{count}</Typography>}
          </Stack>
        )}
        {toolbar}
        {actions}
      </Stack>
      <Box sx={{ overflowX: "auto" }}>{children}</Box>
      {footer}
    </Paper>
  );
}

export function SearchField({ value, onChange, placeholder = "Search", width = 280 }) {
  return (
    <TextField size="small" value={value} onChange={onChange} placeholder={placeholder} sx={{ width: { xs: "100%", md: width } }}
      InputProps={{ startAdornment: <InputAdornment position="start"><SearchIcon fontSize="small" sx={{ color: "text.disabled" }} /></InputAdornment> }} />
  );
}
