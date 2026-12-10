/** Resolve readable addresses for the browser while keeping its API cache and event subscriptions keyed by record. */

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useContext, useEffect, type ReactNode } from "react";
import { Outlet, useLocation, useNavigate, useParams } from "react-router";
import { api } from "@/general/frontend/backend_api/client";
import type { AddressIdentity } from "@/general/frontend/backend_api/types";

import { Page } from "@/general/frontend/ui/layout/Page";
import { Loading } from "@/general/frontend/ui/layout/States";

type Records = Readonly<Partial<Record<string, AddressIdentity>>>;
const EMPTY: Records = {};
const AddressContext = createContext<Records>(EMPTY);
const AddressPendingContext = createContext(false);
const QUERY_RESOURCES = ["persona", "committee", "improvement", "starting"] as const;

/** Decode one segment without turning malformed pasted URLs into a render error. */
function decode(part: string): string {
  try {
    return decodeURIComponent(part);
  } catch {
    return part;
  }
}

/** Identify only the path segments representing records. Other path and query text belongs to the screen. */
function resourceAt(parts: string[]): [string, number] | undefined {
  if (parts[4] === "new" || !parts[4]) return undefined;
  if (parts[3] === "personas") {
    if (parts[4] === "committees") return parts[5] && parts[5] !== "new" ? ["committee", 5] : undefined;
    return ["persona", 4];
  }
  if (parts[3] === "scorecards") return ["card", 4];
  if (parts[3] === "scores") return ["run", 4];
  // `/improve/optimize/...` is an old address that redirects (improvements/frontend/screens.ts).
  if (parts[3] === "improve") return parts[4] === "optimize" ? undefined : ["improvement", 4];
  return undefined;
}

/** Canonicalize links after resolving a member's records. Failed lookups remain with the screen's existing error UI. */
export function BrowserAddresses({ children }: { children: ReactNode }) {
  const location = useLocation();
  const navigate = useNavigate();
  const cache = useQueryClient();
  const parts = location.pathname.split("/").map(decode);
  const root = parts[1] === "p" ? "project" : parts[1] === "w" ? "workspace" : undefined;
  const value = parts[2] ?? "";
  const pathChild = root === "project" ? resourceAt(parts) : undefined;
  // Only known resource filters are sent to the lookup, never arbitrary search text.
  const search = new URLSearchParams(location.search);
  const requested = new URLSearchParams();
  if (root === "project") {
    for (const key of QUERY_RESOURCES) {
      const input = search.get(key);
      if (input) requested.set(key, input);
    }
    if (pathChild) requested.set(pathChild[0], parts[pathChild[1]] ?? "");
  }

  const resolution = useQuery({
    queryKey: ["browser-address", root, value, requested.toString()],
    // Seed both spellings of the query before replacing history, so navigation stays on this cache entry.
    queryFn: async (): Promise<Records> => {
      if (root === "workspace") return { workspace: await api.workspaceAddress(value) };
      const address = await api.projectAddress(value, requested);
      return { project: address.project, ...address.resources };
    },
    enabled: root !== undefined && value !== "",
    retry: false,
  });
  // Only authorized server replies can change an address or its cache identity.
  const records = resolution.data ?? EMPTY;
  const canonicalParts = location.pathname.split("/");
  const rootRecord = root && records[root];
  const childRecord = pathChild && records[pathChild[0]];
  if (rootRecord) canonicalParts[2] = rootRecord.segment;
  if (pathChild && childRecord) canonicalParts[pathChild[1]] = childRecord.segment;

  for (const key of QUERY_RESOURCES) {
    const entry = records[key];
    if (key !== pathChild?.[0] && search.has(key) && entry && search.get(key) !== entry.segment) {
      search.set(key, entry.segment);
    }
  }
  // Preserve unrelated query text and the original fragment on history replacement.
  const canonicalPath = canonicalParts.join("/");
  const originalSearch = new URLSearchParams(location.search).toString();
  const nextSearch =
    search.toString() === originalSearch ? location.search : search.toString() ? "?" + search.toString() : "";
  // The canonical address has a separate query key once its old values are replaced.
  const resolvedRequest = new URLSearchParams(requested);
  for (const [key, result] of Object.entries(records)) {
    if (result && resolvedRequest.has(key)) resolvedRequest.set(key, result.segment);
  }
  // Save the equivalent canonical request before replacing the legacy URL.
  const nextValue = root ? (records[root]?.segment ?? value) : value;
  const nextQuery = resolvedRequest.toString();
  const data = resolution.data;

  useEffect(() => {
    if (!data || (canonicalPath === location.pathname && nextSearch === location.search)) return;
    cache.setQueryData(["browser-address", root, nextValue, nextQuery], data);
    void navigate(
      { pathname: canonicalPath, search: nextSearch, hash: location.hash },
      { replace: true, state: location.state as unknown },
    );
  }, [cache, canonicalPath, data, location, navigate, nextQuery, nextSearch, nextValue, root]);

  const pending = root !== undefined && value !== "" && resolution.isPending && !value.includes("_");
  return (
    <AddressContext.Provider value={records}>
      <AddressPendingContext.Provider value={pending}>{children}</AddressPendingContext.Provider>
    </AddressContext.Provider>
  );
}

/** Wait for readable URLs in the main column, so navigation stays mounted and usable. */
export function AddressOutlet() {
  const pending = useContext(AddressPendingContext);
  return pending ? (
    <Page>
      <Loading compact label="Opening the page" />
    </Page>
  ) : (
    <Outlet />
  );
}

/** Route parameters as internal IDs for existing queries and mutations. */
export function useAddressParams() {
  const params = useParams();
  const records = useContext(AddressContext);
  const resolved = { ...params };
  for (const key of Object.keys(params)) resolved[key] = records[key]?.id ?? params[key];
  return resolved;
}

/** A query-filter selection as an internal ID for matching returned rows. */
export function useAddressSelection(key: string, value: string | null): string | null {
  const records = useContext(AddressContext);
  return value && records[key]?.segment === value ? records[key].id : value;
}

/** The canonical path component, for links within the current project. */
export function useAddressSegment(key: string, fallback: string): string {
  return useContext(AddressContext)[key]?.segment ?? fallback;
}
