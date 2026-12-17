import { useSelector } from "react-redux";

/**
 * What the signed-in user may do in the current workspace.
 * The server sends the permission list with each workspace at sign-in (and on every /auth/me refresh) and enforces
 * it on every request; the UI only uses it to show the menus, pages and buttons that will actually work.
 * FALLBACK mirrors backend/app/core/deps.py PERMISSIONS for sessions stored before the list was sent.
 */
const FALLBACK = {
  view: ["owner", "admin", "analyst", "reviewer", "viewer"],
  chat: ["owner", "admin", "analyst", "reviewer", "viewer"],
  upload: ["owner", "admin", "analyst"],
  review: ["owner", "admin", "analyst", "reviewer"],
  classify: ["owner", "admin", "analyst", "reviewer"],
  export: ["owner", "admin", "analyst"],
  manage_categories: ["owner", "admin", "analyst"],
  manage_cases: ["owner", "admin", "analyst"],
  view_all_cases: ["owner", "admin"],
  assign_cases: ["owner", "admin"],
  manage_settings: ["owner", "admin"],
  manage_prompts: ["owner", "admin"],
  manage_users: ["owner", "admin"],
  reveal_sensitive: ["owner", "admin"],
  delete_data: ["owner", "admin"],
};

export function permissionsOf(workspace) {
  if (!workspace) return new Set();
  if (workspace.permissions?.length) return new Set(workspace.permissions);
  return new Set(Object.entries(FALLBACK).filter(([, roles]) => roles.includes(workspace.role)).map(([p]) => p));
}

export function useWorkspace() {
  return useSelector((s) => s.auth.workspaces.find((w) => w.workspace_id === s.auth.workspaceId));
}

/** const can = useCan(); can("upload") */
export function useCan() {
  const perms = permissionsOf(useWorkspace());
  return (permission) => perms.has(permission);
}

export function useRole() {
  return useWorkspace()?.role;
}

export const ROLE_LABEL = { owner: "Owner", admin: "Admin", analyst: "Analyst", reviewer: "Reviewer", viewer: "Viewer" };
