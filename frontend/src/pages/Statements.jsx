import { useEffect, useState } from "react";
import PageIcon from "@mui/icons-material/DescriptionRounded";
import FileIcon from "@mui/icons-material/InsertDriveFileOutlined";
import DashIcon from "@mui/icons-material/SpaceDashboardOutlined";
import ListIcon from "@mui/icons-material/ReceiptLongOutlined";
import ArrowIcon from "@mui/icons-material/EastRounded";
import { Box, IconButton, Paper, Stack, Table, TableBody, TableCell, TableHead, TablePagination, TableRow, Tooltip, Typography } from "@mui/material";
import { useDispatch, useSelector } from "react-redux";
import { useNavigate } from "react-router-dom";
import { BankFilter } from "../components/ScopeBar";
import { BankCell, TableCard } from "../components/bits";
import { EmptyState, ErrorAlert, Loading, PageHeader, StatusChip, useApi } from "../components/common";
import { setScope } from "../store";
import { date, money, num } from "../utils/format";

export default function Statements() {
  const scope = useSelector((s) => s.scope);
  const [page, setPage] = useState(0);
  const [pageSize, setPageSize] = useState(25);
  const { data, error, loading } = useApi("/statements", { page: page + 1, page_size: pageSize,
    bank_id: scope.bank_id || undefined, account_id: scope.account_id || undefined });
  const dispatch = useDispatch();
  const navigate = useNavigate();
  useEffect(() => setPage(0), [scope.bank_id, scope.account_id]);
  const open = (st, to) => {
    dispatch(setScope({ view: "statement", person_id: "", category_id: "", account_id: st.account_id, statement_id: st.statement_id }));
    navigate(to);
  };

  return (
    <>
      <PageHeader icon={<PageIcon />} title="Bank statements" subtitle="One row per statement period found in your uploaded files, with the balances printed on it." />
      <Paper sx={{ p: { xs: 1.5, md: 2 }, mb: 2.5 }}><BankFilter /></Paper>
      <ErrorAlert error={error} />
      <TableCard title="Statements" count={`${num(data?.total || 0)} found`}
        footer={data?.total > 0 && (
          <TablePagination component="div" count={data.total} page={page} rowsPerPage={pageSize} rowsPerPageOptions={[25, 50, 100]}
            onPageChange={(_e, p) => setPage(p)} onRowsPerPageChange={(e) => { setPageSize(+e.target.value); setPage(0); }} />
        )}>
        {loading && !data ? <Loading /> : data?.total === 0 ? <Box sx={{ p: 2 }}><EmptyState title="No statements">Upload files to create statements.</EmptyState></Box> : (
          <Table size="small" sx={{ minWidth: 960 }}>
            <TableHead>
              <TableRow>
                <TableCell>Account</TableCell><TableCell>Source file</TableCell><TableCell>Period</TableCell>
                <TableCell align="right">Opening → closing balance</TableCell><TableCell align="right">Transactions</TableCell>
                <TableCell>Balance check</TableCell><TableCell align="right">Open</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {(data?.items || []).map((s) => (
                <TableRow key={s.statement_id} hover>
                  <TableCell><BankCell bank={s.bank_name} last4={s.account_last4} sub={s.currency} /></TableCell>
                  <TableCell sx={{ maxWidth: 260 }}>
                    <Stack direction="row" spacing={1} alignItems="center" sx={{ minWidth: 0 }}>
                      <FileIcon fontSize="small" sx={{ color: "text.disabled" }} />
                      <Box sx={{ minWidth: 0 }}>
                        <Typography variant="body2" fontWeight={600} noWrap title={s.file_name}>{s.file_name}</Typography>
                        {s.segment_label && <Typography variant="caption" color="text.secondary" noWrap component="div">{s.segment_label}</Typography>}
                      </Box>
                    </Stack>
                  </TableCell>
                  <TableCell sx={{ whiteSpace: "nowrap" }}>
                    <Typography variant="body2" fontWeight={600}>{date(s.start_date)}</Typography>
                    <Typography variant="caption" color="text.secondary">to {date(s.end_date)}</Typography>
                  </TableCell>
                  <TableCell align="right" sx={{ whiteSpace: "nowrap", fontVariantNumeric: "tabular-nums" }}>
                    <Stack direction="row" spacing={0.75} alignItems="center" justifyContent="flex-end">
                      <Typography variant="body2" color="text.secondary">{money(s.opening_balance, s.currency)}</Typography>
                      <ArrowIcon sx={{ fontSize: 14, color: "text.disabled" }} />
                      <Typography variant="body2" fontWeight={700}>{money(s.closing_balance, s.currency)}</Typography>
                    </Stack>
                  </TableCell>
                  <TableCell align="right" sx={{ whiteSpace: "nowrap" }}>
                    <Typography variant="body2" fontWeight={700}>{num(s.total_transactions)}</Typography>
                    <Typography variant="caption" color="text.secondary">
                      {num(s.new_transactions)} new{s.duplicate_transactions ? ` · ${num(s.duplicate_transactions)} overlap` : ""}
                    </Typography>
                  </TableCell>
                  <TableCell>
                    <Stack spacing={0.5} alignItems="flex-start">
                      <StatusChip value={s.reconciliation_status} />
                      {s.processing_status !== "finalized" && <StatusChip value={s.processing_status} />}
                    </Stack>
                  </TableCell>
                  <TableCell align="right" sx={{ whiteSpace: "nowrap" }}>
                    <Tooltip title="Dashboard for this statement"><IconButton size="small" onClick={() => open(s, "/")}><DashIcon fontSize="small" /></IconButton></Tooltip>
                    <Tooltip title="Transactions in this statement"><IconButton size="small" onClick={() => open(s, "/transactions")}><ListIcon fontSize="small" /></IconButton></Tooltip>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </TableCard>
    </>
  );
}
