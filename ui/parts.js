// Helpers shared by every screen.
const { html, render, useState, useEffect, useRef, useLayoutEffect } = window.htmPreact;

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const ICONS = {
  basket: "M3 8h14l-1.5 8h-11zM7 8l2-5M13 8l-2-5",
  pizza: "M3 5.5c4-2.5 10-2.5 14 0L10 18zM8 9h.01M11.5 9.5h.01M10 13h.01",
  car: "M3 12l1.6-5h10.8L17 12v4H3zM3 12h14M6 14h.01M14 14h.01",
  dots: "M5 10h.01M10 10h.01M15 10h.01",
  cap: "M2 8l8-4 8 4-8 4zM5.5 10v4c2.5 2 6.5 2 9 0v-4",
  cup: "M5 4h10l-1 13H6zM4.7 8h10.6",
  heart: "M10 16.5S3 12.5 3 7.8A3.6 3.6 0 0 1 10 6a3.6 3.6 0 0 1 7 1.8c0 4.7-7 8.7-7 8.7z",
  shirt: "M7 3L2.5 6l1.7 3L6 8.2V17h8V8.2L15.8 9l1.7-3L13 3c-.8 1.6-5.2 1.6-6 0z",
  gift: "M3 7.5h14V11H3zM4.5 11v6h11v-6M10 7.5V17M10 7.5C7 7.5 5.5 6 6.3 4.5S9.5 4 10 7.5c.5-3.5 2.9-4.5 3.7-3S13 7.5 10 7.5",
};

// --- talking to Python ----------------------------------------------------

async function ask(name, args = {}) {
  const answer = await window.pywebview.api.call(name, args);
  if (!answer.ok) throw new Error(answer.error);
  return answer.data;
}

// --- words and numbers ----------------------------------------------------

function money(cents, places = 2) {
  const text = (Math.abs(cents) / 100).toLocaleString("en-CA", { minimumFractionDigits: places, maximumFractionDigits: places });
  const zero = !/[1-9]/.test(text);
  return (cents < 0 && !zero ? "\u2212" : "") + "$" + text;
}
const signed = (cents, places = 2) => (cents > 0 ? "+" : "") + money(cents, places);
const plain = (cents) => (cents < 0 ? "-" : "") + Math.floor(Math.abs(cents) / 100) + "." + String(Math.abs(cents) % 100).padStart(2, "0");
const count = (n, one, many = one + "s") => `${n.toLocaleString("en-CA")} ${n === 1 ? one : many}`;
const tone = (cents) => (cents < 0 ? "down" : "up");

const monthName = (m) => MONTHS[+m.slice(5, 7) - 1];
const monthTitle = (m) => `${monthName(m)} ${m.slice(0, 4)}`;
const monthShort = (m) => `${monthName(m).slice(0, 3)} ${m.slice(0, 4)}`;
function addMonths(m, n) {
  const i = +m.slice(0, 4) * 12 + +m.slice(5, 7) - 1 + n;
  return `${Math.floor(i / 12)}-${String((i % 12) + 1).padStart(2, "0")}`;
}
function entryTitle(row, short = false) {
  if (row.span === 1) return short ? monthShort(row.month) : monthTitle(row.month);
  const last = addMonths(row.month, row.span - 1);
  const cut = (m) => (short ? monthName(m).slice(0, 3) : monthName(m));
  return `${cut(row.month)} to ${cut(last)} ${last.slice(0, 4)}`;
}
const dayShort = (d) => `${monthName(d).slice(0, 3)} ${+d.slice(8, 10)}`;
const weekday = (d) => DAYS[new Date(d + "T12:00:00").getDay()];
const termName = (name) => name.replace(/ Internship$/, "") || "No term yet";

// --- small components -----------------------------------------------------

const Icon = ({ name }) => html`<svg class="icon" viewBox="0 0 20 20" aria-hidden="true"><path d=${ICONS[name] || ICONS.dots} /></svg>`;

function CategoryOptions({ categories, none = "No category" }) {
  return html`<option value="">${none}</option>${categories.map((c) => html`<option key=${c.id} value=${c.id}>${c.name}</option>`)}`;
}

// A box that saves when you leave it or press Enter. Escape puts back what was there.
// If saving fails, the old value returns and the message shows at the top.
function Field({ value, save, class: extra = "", ...rest }) {
  const [draft, setDraft] = useState(null);
  const skip = useRef(false);
  async function commit() {
    const typed = draft;
    if (skip.current || typed === null || typed.trim() === String(value).trim()) {
      skip.current = false;
      return setDraft(null);
    }
    await save(typed.trim());
    setDraft(null);
  }
  return html`<input class=${"i " + extra} value=${draft ?? value} onInput=${(e) => setDraft(e.target.value)} onBlur=${commit}
    onKeyDown=${(e) => {
      if (e.key === "Enter") e.target.blur();
      if (e.key === "Escape") { skip.current = true; e.target.blur(); }
    }} ...${rest} />`;
}

// A box with a button beside it, for adding something.
function AddRow({ label, button, primary, add }) {
  const [text, setText] = useState("");
  async function go() {
    if (text.trim() && (await add(text.trim())) !== false) setText("");
  }
  return html`<div style="display:flex;gap:8px">
    <input class="i" aria-label=${label} placeholder=${label} value=${text} onInput=${(e) => setText(e.target.value)}
      onKeyDown=${(e) => e.key === "Enter" && go()} />
    <button type="button" class=${"b" + (primary ? " p" : "")} onClick=${go}>${button}</button>
  </div>`;
}
