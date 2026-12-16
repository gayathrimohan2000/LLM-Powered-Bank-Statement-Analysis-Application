import { useEffect, useRef, useState } from "react";
import {
  Alert, Avatar, Box, Chip, IconButton, InputBase, Paper, Stack, Table, TableBody, TableCell, TableHead, TableRow, Tooltip, Typography,
} from "@mui/material";
import { alpha, keyframes } from "@mui/material/styles";
import SendIcon from "@mui/icons-material/ArrowUpwardRounded";
import BotIcon from "@mui/icons-material/AutoAwesomeRounded";
import FilterIcon from "@mui/icons-material/FilterAltRounded";
import ClearIcon from "@mui/icons-material/DeleteSweepRounded";
import FoodIcon from "@mui/icons-material/RestaurantRounded";
import StoreIcon from "@mui/icons-material/StorefrontRounded";
import BankIcon from "@mui/icons-material/AccountBalanceRounded";
import CalendarIcon from "@mui/icons-material/CalendarMonthRounded";
import SalaryIcon from "@mui/icons-material/PaymentsRounded";
import AlertIcon from "@mui/icons-material/TroubleshootRounded";
import { useSelector } from "react-redux";
import api, { errorText } from "../api/client";
import TransactionDrawer from "../components/TransactionDrawer";
import { BRAND } from "../theme";

const EXAMPLES = [
  [FoodIcon, "How much did I spend on food?", "#f97316"],
  [StoreIcon, "Show my top 10 merchants", "#8b5cf6"],
  [BankIcon, "Compare spending by bank", "#0ea5e9"],
  [CalendarIcon, "Monthly summary", "#10b981"],
  [SalaryIcon, "List salary credits", "#6366f1"],
  [AlertIcon, "Show unusual spending", "#ef4444"],
];

const bounce = keyframes`0%, 80%, 100% { transform: scale(0.6); opacity: .4 } 40% { transform: scale(1); opacity: 1 }`;

function Typing() {
  return (
    <Stack direction="row" spacing={0.75} sx={{ py: 1 }}>
      {[0, 1, 2].map((i) => (
        <Box key={i} sx={{ width: 8, height: 8, borderRadius: "50%", bgcolor: "primary.main", animation: `${bounce} 1.2s ${i * 0.15}s infinite ease-in-out` }} />
      ))}
    </Stack>
  );
}

function ResultTable({ result, onOpen }) {
  if (!result || !result.rows?.length) return null;
  const cols = result.columns.filter((c) => c !== "transaction_id");
  return (
    <Box sx={{ mt: 1.5, maxHeight: 360, overflow: "auto", border: 1, borderColor: "divider", borderRadius: 3 }}>
      <Table size="small" stickyHeader>
        <TableHead><TableRow>{cols.map((c) => <TableCell key={c}>{c.replace(/_/g, " ")}</TableCell>)}</TableRow></TableHead>
        <TableBody>
          {result.rows.map((r, i) => (
            <TableRow key={i} hover={!!r.transaction_id} sx={{ cursor: r.transaction_id ? "pointer" : "default" }}
              onClick={() => r.transaction_id && onOpen(r.transaction_id)}>
              {cols.map((c) => (
                <TableCell key={c} sx={{ fontVariantNumeric: "tabular-nums", whiteSpace: c === "description" ? "normal" : "nowrap" }}>{String(r[c] ?? "")}</TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
      {result.total_matching > result.rows.length && (
        <Typography variant="caption" color="text.secondary" sx={{ p: 1.25, display: "block" }}>
          Showing {result.rows.length} of {result.total_matching}. Open Transactions or Reports to see them all.
        </Typography>
      )}
    </Box>
  );
}

function BotAvatar() {
  return <Avatar sx={{ width: 34, height: 34, background: BRAND.gradient }}><BotIcon sx={{ fontSize: 18 }} /></Avatar>;
}

export default function Assistant() {
  const user = useSelector((s) => s.auth.user);
  const [messages, setMessages] = useState([]);
  const [q, setQ] = useState("");
  const [busy, setBusy] = useState(false);
  const [openId, setOpenId] = useState(null);
  const end = useRef();
  const started = useRef(0);
  const [elapsed, setElapsed] = useState(0);
  useEffect(() => end.current?.scrollIntoView({ behavior: "smooth", block: "end" }), [messages, busy]);
  useEffect(() => {
    if (!busy) return undefined;
    const t = setInterval(() => setElapsed(Math.round((Date.now() - started.current) / 1000)), 1000);
    return () => clearInterval(t);
  }, [busy]);

  const ask = async (question) => {
    const text = (question ?? q).trim();
    if (text.length < 2 || busy) return;
    setQ("");
    setMessages((m) => [...m, { role: "user", text }]);
    setBusy(true);
    started.current = Date.now();
    setElapsed(0);
    try {
      const r = await api.post("/chat", { question: text });
      setMessages((m) => [...m, { role: "assistant", ...r.data, seconds: Math.round((Date.now() - started.current) / 1000) }]);
    } catch (e) {
      setMessages((m) => [...m, { role: "assistant", error: errorText(e) }]);
    } finally {
      setBusy(false);
    }
  };

  const empty = messages.length === 0;
  const firstName = (user?.full_name || "").split(" ")[0];

  return (
    <Box sx={{ height: { xs: "calc(100vh - 100px)", md: "calc(100vh - 124px)" }, display: "flex", flexDirection: "column", maxWidth: 980, mx: "auto" }}>
      <Box sx={{ flex: 1, overflow: "auto", px: { xs: 0.5, md: 2 }, pb: 2 }}>
        {empty ? (
          <Box sx={{ textAlign: "center", pt: { xs: 4, md: 8 } }}>
            <Box sx={{ width: 64, height: 64, mx: "auto", borderRadius: 4, background: BRAND.gradient, display: "grid", placeItems: "center",
              boxShadow: "0 12px 32px rgba(99,102,241,.35)" }}>
              <BotIcon sx={{ color: "#fff", fontSize: 32 }} />
            </Box>
            <Typography variant="h4" sx={{ mt: 2.5, fontSize: { xs: 24, md: 30 } }}>
              {firstName ? `Hi ${firstName}, what would you like to know?` : "What would you like to know?"}
            </Typography>
            <Typography color="text.secondary" sx={{ mt: 1, mb: 4 }}>
              Ask about spending, income, merchants or banks. Figures come straight from your data.
            </Typography>
            <Box sx={{ display: "grid", gap: 1.5, gridTemplateColumns: { xs: "1fr", sm: "1fr 1fr", md: "1fr 1fr 1fr" }, textAlign: "left" }}>
              {EXAMPLES.map(([Icon, text, color]) => (
                <Paper key={text} onClick={() => ask(text)} sx={{ p: 2, cursor: "pointer", transition: "all .15s",
                  "&:hover": { borderColor: color, transform: "translateY(-2px)", boxShadow: `0 8px 24px ${alpha(color, 0.18)}` } }}>
                  <Box sx={{ width: 34, height: 34, borderRadius: 2, display: "grid", placeItems: "center", color, bgcolor: alpha(color, 0.12), mb: 1.25 }}>
                    <Icon sx={{ fontSize: 19 }} />
                  </Box>
                  <Typography fontWeight={600} fontSize={14.5}>{text}</Typography>
                </Paper>
              ))}
            </Box>
          </Box>
        ) : (
          <Stack spacing={2.5} sx={{ pt: 1 }}>
            {messages.map((m, i) => (m.role === "user" ? (
              <Box key={i} sx={{ alignSelf: "flex-end", maxWidth: "78%", px: 2, py: 1.25, borderRadius: "18px 18px 4px 18px", color: "#fff",
                background: BRAND.gradient, boxShadow: "0 6px 18px rgba(99,102,241,.25)" }}>
                <Typography variant="body2" sx={{ fontSize: 14.5 }}>{m.text}</Typography>
              </Box>
            ) : (
              <Stack key={i} direction="row" spacing={1.5} alignItems="flex-start">
                <BotAvatar />
                <Box sx={{ flex: 1, minWidth: 0 }}>
                  {m.error ? <Alert severity="error">{m.error}</Alert> : (
                    <Paper sx={{ p: 2, borderRadius: "4px 18px 18px 18px" }}>
                      <Typography variant="body2" sx={{ whiteSpace: "pre-wrap", fontSize: 14.5, lineHeight: 1.65 }}>{m.answer}</Typography>
                      {m.key_points?.length > 0 && (
                        <Box component="ul" sx={{ my: 1, pl: 2.5 }}>
                          {m.key_points.map((k, j) => <li key={j}><Typography variant="body2" sx={{ fontSize: 14 }}>{k}</Typography></li>)}
                        </Box>
                      )}
                      <ResultTable result={m.result} onOpen={setOpenId} />
                      {(m.notes?.length > 0 || m.plan) && (
                        <Stack direction="row" spacing={0.75} flexWrap="wrap" useFlexGap sx={{ mt: 1.5 }}>
                          {m.plan && <Chip size="small" icon={<FilterIcon />} label={m.plan.intent?.replace(/_/g, " ")} />}
                          {m.notes?.map((n, j) => <Chip key={j} size="small" variant="outlined" label={n} sx={{ maxWidth: "100%", height: "auto", "& .MuiChip-label": { whiteSpace: "normal", py: 0.4 } }} />)}
                          {m.seconds !== undefined && <Chip size="small" variant="outlined" label={`${m.seconds}s`} />}
                        </Stack>
                      )}
                    </Paper>
                  )}
                </Box>
              </Stack>
            )))}
            {busy && (
              <Stack direction="row" spacing={1.5} alignItems="center">
                <BotAvatar />
                <Paper sx={{ px: 2, py: 0.75, borderRadius: "4px 18px 18px 18px" }}>
                  <Stack direction="row" spacing={1.5} alignItems="center">
                    <Typography variant="body2" color="text.secondary">Thinking locally{elapsed > 3 ? ` · ${elapsed}s` : ""}</Typography>
                    <Typography component="div"><Typing /></Typography>
                  </Stack>
                </Paper>
              </Stack>
            )}
            <div ref={end} />
          </Stack>
        )}
      </Box>

      <Paper sx={{ p: 0.75, pl: 2.25, display: "flex", alignItems: "center", gap: 1, borderRadius: 4,
        boxShadow: (t) => (t.palette.mode === "light" ? "0 8px 30px rgba(15,23,42,.08)" : "0 8px 30px rgba(0,0,0,.4)") }}>
        <InputBase fullWidth multiline maxRows={4} placeholder="Ask anything about your statements…" value={q} inputProps={{ maxLength: 1000 }}
          onChange={(e) => setQ(e.target.value)} sx={{ fontSize: 15, py: 0.75 }}
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(); } }} />
        {!empty && (
          <Tooltip title="Clear conversation">
            <IconButton onClick={() => setMessages([])} disabled={busy}><ClearIcon /></IconButton>
          </Tooltip>
        )}
        <IconButton onClick={() => ask()} disabled={busy || q.trim().length < 2} aria-label="send"
          sx={{ width: 42, height: 42, color: "#fff", background: BRAND.gradient, "&:hover": { filter: "brightness(1.08)", background: BRAND.gradient },
            "&.Mui-disabled": { background: (t) => t.palette.action.disabledBackground, color: (t) => t.palette.action.disabled } }}>
          <SendIcon />
        </IconButton>
      </Paper>
      <Typography variant="caption" color="text.secondary" sx={{ textAlign: "center", mt: 1 }}>
        Answers are generated on this machine. Check figures against the table shown with each answer.
      </Typography>
      <TransactionDrawer id={openId} onClose={() => setOpenId(null)} />
    </Box>
  );
}
