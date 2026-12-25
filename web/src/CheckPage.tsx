import { ArrowLeft, ExternalLink, PencilLine, Trash2 } from "lucide-react";
import { type FormEvent, type ReactNode, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { api, type Check, type Kind, type Line, money, type Paper, useApi, when } from "./api";
import { FixPaper } from "./FixPaper";
import { Badge, Loading, Problem } from "./Parts";

const PAPERS: [Kind, string][] = [
  ["order", "Purchase order"],
  ["delivery", "Delivery note"],
  ["invoice", "Bill"],
];
const ACTIONS: Record<string, string> = {
  uploaded: "Uploaded",
  passed: "Passed all checks",
  needs_review: "Sent to review",
  corrected: "Values corrected",
  approved: "Approved",
  rejected: "Rejected",
};

export function CheckPage({ canReview, isAdmin }: { canReview: boolean; isAdmin: boolean }) {
  const { id } = useParams();
  const { data: check, error, load } = useApi<Check>(
    `/checks/${id}`,
    ({ status }) => status === "queued" || status === "reading",
  );
  const [paper, setPaper] = useState<Kind>("invoice");
  const [fixing, setFixing] = useState(false);
  if (!check) return error ? <Problem>{error}</Problem> : <Loading />;

  const { invoice, order, delivery } = check.documents;
  const busy = check.status === "queued" || check.status === "reading";
  const deciding = check.status === "needs_review" && canReview;
  const tone = busy ? "busy" : check.issues.length ? "bad" : "good";
  const show = (kind: Kind) => {
    setPaper(kind);
    setFixing(false);
  };
  return (
    <>
      <Link to="/invoices" className="back">
        <ArrowLeft size={20} aria-hidden /> All bills
      </Link>
      <Problem>{error}</Problem>
      <div className="bento">
        <section className={`tile result ${tone}`}>
          <Badge status={check.status} />
          <h1>{invoice?.supplier ?? `Bill ${check.id}`}</h1>
          {busy ? (
            <p role="status">
              {check.last_error
                ? `${check.last_error} It will try again at ${when(check.run_after)}.`
                : "Reading the three papers. This page updates by itself."}
            </p>
          ) : check.issues.length ? (
            <ul className="issues">
              {check.issues.map((issue) => (
                <li key={issue.message}>{issue.message}</li>
              ))}
            </ul>
          ) : (
            <p>
              The order, the delivery and the bill agree.
              {check.status === "needs_review" && " Values were corrected, so you still decide."}
            </p>
          )}
        </section>
        <section className="tile pay">
          <h2>To pay</h2>
          <p className="figure">
            <small>{invoice?.currency}</small> {money(invoice?.total) ?? "Not read"}
          </p>
          <p>{invoice?.date ? `Bill date ${invoice.date}` : "Bill date not read"}</p>
        </section>

        {deciding && <Decide id={check.id} done={load} />}

        {invoice && order && delivery && (
          <Comparison invoice={invoice} order={order} delivery={delivery} />
        )}

        <section className="tile originals">
          <h2>The papers</h2>
          <div className="tabs">
            {PAPERS.map(([kind, title]) => (
              <button
                key={kind}
                className={kind}
                aria-pressed={paper === kind}
                onClick={() => show(kind)}
              >
                <span>
                  {title}
                  <small>{check.documents[kind]?.number ?? "Number not read"}</small>
                </span>
              </button>
            ))}
          </div>
          <iframe key={paper} title={paper} src={`/api/checks/${check.id}/${paper}.pdf`} />
          {deciding && !fixing && (
            <button className="plain" onClick={() => setFixing(true)}>
              <PencilLine size={18} aria-hidden /> Fix a wrong value
            </button>
          )}
          {deciding && fixing && (
            <FixPaper
              id={check.id}
              kind={paper}
              paper={check.documents[paper]}
              done={() => {
                setFixing(false);
                void load();
              }}
              cancel={() => setFixing(false)}
            />
          )}
          <a
            className="button plain"
            href={`/api/checks/${check.id}/${paper}.pdf`}
            target="_blank"
            rel="noreferrer"
          >
            <ExternalLink size={18} aria-hidden /> Open this paper
          </a>
        </section>
        <section className="tile events">
          <h2>History</h2>
          <ol>
            {check.events.map((event) => (
              <li key={event.at + event.action} className={event.action}>
                <b>{ACTIONS[event.action] ?? event.action}</b>
                {event.user && ` by ${event.user}`}
                <time dateTime={event.at}>{when(event.at)}</time>
                {event.note && <p>{event.note}</p>}
              </li>
            ))}
          </ol>
          {isAdmin && !check.sample && <Delete id={check.id} />}
        </section>
      </div>
    </>
  );
}

function Delete({ id }: { id: number }) {
  const go = useNavigate();
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function remove() {
    setBusy(true);
    try {
      await api(`/checks/${id}`, "DELETE");
      go("/invoices", { replace: true });
    } catch (problem) {
      setError((problem as Error).message);
      setBusy(false);
    }
  }

  if (!asking)
    return (
      <button className="reject" onClick={() => setAsking(true)}>
        <Trash2 size={18} aria-hidden /> Delete this bill
      </button>
    );
  return (
    <div className="delete" role="alertdialog" aria-label="Delete this bill">
      <p>
        <b>Delete it forever?</b> The three papers, all values and the history go away. You cannot
        get them back.
      </p>
      <Problem>{error}</Problem>
      <button className="danger" disabled={busy} onClick={remove}>
        Delete forever
      </button>
      <button className="plain" disabled={busy} onClick={() => setAsking(false)}>
        Keep it
      </button>
    </div>
  );
}

// The same matching as on the server: by code, or else by the exact name.
const codeOf = (line: Line) =>
  (line.code ?? "").toLowerCase().replace(/(?<!\d)\.|\.(?!\d)|[^\p{L}\p{N}.]/gu, "");
const nameOf = (line: Line) => (line.description ?? "").toLowerCase().trim().split(/\s+/).join(" ");

function itemKeys(lines: Line[]) {
  const codes = new Map<string, Set<string>>();
  for (const line of lines)
    if (codeOf(line) && nameOf(line))
      codes.set(nameOf(line), (codes.get(nameOf(line)) ?? new Set()).add(codeOf(line)));
  return (line: Line) => {
    const known = codes.get(nameOf(line));
    return codeOf(line) || (known?.size === 1 ? [...known][0]! : `name:${nameOf(line)}`);
  };
}

/** Whole thousandths, because 0.1 + 0.2 is not exactly 0.3 in a browser. */
const thousandths = (quantity: number) => Math.round(quantity * 1000);
const quantity = (lines: Line[]) =>
  lines.some((line) => line.quantity == null)
    ? null
    : lines.reduce((sum, line) => sum + thousandths(line.quantity!), 0) / 1000;

/** Marks what looks wrong. The server's rules decide; this only shows where to look. */
function Comparison({ invoice, order, delivery }: Record<Kind, Paper>) {
  const lines = [...invoice.lines, ...order.lines, ...delivery.lines];
  const keyOf = itemKeys(lines);
  const keys = [...new Set(lines.map(keyOf))];
  const { subtotal, vat, total, vat_rate } = invoice;
  const lineTotals = invoice.lines.map((line) => line.line_total);
  const differs = (stated?: number | null, ...parts: (number | null | undefined)[]) =>
    stated != null &&
    parts.every((part) => part != null) &&
    stated !== parts.reduce<number>((sum, part) => sum + part!, 0);
  const freight = invoice.freight ?? 0;
  const vatOn = (amount: number) =>
    vat_rate == null ? null : Math.floor((amount * vat_rate + 5000) / 10000);
  // Some sellers also add VAT to the delivery charge.
  const wrongVat =
    subtotal != null && differs(vat, vatOn(subtotal)) && differs(vat, vatOn(subtotal + freight));
  return (
    <section className="tile comparison">
      <h2>Side by side</h2>
      <table>
        <thead>
          <tr>
            <th>Item</th>
            <th className="order">Ordered</th>
            <th className="delivery">Arrived</th>
            <th className="invoice">Billed</th>
            <th className="order">Price agreed</th>
            <th className="invoice">Price billed</th>
            <th className="invoice">Amount</th>
          </tr>
        </thead>
        <tbody>
          {keys.map((key) => {
            const [asked, came, billed] = [order, delivery, invoice].map((paper) =>
              paper.lines.filter((line) => keyOf(line) === key),
            ) as [Line[], Line[], Line[]];
            const [askedCount, cameCount, billedCount] = [asked, came, billed].map(quantity);
            const agreed = asked[0]?.unit_price;
            const any = (billed[0] ?? asked[0] ?? came[0])!;
            const over =
              billedCount != null &&
              (billedCount > (cameCount ?? 0) || billedCount > (askedCount ?? 0));
            return (
              <tr key={key}>
                <th>
                  {any.description ?? "Name not read"}
                  <small>{any.code ?? asked[0]?.code ?? "No code"}</small>
                </th>
                <Cell label="Ordered" none={!asked.length}>{askedCount}</Cell>
                <Cell label="Arrived" none={!came.length}>{cameCount}</Cell>
                <Cell label="Billed" none={!billed.length} wrong={billed.length > 0 && over}>
                  {billedCount}
                </Cell>
                <Cell label="Price agreed" none={!asked.length}>{money(agreed)}</Cell>
                <Cell
                  label="Price billed"
                  none={!billed.length}
                  wrong={billed.some((line) => line.unit_price !== agreed)}
                >
                  {[...new Set(billed.map((line) => money(line.unit_price)))].join(" / ") || null}
                </Cell>
                <Cell
                  label="Amount"
                  none={!billed.length}
                  wrong={billed.some(
                    ({ quantity, unit_price, line_total }) =>
                      quantity != null &&
                      unit_price != null &&
                      line_total !== Math.round((thousandths(quantity) * unit_price) / 1000),
                  )}
                >
                  {billed.some((line) => line.line_total == null)
                    ? null
                    : money(billed.reduce((sum, line) => sum + line.line_total!, 0))}
                </Cell>
              </tr>
            );
          })}
        </tbody>
        <tfoot>
          <Total label="Subtotal" wrong={differs(subtotal, ...lineTotals)}>
            {money(subtotal)}
          </Total>
          {freight > 0 && (
            <Total label="Delivery charge" wrong={freight > (order.freight ?? 0)}>
              {money(freight)}
            </Total>
          )}
          <Total
            label={vat_rate == null ? "VAT" : `VAT ${vat_rate / 100}%`}
            wrong={wrongVat || vat_rate !== order.vat_rate}
          >
            {money(vat)}
          </Total>
          <Total label={`Total ${invoice.currency ?? ""}`} wrong={differs(total, subtotal, freight, vat)}>
            {money(total)}
          </Total>
        </tfoot>
      </table>
    </section>
  );
}

/** The label is shown on phones, where each item becomes its own small card. */
function Cell(props: { children: ReactNode; label?: string; none?: boolean; wrong?: boolean }) {
  if (props.none)
    return (
      <td className="none" data-label={props.label}>
        none
      </td>
    );
  const unread = props.children == null;
  return (
    <td className={props.wrong || unread ? "wrong" : undefined} data-label={props.label}>
      {unread ? "not read" : props.children}
    </td>
  );
}

function Total(props: { label: string; children: ReactNode; wrong: boolean }) {
  return (
    <tr>
      <th colSpan={6}>{props.label}</th>
      <Cell wrong={props.wrong}>{props.children}</Cell>
    </tr>
  );
}

function Decide({ id, done }: { id: number; done: () => void }) {
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const button = (event.nativeEvent as SubmitEvent).submitter as HTMLButtonElement;
    setBusy(true);
    setError("");
    try {
      await api(`/checks/${id}/decision`, "POST", {
        decision: button.value,
        note: form.get("note"),
      });
      done();
    } catch (problem) {
      setError((problem as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="tile decide" onSubmit={submit}>
      <label>
        Reason for your decision
        <input
          name="note"
          required
          minLength={3}
          maxLength={1000}
          placeholder="New price agreed by phone"
        />
      </label>
      <button value="approved" disabled={busy}>
        Approve
      </button>
      <button value="rejected" className="reject" disabled={busy}>
        Reject
      </button>
      <Problem>{error}</Problem>
    </form>
  );
}
