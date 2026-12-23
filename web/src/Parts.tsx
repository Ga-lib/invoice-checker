import { Ban, Check, CircleAlert, Hourglass, ScanText, ThumbsUp } from "lucide-react";
import { STATUS, type Status } from "./api";

const ICONS = {
  queued: Hourglass,
  reading: ScanText,
  passed: Check,
  needs_review: CircleAlert,
  approved: ThumbsUp,
  rejected: Ban,
};

export function Badge({ status }: { status: Status }) {
  const Icon = ICONS[status];
  return (
    <span className={`badge ${status}`}>
      <Icon size={16} strokeWidth={2.5} aria-hidden />
      {STATUS[status]}
    </span>
  );
}

export function Problem({ children }: { children: string }) {
  return children ? (
    <p className="problem" role="alert">
      {children}
    </p>
  ) : null;
}

export function Loading() {
  return (
    <div className="bento" role="status" aria-label="Loading">
      <div className="tile ghost wide" />
      <div className="tile ghost" />
      <div className="tile ghost" />
      <div className="tile ghost wide" />
    </div>
  );
}
