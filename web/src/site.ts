import "./base.css";
import "./site.css";
import { install, isInstalled } from "./install";

const $ = (id: string) => document.getElementById(id)!;
const money = (paisa: number) =>
  (paisa / 100).toLocaleString("en-US", { minimumFractionDigits: 2 });

const ORDERED = 25;
const AGREED = 21575;
const LIMITS = { arrived: [0, 25], billed: [1, 40], price: [15075, 30075] } as const;
const now = { arrived: 18, billed: 25, price: AGREED };

function show() {
  $("arrived").textContent = String(now.arrived);
  $("billed").textContent = String(now.billed);
  $("price").textContent = money(now.price);
  const reasons = [];
  if (now.billed > now.arrived) reasons.push(`${now.billed} billed, ${now.arrived} delivered.`);
  if (now.price !== AGREED) reasons.push(`Billed at ${money(now.price)}, agreed at ${money(AGREED)}.`);
  if (now.billed > ORDERED) reasons.push(`Only ${ORDERED} were ordered.`);
  const extra = now.billed * now.price - Math.min(now.billed, now.arrived) * AGREED;
  if (extra > 0) reasons.push(`You would pay ${money(extra)} too much.`);
  const verdict = $("verdict");
  verdict.className = `verdict ${reasons.length ? "bad" : "good"}`;
  verdict.replaceChildren(
    Object.assign(document.createElement("strong"), {
      textContent: reasons.length ? "Needs review" : "Passed",
    }),
    Object.assign(document.createElement("span"), {
      textContent: reasons.join(" ") || `Pay ${money(now.billed * now.price)}. All three papers agree.`,
    }),
  );
}

document.querySelectorAll<HTMLButtonElement>("[data-change]").forEach((button) =>
  button.addEventListener("click", () => {
    const name = button.dataset.change as keyof typeof now;
    const [least, most] = LIMITS[name];
    now[name] = Math.min(most, Math.max(least, now[name] + Number(button.dataset.by)));
    show();
  }),
);

$("install-button").hidden = isInstalled();
$("install-button").addEventListener("click", async () => {
  const help = $("install-help");
  help.textContent = await install();
  help.hidden = !help.textContent;
});
