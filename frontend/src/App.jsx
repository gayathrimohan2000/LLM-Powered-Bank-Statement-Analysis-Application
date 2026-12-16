import { useMemo } from "react";
import { Navigate, Outlet, Route, Routes } from "react-router-dom";
import { CssBaseline, ThemeProvider } from "@mui/material";
import { useSelector } from "react-redux";
import { makeTheme } from "./theme";
import Layout from "./components/Layout";
import Login from "./pages/Login";
import Cases from "./pages/Cases";
import Overview from "./pages/Overview";
import Upload from "./pages/Upload";
import Statements from "./pages/Statements";
import Persons from "./pages/Persons";
import Accounts from "./pages/Accounts";
import Transactions from "./pages/Transactions";
import AICategories from "./pages/AICategories";
import Insights from "./pages/Insights";
import Review from "./pages/Review";
import Assistant from "./pages/Assistant";
import CategoryManagement from "./pages/CategoryManagement";
import Reports from "./pages/Reports";
import AISettings from "./pages/AISettings";
import Users from "./pages/Users";

/** Case pages need an open case: every request they make is scoped to it (X-Case-ID). */
function RequireCase() {
  const caseId = useSelector((s) => s.case.caseId);
  return caseId ? <Outlet /> : <Navigate to="/" replace />;
}

export default function App() {
  const mode = useSelector((s) => s.ui.mode);
  const token = useSelector((s) => s.auth.token);
  const theme = useMemo(() => makeTheme(mode), [mode]);
  return (
    <ThemeProvider theme={theme}>
      <CssBaseline />
      {!token ? (
        <Routes><Route path="*" element={<Login />} /></Routes>
      ) : (
        <Routes>
          <Route element={<Layout />}>
            <Route index element={<Cases />} />
            <Route element={<RequireCase />}>
              <Route path="dashboard" element={<Overview />} />
              <Route path="upload" element={<Upload />} />
              <Route path="statements" element={<Statements />} />
              <Route path="persons" element={<Persons />} />
              <Route path="accounts" element={<Accounts />} />
              <Route path="transactions" element={<Transactions />} />
              <Route path="categories" element={<AICategories />} />
              <Route path="insights" element={<Insights />} />
              <Route path="review" element={<Review />} />
              <Route path="assistant" element={<Assistant />} />
              <Route path="reports" element={<Reports />} />
            </Route>
            <Route path="category-management" element={<CategoryManagement />} />
            <Route path="settings" element={<AISettings />} />
            <Route path="users" element={<Users />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      )}
    </ThemeProvider>
  );
}
