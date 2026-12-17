import { lazy, Suspense, useMemo } from "react";
import { Navigate, Outlet, Route, Routes } from "react-router-dom";
import { CssBaseline, ThemeProvider } from "@mui/material";
import { useSelector } from "react-redux";
import { makeTheme } from "./theme";
import Layout from "./components/Layout";
import { Loading } from "./components/common";
import ErrorBoundary from "./components/ErrorBoundary";
import Login from "./pages/Login";
const Cases = lazy(() => import("./pages/Cases"));
const Overview = lazy(() => import("./pages/Overview"));
const Upload = lazy(() => import("./pages/Upload"));
const Statements = lazy(() => import("./pages/Statements"));
const Persons = lazy(() => import("./pages/Persons"));
const Accounts = lazy(() => import("./pages/Accounts"));
const Transactions = lazy(() => import("./pages/Transactions"));
const AICategories = lazy(() => import("./pages/AICategories"));
const Insights = lazy(() => import("./pages/Insights"));
const Review = lazy(() => import("./pages/Review"));
const Assistant = lazy(() => import("./pages/Assistant"));
const CategoryManagement = lazy(() => import("./pages/CategoryManagement"));
const Reports = lazy(() => import("./pages/Reports"));
const AISettings = lazy(() => import("./pages/AISettings"));
const Users = lazy(() => import("./pages/Users"));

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
        <ErrorBoundary>
        <Suspense fallback={<Loading />}>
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
        </Suspense>
        </ErrorBoundary>
      )}
    </ThemeProvider>
  );
}
