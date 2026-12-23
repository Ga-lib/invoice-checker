import { FileDown, Search } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { api, money, type Row, STATUS, type Status, useApi, when } from "./api";
import { Badge, Loading, Problem } from "./Parts";

type Listing = { checks: Row[]; more: boolean; counts: Partial<Record<Status, number>> };
const FILTERS: Status[] = ["needs_review", "passed", "approved", "rejected"];

export function ListPage({
  canReview,
  markSamples,
}: {
  canReview: boolean;
  markSamples: boolean;
}) {
  const [search, setSearch] = useSearchParams();
  const status = search.get("status") ?? "";
  const find = search.get("find") ?? "";
  const [text, setText] = useState(find);
  const path = `/checks?${new URLSearchParams({ status, find })}`;
  const { data, error } = useApi<Listing>(path, ({ counts }) =>
    Boolean(counts.queued || counts.reading),
  );
  const [older, setOlder] = useState<Listing>();
  const [problem, setProblem] = useState("");
  useEffect(() => setOlder(undefined), [path]);

  // Search a moment after the last letter, not on every letter.
  useEffect(() => {
    if (text === find) return;
    const timer = setTimeout(() => {
      setSearch(
        (old) => {
          if (text) old.set("find", text);
          else old.delete("find");
          return old;
        },
        { replace: true },
      );
    }, 300);
    return () => clearTimeout(timer);
  }, [text, find, setSearch]);

  const link = (name: string) => {
    const query = new URLSearchParams({ ...(name && { status: name }), ...(find && { find }) });
    return `/invoices?${query}`;
  };
  const newest = new Set(data?.checks.map((row) => row.id));
  const rows = [
    ...(data?.checks ?? []),
    ...(older?.checks.filter((row) => !newest.has(row.id)) ?? []),
  ];
  const total = Object.values(data?.counts ?? {}).reduce((sum, n) => sum + n, 0);

  async function loadOlder() {
    try {
      const next = await api<Listing>(`${path}&before=${rows.at(-1)!.id}`);
      setOlder((old) => ({ ...next, checks: [...(old?.checks ?? []), ...next.checks] }));
      setProblem("");
    } catch (failure) {
      setProblem((failure as Error).message);
    }
  }

  return (
    <>
      <div className="heading">
        <h1>Bills</h1>
        <label className="search">
          <Search size={20} aria-hidden />
          <span className="hidden">Find a supplier or number</span>
          <input
            type="search"
            value={text}
            maxLength={100}
            placeholder="Supplier or number"
            onChange={(event) => setText(event.target.value)}
          />
        </label>
      </div>
      <nav className="filters" aria-label="Filter">
        {["", ...FILTERS].map((name) => (
          <Link key={name} to={link(name)} aria-current={status === name ? "page" : undefined}>
            {name ? STATUS[name as Status] : "All"}{" "}
            <b>{name ? (data?.counts[name as Status] ?? 0) : total}</b>
          </Link>
        ))}
      </nav>
      {rows.length > 0 && (
        <a
          className="button plain export"
          href={`/api/checks.csv?${new URLSearchParams({ status, find })}`}
          download="bills.csv"
        >
          <FileDown size={18} aria-hidden /> Download this list for Excel
        </a>
      )}
      <Problem>{error || problem}</Problem>
      {!data && !error && <Loading />}
      {data && rows.length === 0 && (
        <div className="tile empty">
          <h2>{find ? `Nothing found for “${find}”` : "No bills here"}</h2>
          {find ? (
            <button className="plain" onClick={() => setText("")}>
              Clear the search
            </button>
          ) : (
            canReview && (
              <Link className="button" to="/new">
                Check a bill
              </Link>
            )
          )}
        </div>
      )}
      {rows.length > 0 && (
        <ul className="rows">
          {rows.map((row) => (
            <li key={row.id}>
              <Link to={`/invoices/${row.id}`}>
                <span className="who">
                  <b>{row.supplier ?? `Bill ${row.id}`}</b>
                  <span>
                    {row.number ?? when(row.created_at)}
                    {markSamples && row.sample && " (sample)"}
                  </span>
                </span>
                <Badge status={row.status} />
                <span className="why">
                  {row.issues[0]?.message ?? row.last_error}
                  {row.issues.length > 1 && `, and ${row.issues.length - 1} more`}
                </span>
                <span className="amount">{money(row.total)}</span>
              </Link>
            </li>
          ))}
        </ul>
      )}
      {(older ?? data)?.more && (
        <button className="plain more" onClick={loadOlder}>
          Show older bills
        </button>
      )}
    </>
  );
}
