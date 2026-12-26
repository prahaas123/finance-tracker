// Holds what's on screen. Python owns the data: after every change the page asks for it again.

const TABS = [["overview", "Overview", Overview], ["expenses", "Expenses", Expenses], ["budgets", "Budgets", Budgets], ["recurring", "Recurring", Recurring], ["terms", "Terms", Terms]];

function App() {
  const [s, setS] = useState(null);
  const [tab, setTab] = useState("overview");
  const [view, setView] = useState({ month: null, scope: "month", search: "", category: "all", leave_out: false });
  const [note, setNote] = useState(null); // { text, undo } or { text, error: true }
  const [incoming, setIncoming] = useState(null); // a chosen database, waiting for a yes
  const latest = useRef(view);
  const asked = useRef(0);

  // Only the newest answer is shown, so fast typing in Search can't show an older result.
  async function load(change = {}) {
    const next = { ...latest.current, ...change };
    latest.current = next;
    setView(next);
    const turn = ++asked.current;
    try {
      const data = await ask("load", next);
      if (turn === asked.current) setS(data);
    } catch (error) {
      if (turn === asked.current) setNote({ text: error.message, error: true });
    }
  }

  // Makes a change, then refreshes. Gives the answer (or true), or false if it didn't work.
  async function run(name, args, message) {
    try {
      const data = await ask(name, args);
      setNote(message ? message(data) : null);
      await load();
      return data || true;
    } catch (error) {
      setNote({ text: error.message, error: true });
      return false;
    }
  }

  const go = (to) => { setTab(to); setNote(null); window.scrollTo(0, 0); };
  const app = {
    run, go,
    pickMonth: (month) => load({ month }),
    show: (change, to) => { if (to) go(to); load(change); },
    categoryName: (id) => s.categories.find((c) => c.id === id)?.name || "",
    removeExpense: (x) => run("delete_expense", { id: x.id }, (row) => ({ text: `Deleted ${row.name}, ${money(row.amount_cents)}.`, undo: () => run("restore_expense", { row }) })),
    acceptAll: () => run("accept_suggestions", {}, (ids) => ({ text: `Filed ${count(ids.length, "expense")}.`, undo: () => run("clear_categories", { ids }) })),
    stopRecurring: (r, month) => run("stop_recurring", { id: r.id, month }, (row) => ({ text: `Stopped ${row.name} from ${monthTitle(month)}.`, undo: () => run("restore_recurring", { row }) })),
    removeHabit: (name) => run("remove_habit", { name }, (was) => ({ text: `Stopped tracking ${name}.`, undo: () => run("restore_habits", was) })),
  };

  useEffect(() => {
    load();
    const back = () => load(); // a new day may have started while the window was in the background
    window.addEventListener("focus", back);
    return () => window.removeEventListener("focus", back);
  }, []);
  useLayoutEffect(() => { if (s) document.documentElement.classList.toggle("dark", s.theme === "dark"); }, [s?.theme]);

  if (!s) return note && html`<div class="fatal card"><h1>Can't load your data</h1><div>${note.text}</div></div>`;

  async function chooseImport() {
    setNote(null);
    try {
      setIncoming(await ask("choose_import"));
    } catch (error) {
      setIncoming(null);
      setNote({ text: error.message, error: true });
    }
  }
  async function importData(path) {
    setIncoming(null);
    latest.current = { ...latest.current, month: null, search: "", category: "all" };
    await run("import_data", { path }, (done) => ({ text: `Imported ${count(done.expenses, "expense")}.`, undo: () => importData(done.before) }));
  }
  async function exportCsv() {
    try {
      const folder = await ask("export");
      if (folder) setNote({ text: `Saved four CSV files in ${folder}` });
    } catch (error) {
      setNote({ text: error.message, error: true });
    }
  }
  const Screen = TABS.find((t) => t[0] === tab)[2];
  return html`<div class="page">
    <header><div class="title">Finance</div>
      <nav aria-label="Screens">${TABS.map(([id, name]) => html`<button type="button" class="b n" key=${id} aria-current=${tab === id ? "page" : null} onClick=${() => go(id)}>${name}</button>`)}</nav>
      <div style="display:flex;gap:4px"><button type="button" class="b n" onClick=${chooseImport}>Import data</button><button type="button" class="b n" onClick=${exportCsv}>Export CSV</button>
        <button type="button" class="b n" onClick=${() => run("set_theme", { theme: s.theme === "dark" ? "light" : "dark" })}>${s.theme === "dark" ? "Light mode" : "Dark mode"}</button></div></header>
    ${incoming && html`<section class="card" aria-label="Import data" style="gap:12px">
      <div><h2>Replace your data with ${incoming.name}?</h2><div class="mut">It has ${count(incoming.expenses, "expense")}${incoming.expenses ? `, from ${dayShort(incoming.first)}, ${incoming.first.slice(0, 4)} to ${dayShort(incoming.last)}, ${incoming.last.slice(0, 4)}` : ""}. Your current ${count(incoming.current, "expense")}, budgets and settings are backed up first.</div></div>
      <div style="display:flex;gap:8px"><button type="button" class="b p" onClick=${() => importData(incoming.path)}>Replace my data</button><button type="button" class="b n" onClick=${() => setIncoming(null)}>Cancel</button></div></section>`}
    <${QuickAdd} s=${s} load=${load} run=${run} note=${note} setNote=${setNote} />
    <${Timeline} s=${s} app=${app} />
    <${Screen} s=${s} app=${app} view=${view} />
  </div>`;
}

function QuickAdd({ s, load, run, note, setNote }) {
  const [text, setText] = useState("");
  const [seen, setSeen] = useState(null);
  const [chosen, setChosen] = useState(null); // null: use the guess. "" : no category.
  const box = useRef();
  const turn = useRef(0);
  const busy = useRef(false);
  const typed = useRef(""); // the text right now, so a second Enter can't reuse text already added

  async function type(value) {
    setText(value);
    typed.current = value;
    setNote(null);
    const mine = ++turn.current;
    if (!value.trim()) { setSeen(null); setChosen(null); return; }
    const read = await ask("read_quick_add", { text: value }).catch(() => null);
    if (mine === turn.current) setSeen(read);
  }
  async function add() {
    if (busy.current) return; // a double click adds one expense, not two
    if (!typed.current.trim()) return box.current.focus();
    busy.current = true;
    const args = { text: typed.current };
    if (chosen !== null) args.category_id = chosen ? +chosen : null;
    const row = await run("quick_add", args, (r) => ({ text: `Added ${r.name}, ${money(r.amount_cents)}, ${dayShort(r.date)}.`, undo: () => run("delete_expense", { id: r.id }) }));
    if (row) typed.current = "";
    busy.current = false;
    if (!row) return;
    turn.current++;
    setText(""); setSeen(null); setChosen(null);
    box.current.focus();
    if (row.date.slice(0, 7) !== s.selected.month) load({ month: row.date.slice(0, 7) });
  }
  const typing = text.trim() && seen;
  return html`<section class="add" aria-label="Add an expense">
    <input class="i" ref=${box} aria-label="Expense, amount and day" placeholder="Add an expense, like: dominos 18.37 yesterday" value=${text} onInput=${(e) => type(e.target.value)} onKeyDown=${(e) => e.key === "Enter" && add()} />
    ${typing && !note && html`<div class="seen"><span class="name">${seen.name || "Name"}</span><b>${money(seen.amount_cents || 0)}</b><span class="mut">${seen.date === s.today ? "Today" : `${weekday(seen.date)}, ${dayShort(seen.date)}${seen.date.slice(0, 4) !== s.today.slice(0, 4) ? " " + seen.date.slice(0, 4) : ""}`}</span>
      <select class="i" aria-label="Category" value=${chosen ?? seen.category_id ?? ""} onChange=${(e) => setChosen(e.target.value)}><${CategoryOptions} categories=${s.categories} /></select></div>`}
    ${note && html`<div class="seen" role=${note.error ? "alert" : "status"}><span class=${note.error ? "" : "mut"}>${note.text}</span>${note.undo && html`<button type="button" class="b" onClick=${note.undo}>Undo</button>`}</div>`}
    <button type="button" class="b p" onClick=${add}>Add expense</button></section>`;
}

const start = () => render(html`<${App} />`, document.getElementById("app"));
if (window.pywebview?.api?.call) start();
else window.addEventListener("pywebviewready", start, { once: true });
