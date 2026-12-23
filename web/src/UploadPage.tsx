import { FileText, FileUp } from "lucide-react";
import { type DragEvent, type FormEvent, useState } from "react";
import { useNavigate } from "react-router";
import { api, type Kind } from "./api";
import { Problem } from "./Parts";

const FILES: [Kind, string, string][] = [
  ["order", "Purchase order", "What you ordered"],
  ["delivery", "Delivery note", "What arrived"],
  ["invoice", "Bill", "What they want you to pay"],
];
const MAX = 8 * 1024 * 1024;
const KINDS = /\.(pdf|jpe?g|png)$/i;

export function UploadPage({ canReview, paidAi }: { canReview: boolean; paidAi: boolean }) {
  const go = useNavigate();
  const [files, setFiles] = useState<Partial<Record<Kind, File>>>({});
  const [over, setOver] = useState<Kind>();
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  if (!canReview)
    return (
      <div className="tile">
        <h1>Look only</h1>
        <p>Your account can look at bills, but not add them.</p>
      </div>
    );

  function choose(kind: Kind, file?: File) {
    if (!file) return;
    if (file.size > MAX) return setError(`${file.name} is larger than 8 MB.`);
    if (!KINDS.test(file.name)) return setError(`${file.name} is not a PDF, JPG or PNG.`);
    setError("");
    setFiles((old) => ({ ...old, [kind]: file }));
  }

  function drop(event: DragEvent, kind: Kind) {
    event.preventDefault();
    setOver(undefined);
    choose(kind, event.dataTransfer.files[0]);
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    const missing = FILES.find(([kind]) => !files[kind]);
    if (missing) return setError(`Add the ${missing[1].toLowerCase()} first.`);
    const body = new FormData();
    for (const [kind] of FILES) body.append(kind, files[kind]!);
    setBusy(true);
    setError("");
    try {
      const { id } = await api<{ id: number }>("/checks", "POST", body);
      go(`/invoices/${id}`);
    } catch (problem) {
      setError((problem as Error).message);
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} className="upload">
      <h1>Check a bill</h1>
      <div className="files">
        {FILES.map(([kind, title, hint]) => {
          const file = files[kind];
          return (
            <label
              key={kind}
              className={`tile file ${kind} ${over === kind ? "over" : ""}`}
              onDragOver={(event) => {
                event.preventDefault();
                setOver(kind);
              }}
              onDragLeave={() => setOver(undefined)}
              onDrop={(event) => drop(event, kind)}
            >
              <span>
                <strong>{title}</strong>
                <span>{hint}</span>
              </span>
              <input
                type="file"
                accept="application/pdf,image/jpeg,image/png"
                onChange={(event) => choose(kind, event.target.files?.[0])}
              />
              <span className="chosen">
                {file ? <FileText aria-hidden /> : <FileUp aria-hidden />}
                {file?.name ?? "Choose a PDF or photo"}
              </span>
            </label>
          );
        })}
      </div>
      <Problem>{error}</Problem>
      <div className="tile send">
        <p>
          {paidAi ? (
            <>
              <b>Use only papers you are allowed to share.</b> Google’s AI reads them, and they are
              saved here until an admin deletes them.
            </>
          ) : (
            <>
              <b>Use made-up papers only.</b> This version uses a free AI plan, and its provider may
              read what you send.
            </>
          )}{" "}
          A photo always goes to a person, because the AI can misread it.
        </p>
        <button disabled={busy}>{busy ? "Uploading" : "Check this bill"}</button>
      </div>
    </form>
  );
}
