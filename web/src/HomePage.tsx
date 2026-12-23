import { ArrowUpRight } from "lucide-react";
import { Link } from "react-router";
import { money, PROBLEMS, type Row, type Status, useApi } from "./api";
import { Loading, Problem } from "./Parts";

type Overview = {
  status: Partial<Record<Status, { n: number; total: number }>>;
  problems: { code: string; n: number }[];
  suppliers: { name: string; cleared: number; stopped: number }[];
};
type Stats = {
  invoices: number;
  average_ms: number | null;
  cost_per_invoice: number | null;
};
const PARTS: [Status[], string, string][] = [
  [["passed", "approved"], "Cleared", "good"],
  [["needs_review", "rejected"], "Stopped", "bad"],
  [["queued", "reading"], "In progress", "waiting"],
];

/** 1234567 paisa to "12,346". The first screen does not need the paisa. */
const taka = (paisa: number) => Math.round(paisa / 100).toLocaleString("en-US");

export function HomePage({ canReview }: { canReview: boolean }) {
  const { data, error } = useApi<Overview>("/overview", ({ status }) =>
    Boolean(status.queued || status.reading),
  );
  const { data: review } = useApi<{ checks: Row[] }>("/checks?status=needs_review");
  const { data: stats } = useApi<Stats>("/stats");
  if (!data) return error ? <Problem>{error}</Problem> : <Loading />;

  const add = (names: Status[], key: "n" | "total") =>
    names.reduce((sum, name) => sum + (data.status[name]?.[key] ?? 0), 0);
  const waiting = data.status.needs_review ?? { n: 0, total: 0 };
  const cleared = add(["passed", "approved"], "total");
  const all = PARTS.reduce((sum, [names]) => sum + add(names, "n"), 0);
  const mostProblems = Math.max(1, ...data.problems.map((row) => row.n));
  const mostMoney = Math.max(1, ...data.suppliers.map((row) => row.cleared + row.stopped));

  if (all === 0)
    return (
      <div className="tile empty">
        <h1>No bills yet</h1>
        <p>Add an order, a delivery note and a bill. The result appears here.</p>
        {canReview && (
          <Link className="button" to="/new">
            Check the first bill
          </Link>
        )}
      </div>
    );

  return (
    <>
      <h1 className="hidden">Overview</h1>
      <Problem>{error}</Problem>
      <div className="bento">
        <section className={`tile waiting-tile ${waiting.n ? "" : "calm"}`}>
          <h2>{waiting.n === 1 ? "bill needs you" : "bills need you"}</h2>
          <p className="figure">{waiting.n}</p>
          <ul>
            {review?.checks.slice(0, 3).map((row) => (
              <li key={row.id}>
                <Link to={`/invoices/${row.id}`}>
                  <span>
                    <b>{row.supplier ?? `Bill ${row.id}`}</b>
                    <span>{row.issues[0]?.message}</span>
                  </span>
                  <ArrowUpRight aria-hidden />
                </Link>
              </li>
            ))}
          </ul>
          {waiting.n > 3 && (
            <Link className="button plain" to="/invoices?status=needs_review">
              See all {waiting.n}
            </Link>
          )}
        </section>

        <section className="tile money-stopped">
          <h2>Held back until you decide</h2>
          <p className="figure">
            <small>BDT</small> {taka(waiting.total)}
          </p>
        </section>
        <section className="tile money-cleared">
          <h2>Cleared to pay</h2>
          <p className="figure">
            <small>BDT</small> {taka(cleared)}
          </p>
        </section>

        <section className="tile share">
          <h2>{all} bills checked</h2>
          <div className="stack" aria-hidden="true">
            {PARTS.map(([names, label, tone]) => {
              const n = add(names, "n");
              return n > 0 && <i key={label} className={tone} style={{ flexGrow: n }} />;
            })}
          </div>
          <dl>
            {PARTS.map(([names, label, tone]) => (
              <div key={label}>
                <dt>
                  <i className={tone} />
                  {label}
                </dt>
                <dd>{add(names, "n")}</dd>
              </div>
            ))}
          </dl>
        </section>

        <section className="tile problems">
          <h2>What was wrong</h2>
          {data.problems.length === 0 && <p>Nothing so far.</p>}
          <table>
            <thead className="hidden">
              <tr>
                <th>Problem</th>
                <th>Bills</th>
              </tr>
            </thead>
            <tbody>
              {data.problems.map(({ code, n }) => (
                <tr key={code}>
                  <th>{PROBLEMS[code] ?? code}</th>
                  <td>
                    <i className="bad" style={{ width: `${(n / mostProblems) * 82}%` }} />
                    {n}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>

        <section className="tile suppliers">
          <div className="with-legend">
            <h2>Money by supplier</h2>
            <p>
              <i className="good" /> Cleared <i className="bad" /> Stopped
            </p>
          </div>
          <table>
            <thead className="hidden">
              <tr>
                <th>Supplier</th>
                <th>Cleared and stopped, BDT</th>
              </tr>
            </thead>
            <tbody>
              {data.suppliers.map(({ name, cleared, stopped }) => (
                <tr key={name}>
                  <th>{name}</th>
                  <td tabIndex={0}>
                    <span className="bars" aria-hidden="true">
                      {cleared > 0 && (
                        <i className="good" style={{ width: `${(cleared / mostMoney) * 100}%` }} />
                      )}
                      {stopped > 0 && (
                        <i className="bad" style={{ width: `${(stopped / mostMoney) * 100}%` }} />
                      )}
                    </span>
                    <span className="tooltip">
                      Cleared {money(cleared)}, stopped {money(stopped)}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>

        <section className="tile speed">
          <h2>AI reading</h2>
          {stats?.invoices ? (
            <dl>
              <div>
                <dt>Average time for a bill</dt>
                <dd>{((stats.average_ms ?? 0) / 1000).toFixed(1)} s</dd>
              </div>
              <div>
                <dt>Paid-plan price for 1,000 bills</dt>
                <dd>${((stats.cost_per_invoice ?? 0) * 1000).toFixed(2)}</dd>
              </div>
            </dl>
          ) : (
            <p>
              Time and cost appear after the first new bill. Sample bills use saved answers, so they
              are not counted.
            </p>
          )}
        </section>
      </div>
    </>
  );
}
