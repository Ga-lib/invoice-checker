import { useCallback, useEffect, useRef, useState } from "react";

export type Role = "viewer" | "reviewer" | "admin";
export type Status =
  | "queued"
  | "reading"
  | "passed"
  | "needs_review"
  | "approved"
  | "rejected";
export type User = { id: number; email: string; name: string; role: Role; active: boolean };
export type Issue = { code: string; message: string };
export type Row = {
  id: number;
  status: Status;
  created_at: string;
  last_error: string | null;
  issues: Issue[];
  supplier: string | null;
  number: string | null;
  total: number | null;
  sample: boolean;
};
export type Line = {
  code: string | null;
  description: string | null;
  quantity: number | null;
  unit_price?: number | null;
  line_total?: number | null;
};
export type Paper = {
  number: string | null;
  supplier: string | null;
  po_number?: string | null;
  delivery_number?: string | null;
  date?: string | null;
  currency?: string | null;
  vat_rate?: number | null;
  subtotal?: number | null;
  freight?: number | null;
  vat?: number | null;
  total?: number | null;
  lines: Line[];
};
export type Kind = "order" | "delivery" | "invoice";
export type Check = {
  id: number;
  status: Status;
  issues: Issue[];
  created_at: string;
  last_error: string | null;
  run_after: string;
  sample: boolean;
  documents: Record<Kind, Paper | null>;
  events: { action: string; note: string; at: string; user: string | null }[];
};

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

export async function api<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const form = body instanceof FormData;
  let reply: Response;
  try {
    reply = await fetch(`/api${path}`, {
      method,
      headers: body && !form ? { "Content-Type": "application/json" } : undefined,
      // An empty POST still needs a length, or the server refuses it.
      body: form ? body : body ? JSON.stringify(body) : method === "GET" ? undefined : "",
    });
  } catch {
    throw new ApiError(0, "Cannot reach the server. Check your connection and try again.");
  }
  const data = await reply.json().catch(() => null);
  if (reply.status === 401 && path !== "/login") window.dispatchEvent(new Event("signed-out"));
  if (!reply.ok) {
    const detail = data?.detail;
    throw new ApiError(
      reply.status,
      typeof detail === "string"
        ? detail
        : detail
          ? "Check the form. A value is missing or too short."
          : "The server had a problem. Try again in a minute.",
    );
  }
  return data as T;
}

/** Load a path, and load it again every few seconds while `poll` says so. */
export function useApi<T>(path: string, poll?: (data: T) => boolean) {
  const [data, setData] = useState<T>();
  const [error, setError] = useState("");
  const latest = useRef(path);
  latest.current = path;

  const load = useCallback(async () => {
    try {
      const next = await api<T>(path);
      if (latest.current === path) {
        setData(next);
        setError("");
      }
    } catch (problem) {
      if (latest.current === path) setError((problem as Error).message);
    }
  }, [path]);

  useEffect(() => {
    void load();
  }, [load]);

  const again = data !== undefined && !!poll?.(data);
  useEffect(() => {
    if (!again) return;
    const timer = setInterval(() => {
      if (!document.hidden) void load();
    }, 4000);
    return () => clearInterval(timer);
  }, [again, load]);

  return { data, error, load };
}

export const money = (paisa: number | null | undefined) =>
  paisa == null
    ? null
    : (paisa / 100).toLocaleString("en-US", {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2,
      });

export const when = (time: string) =>
  new Date(time).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" });

export const STATUS: Record<Status, string> = {
  queued: "Waiting",
  reading: "Reading",
  passed: "Passed",
  needs_review: "Needs review",
  approved: "Approved",
  rejected: "Rejected",
};

export const PROBLEMS: Record<string, string> = {
  price_mismatch: "Wrong price",
  over_delivered: "More than delivered",
  over_ordered: "More than ordered",
  not_ordered: "Not ordered",
  wrong_total: "Wrong total",
  duplicate: "Repeated bill",
  vat_rate_mismatch: "Wrong VAT rate",
  freight: "Delivery charge",
  wrong_document: "Papers do not match",
  unreadable: "Could not be read",
  from_picture: "Read from a picture",
};
