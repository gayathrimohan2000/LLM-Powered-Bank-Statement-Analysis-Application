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
    clearUploads(state) {
      state.uploads = [];
    },
  },
});

export const { loggedIn, switchWorkspace, logout } = authSlice.actions;
export const { setScope, resetScope } = scopeSlice.actions;
export const { toggleSidebar, toggleMode, addUploads, clearUploads, dataChanged } = uiSlice.actions;

export const store = configureStore({
  reducer: { auth: authSlice.reducer, scope: scopeSlice.reducer, ui: uiSlice.reducer },
});

// Token lives in sessionStorage (cleared when the browser tab closes).
store.subscribe(() => {
  const { auth } = store.getState();
  if (auth.token) sessionStorage.setItem("bsa-auth", JSON.stringify(auth));
  else sessionStorage.removeItem("bsa-auth");
});

bindStore(store, logout);

export function scopeParams(scope) {
  const { view, ...rest } = scope;
  return Object.fromEntries(Object.entries(rest).filter(([, v]) => v));
}
