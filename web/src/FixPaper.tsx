import { Plus, Trash2 } from "lucide-react";
import { type FormEvent, useState } from "react";
import { api, type Kind, type Line, money, type Paper } from "./api";
import { Problem } from "./Parts";

type Values = Record<string, string>;

const PAPER_FIELDS: Record<Kind, [string, string][]> = {
  order: [
    ["number", "Order number"],
    ["supplier", "Supplier"],
    ["currency", "Currency"],
    ["vat_rate", "VAT rate"],
    ["freight", "Delivery charge"],
  ],
  delivery: [
    ["number", "Delivery number"],
    ["po_number", "Order number"],
    ["supplier", "Supplier"],
  ],
  invoice: [
    ["number", "Bill number"],
    ["date", "Date"],
    ["po_number", "Order number"],
    ["delivery_number", "Delivery number"],
    ["supplier", "Supplier"],
    ["currency", "Currency"],
    ["vat_rate", "VAT rate"],
    ["subtotal", "Subtotal"],
    ["freight", "Delivery charge"],
    ["vat", "VAT amount"],
    ["total", "Total"],
  ],
};
const LINE_FIELDS: Record<Kind, [string, string][]> = {
  order: [
    ["code", "Code"],
    ["description", "Item"],
    ["quantity", "Quantity"],
    ["unit_price", "Price"],
  ],
  delivery: [
    ["code", "Code"],
    ["description", "Item"],
    ["quantity", "Quantity"],
  ],
  invoice: [
    ["code", "Code"],
    ["description", "Item"],
    ["quantity", "Quantity"],
    ["unit_price", "Price"],
    ["line_total", "Amount"],
  ],
};
const MONEY = new Set(["unit_price", "line_total", "subtotal", "freight", "vat", "total"]);

function typed(source: Paper | Line | null, fields: [string, string][]): Values {
  const values = (source ?? {}) as Record<string, string | number | null | undefined>;
  return Object.fromEntries(
    fields.map(([name]) => {
      const value = values[name];
      if (value == null) return [name, ""];
      if (name === "vat_rate") return [name, `${Number(value) / 100}%`];
      return [name, MONEY.has(name) ? money(Number(value))! : String(value)];
    }),
  );
}

/** All values of one paper as text boxes, for a person who has the paper in front of them. */
export function FixPaper(props: {
  id: number;
  kind: Kind;
  paper: Paper | null;
  done: () => void;
  cancel: () => void;
}) {
  const { kind, paper } = props;
  const [fields, setFields] = useState(() => typed(paper, PAPER_FIELDS[kind]));
  const [lines, setLines] = useState(() =>
    (paper?.lines ?? []).map((line, key) => ({ key, values: typed(line, LINE_FIELDS[kind]) })),
  );
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api(`/checks/${props.id}/${kind}`, "PUT", {
        fields,
        lines: lines.map((line) => line.values),
      });
      props.done();
    } catch (problem) {
      setError((problem as Error).message);
      setBusy(false);
    }
  }

  return (
    <form className="fix" onSubmit={save}>
      <p>Type each value as it is printed on the paper. Leave a box empty if it is not there.</p>
      <div className="fix-fields">
        {PAPER_FIELDS[kind].map(([name, label]) => (
          <label key={name} className={name}>
            {label}
            <input
              value={fields[name]}
              maxLength={300}
              onChange={(event) => setFields({ ...fields, [name]: event.target.value })}
            />
          </label>
        ))}
      </div>
      {lines.map(({ key, values }, index) => (
        <fieldset key={key}>
          <legend>Item {index + 1}</legend>
          {LINE_FIELDS[kind].map(([name, label]) => (
            <label key={name} className={name}>
              {label}
              <input
                value={values[name]}
                maxLength={300}
                onChange={(event) =>
                  setLines(
                    lines.map((line) =>
                      line.key === key
                        ? { key, values: { ...values, [name]: event.target.value } }
                        : line,
                    ),
                  )
                }
              />
            </label>
          ))}
          <button
            type="button"
            className="plain"
            aria-label={`Remove item ${index + 1}`}
            onClick={() => setLines(lines.filter((line) => line.key !== key))}
          >
            <Trash2 size={18} aria-hidden />
          </button>
        </fieldset>
      ))}
      <button
        type="button"
        className="plain"
        onClick={() =>
          setLines([
            ...lines,
            {
              key: Math.max(-1, ...lines.map((line) => line.key)) + 1,
              values: typed(null, LINE_FIELDS[kind]),
            },
          ])
        }
      >
        <Plus size={18} aria-hidden /> Add an item
      </button>
      <Problem>{error}</Problem>
      <div className="fix-actions">
        <button disabled={busy}>Save and check again</button>
        <button type="button" className="plain" onClick={props.cancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}
