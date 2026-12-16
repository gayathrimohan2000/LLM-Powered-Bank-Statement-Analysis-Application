import { useState } from "react";
import PageIcon from "@mui/icons-material/SummarizeRounded";
import { Alert, Box, Button, Card, CardContent, Grid2 as Grid, Paper, Stack, ToggleButton, ToggleButtonGroup, Typography } from "@mui/material";
import { alpha } from "@mui/material/styles";
import TxnIcon from "@mui/icons-material/ReceiptLongRounded";
import MonthIcon from "@mui/icons-material/CalendarMonthRounded";
import CatIcon from "@mui/icons-material/DonutSmallRounded";
import FlowIcon from "@mui/icons-material/SwapVertRounded";
import AllIcon from "@mui/icons-material/LibraryBooksRounded";
import DownloadIcon from "@mui/icons-material/Download";
import { useSelector } from "react-redux";
import { download, errorText } from "../api/client";
import ScopeBar from "../components/ScopeBar";
import { PageHeader } from "../components/common";
import { scopeParams } from "../store";

const REPORTS = [
  ["transactions", "Transaction report", "Every matching transaction with category, merchant, confidence and source.", TxnIcon, "#4f46e5"],
  ["monthly_summary", "Monthly summary", "Credits, debits, income, expenses and net flow per month and currency.", MonthIcon, "#0ea5e9"],
  ["category_summary", "Category report", "Totals per category and subcategory, per currency.", CatIcon, "#ec4899"],
  ["income_expense", "Income & expense report", "Identified income and expenses, excluding own-account transfers.", FlowIcon, "#059669"],
  ["consolidated", "Consolidated report", "Income & expense, monthly, category and full transaction tables in one file.", AllIcon, "#d97706"],
];
const FORMATS = [["xlsx", "Excel"], ["csv", "CSV"], ["json", "JSON"], ["pdf", "PDF"]];

export default function Reports() {
  const scope = useSelector((s) => s.scope);
  const [format, setFormat] = useState("xlsx");
  const [busy, setBusy] = useState(null);
  const [error, setError] = useState(null);
  const run = async (type) => {
    setBusy(type);
    setError(null);
    try {
      await download("/reports/export", { report_type: type, format, ...scopeParams(scope) });
    } catch (e) {
      // Blob error bodies need decoding to show the server's message.
      let text = errorText(e);
      if (e?.response?.data instanceof Blob) {
        try { text = JSON.parse(await e.response.data.text()).detail || text; } catch { /* keep text */ }
      }
      setError(text);
    } finally {
      setBusy(null);
    }
  };
  return (
    <>
      <PageHeader icon={<PageIcon />} title="Reports" subtitle="Exports include all records matching the filters, not just one page" />
      <ScopeBar />
      <Paper sx={{ p: 2, mb: 2.5 }}>
        <Stack direction={{ xs: "column", md: "row" }} spacing={2} alignItems={{ md: "center" }}>
          <Typography variant="body2" fontWeight={700}>File format</Typography>
          <ToggleButtonGroup size="small" exclusive value={format} onChange={(_e, v) => v && setFormat(v)}>
            {FORMATS.map(([v, l]) => <ToggleButton key={v} value={v} sx={{ px: 2 }}>{l}</ToggleButton>)}
          </ToggleButtonGroup>
          <Typography variant="caption" color="text.secondary" sx={{ ml: { md: "auto" }, maxWidth: 560 }}>
            Reports follow the bank, account, dates and filters above. Money is reported per currency and never summed across currencies.
            Every export is recorded in the audit log.
          </Typography>
        </Stack>
      </Paper>
      {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
      <Grid container spacing={2}>
        {REPORTS.map(([type, title, desc, Icon, tint]) => (
          <Grid key={type} size={{ xs: 12, sm: 6, lg: 4 }}>
            <Card sx={{ height: "100%" }}>
              <CardContent sx={{ p: 2.5, display: "flex", flexDirection: "column", height: "100%" }}>
                <Box sx={{ width: 42, height: 42, borderRadius: 3, display: "grid", placeItems: "center", color: tint, bgcolor: alpha(tint, 0.12), mb: 1.5 }}>
                  <Icon />
                </Box>
                <Typography fontWeight={700} fontSize={16}>{title}</Typography>
                <Typography variant="body2" color="text.secondary" sx={{ mb: 2, mt: 0.5, flex: 1 }}>{desc}</Typography>
                <Button variant={type === "consolidated" ? "contained" : "outlined"} startIcon={<DownloadIcon />} disabled={!!busy} onClick={() => run(type)}
                  sx={{ alignSelf: "flex-start" }}>
                  {busy === type ? "Preparing…" : `Download ${FORMATS.find((f) => f[0] === format)[1]}`}
                </Button>
              </CardContent>
            </Card>
          </Grid>
        ))}
      </Grid>
    </>
  );
}
