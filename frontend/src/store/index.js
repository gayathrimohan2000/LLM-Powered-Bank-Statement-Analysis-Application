import { configureStore, createSlice } from "@reduxjs/toolkit";
import { bindStore } from "../api/client";

const saved = JSON.parse(sessionStorage.getItem("bsa-auth") || "null");

const authSlice = createSlice({
  name: "auth",
  initialState: saved || { token: null, user: null, workspaces: [], workspaceId: null },
  reducers: {
    loggedIn(state, { payload }) {
      state.token = payload.access_token;
      state.user = payload.user;
      state.workspaces = payload.workspaces;
      if (!payload.workspaces.find((w) => w.workspace_id === state.workspaceId)) {
        state.workspaceId = payload.workspaces[0]?.workspace_id || null;
      }
    },
    switchWorkspace(state, { payload }) {
      state.workspaceId = payload;
    },
    logout() {
      return { token: null, user: null, workspaces: [], workspaceId: null };
    },
  },
});

/** Dashboard scope shared by Overview, AI Categories, Transactions, Insights and Reports. */
const emptyScope = { view: "consolidated", person_id: "", bank_id: "", account_id: "", statement_id: "", category_id: "",
  date_from: "", date_to: "", currency: "" };
const scopeSlice = createSlice({
  name: "scope",
  initialState: emptyScope,
  reducers: {
    setScope(state, { payload }) {
      return { ...state, ...payload };
    },
    resetScope() {
      return emptyScope;
    },
  },
  // filters name people/accounts/statements of one case: start clean in every case
  extraReducers: (b) => {
    b.addMatcher((a) => a.type === "case/openCase" || a.type === "case/closeCase", () => emptyScope);
  },
});

const uiSlice = createSlice({
  name: "ui",
  initialState: { sidebarOpen: true, mode: localStorage.getItem("bsa-mode") || "light", uploads: [], dataVersion: 0, activeJobs: 0 },
  reducers: {
    dataChanged(state, { payload }) {
      if (payload.changed) state.dataVersion += 1;
      state.activeJobs = payload.activeJobs;
    },
    toggleSidebar(state) {
      state.sidebarOpen = !state.sidebarOpen;
    },
    toggleMode(state) {
      state.mode = state.mode === "light" ? "dark" : "light";
      localStorage.setItem("bsa-mode", state.mode);
    },
    addUploads(state, { payload }) {
      state.uploads = [...payload, ...state.uploads].slice(0, 100);
    },
    removeUpload(state, { payload }) {
      state.uploads = state.uploads.filter((id) => id !== payload);
    },
    clearUploads(state) {
      state.uploads = [];
    },
  },
  extraReducers: (b) => {
    b.addMatcher((a) => a.type === "case/openCase" || a.type === "case/closeCase", (state) => {
      state.uploads = [];
      state.activeJobs = 0;
    });
  },
});

/** The open case. Every case-scoped request carries it as X-Case-ID; the backend restricts all data to it. */
const savedCase = JSON.parse(sessionStorage.getItem("bsa-case") || "null");
const caseSlice = createSlice({
  name: "case",
  initialState: savedCase || { caseId: null, info: null },
  reducers: {
    openCase(_state, { payload }) {
      return { caseId: payload.case_id, info: { case_number: payload.case_number, name: payload.name, status: payload.status } };
    },
    caseInfo(state, { payload }) {
      if (state.caseId === payload.case_id) state.info = { case_number: payload.case_number, name: payload.name, status: payload.status };
    },
    closeCase() {
      return { caseId: null, info: null };
    },
  },
  extraReducers: (b) => {
    b.addCase(authSlice.actions.logout, () => ({ caseId: null, info: null }));
    b.addCase(authSlice.actions.switchWorkspace, () => ({ caseId: null, info: null }));
  },
});

export const { loggedIn, switchWorkspace, logout } = authSlice.actions;
export const { openCase, caseInfo, closeCase } = caseSlice.actions;
export const { setScope, resetScope } = scopeSlice.actions;
export const { toggleSidebar, toggleMode, addUploads, clearUploads, removeUpload, dataChanged } = uiSlice.actions;

export const store = configureStore({
  reducer: { auth: authSlice.reducer, case: caseSlice.reducer, scope: scopeSlice.reducer, ui: uiSlice.reducer },
});

// Token lives in sessionStorage (cleared when the browser tab closes).
store.subscribe(() => {
  const { auth, case: c } = store.getState();
  if (auth.token) sessionStorage.setItem("bsa-auth", JSON.stringify(auth));
  else sessionStorage.removeItem("bsa-auth");
  if (c.caseId) sessionStorage.setItem("bsa-case", JSON.stringify(c));
  else sessionStorage.removeItem("bsa-case");
});

bindStore(store, logout, closeCase);

export function scopeParams(scope) {
  const { view, ...rest } = scope;
  return Object.fromEntries(Object.entries(rest).filter(([, v]) => v));
}
