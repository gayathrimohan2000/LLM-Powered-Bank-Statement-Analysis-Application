import axios from "axios";

const api = axios.create({ baseURL: "/api", timeout: 900000 });

let getState = () => ({});
let onUnauthorized = () => {};
let onCaseGone = () => {};

export function bindStore(store, logoutAction, closeCaseAction) {
  getState = store.getState;
  onUnauthorized = () => store.dispatch(logoutAction());
  onCaseGone = () => store.dispatch(closeCaseAction());
}

api.interceptors.request.use((config) => {
  const { auth } = getState();
  if (auth?.token) config.headers.Authorization = `Bearer ${auth.token}`;
  if (auth?.workspaceId) config.headers["X-Workspace-ID"] = auth.workspaceId;
  const caseId = getState().case?.caseId;
  if (caseId && !config.headers["X-Case-ID"]) config.headers["X-Case-ID"] = caseId;
  return config;
});

api.interceptors.response.use(
  (r) => r,
  (error) => {
    if (error.response?.status === 401) onUnauthorized();
    // the open case was deleted (or belongs to another workspace): leave it, the router sends the user to Cases
    else if (error.response?.status === 404 && error.response?.data?.detail === "Case not found"
      && error.config?.headers?.["X-Case-ID"] && !/^\/?cases/.test(error.config?.url || "")) onCaseGone();
    return Promise.reject(error);
  },
);

export function errorText(err) {
  const d = err?.response?.data;
  if (!d) return err?.message || "Request failed";
  if (typeof d.detail === "string") return d.errors ? `${d.detail}: ${d.errors.map((e) => `${(e.loc || []).slice(-1)[0]} ${e.msg}`).join("; ")}` : d.detail;
  return JSON.stringify(d.detail || d);
}

/** Drop empty values so they are not sent as query params. */
export function clean(params) {
  return Object.fromEntries(Object.entries(params || {}).filter(([, v]) => v !== "" && v !== null && v !== undefined && v !== false));
}

export async function download(url, params) {
  const r = await api.get(url, { params: clean(params), responseType: "blob" });
  const name = /filename="([^"]+)"/.exec(r.headers["content-disposition"] || "")?.[1] || "export";
  const href = URL.createObjectURL(r.data);
  const a = document.createElement("a");
  a.href = href;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(href), 2000);
}

export default api;
