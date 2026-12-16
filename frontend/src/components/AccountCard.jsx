import { Box, Chip, Divider, Paper, Stack, Typography } from "@mui/material";
import { bankTint } from "./ScopeBar";
import { date, money, num } from "../utils/format";

/** Bank-card style summary of one account: bank, masked number, holders, statement balances and coverage. */
export default function AccountCard({ a, selected, onClick, actions }) {
  const tint = bankTint(a.bank_name);
  const cur = a.currency;
  const holders = a.holders.map((h) => h.full_name).filter(Boolean).join(", ");
  return (
    <Paper onClick={onClick} sx={{ p: 0, height: "100%", cursor: onClick ? "pointer" : "default", overflow: "hidden",
      outline: selected ? 2 : 0, outlineColor: "primary.main", transition: "transform .15s, box-shadow .15s",
      "&:hover": onClick ? { transform: "translateY(-2px)", boxShadow: "0 12px 28px rgba(15,23,42,.12)" } : {} }}>
      <Box sx={{ p: 2, color: "#fff", position: "relative", overflow: "hidden", background: `linear-gradient(135deg, ${tint}, #0f172a 140%)` }}>
        <Box sx={{ position: "absolute", width: 160, height: 160, borderRadius: "50%", bgcolor: "rgba(255,255,255,.08)", top: -60, right: -40 }} />
        <Stack direction="row" justifyContent="space-between" alignItems="center" spacing={1} sx={{ position: "relative" }}>
          <Typography sx={{ fontWeight: 800, fontSize: 15 }} noWrap>{a.bank_name}</Typography>
          <Chip size="small" label={a.account_type || "Account"} sx={{ height: 22, color: "#fff", bgcolor: "rgba(255,255,255,.18)", fontWeight: 600 }} />
        </Stack>
        <Typography sx={{ mt: 2, fontFamily: "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace", letterSpacing: ".14em", fontSize: 16, position: "relative" }}>
          {a.account_number_masked || "Number not shown"}
        </Typography>
        <Typography noWrap sx={{ mt: 0.5, fontSize: 13, opacity: 0.85, position: "relative" }}>{holders || "Holder not identified"}</Typography>
      </Box>
      <Box sx={{ p: 2 }}>
        <Stack direction="row" justifyContent="space-between" spacing={1}>
          <Box>
            <Typography variant="caption" color="text.secondary">Opening{a.opening_date ? ` · ${date(a.opening_date)}` : ""}</Typography>
            <Typography fontWeight={700} sx={{ fontVariantNumeric: "tabular-nums" }}>{money(a.opening_balance, cur)}</Typography>
          </Box>
          <Box sx={{ textAlign: "right" }}>
            <Typography variant="caption" color="text.secondary">Closing{a.closing_date ? ` · ${date(a.closing_date)}` : ""}</Typography>
            <Typography fontWeight={700} sx={{ fontVariantNumeric: "tabular-nums" }}>{money(a.closing_balance, cur)}</Typography>
          </Box>
        </Stack>
        <Divider sx={{ my: 1.25 }} />
        <Stack direction="row" spacing={1.5} sx={{ color: "text.secondary" }} useFlexGap flexWrap="wrap">
          <Typography variant="caption">{a.statement_count} statement{a.statement_count === 1 ? "" : "s"}</Typography>
          <Typography variant="caption">{num(a.transaction_count)} transactions</Typography>
          {a.period_from && <Typography variant="caption">{date(a.period_from)} – {date(a.period_to)}</Typography>}
        </Stack>
        {actions && <Stack direction="row" spacing={1} sx={{ mt: 1.5 }} onClick={(e) => e.stopPropagation()}>{actions}</Stack>}
      </Box>
    </Paper>
  );
}
