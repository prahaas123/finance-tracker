// The five screens. Each gets `s` (everything Python sent) and `app` (what the page can do).

// --- shared by every screen: the timeline ----------------------------------

function Timeline({ s, app }) {
  const box = useRef();
  const units = s.months.reduce((n, m) => n + m.span, 0);
  useLayoutEffect(() => { box.current.scrollLeft = box.current.scrollWidth; }, [units]);

  const lastActual = addMonths(s.months.at(-1).month, s.months.at(-1).span - 1);
  const planned = s.plan.months.filter((m) => m.month > lastActual)
    .map((m) => ({ month: m.month, cents: -s.plan.burn_cents - (m.month === s.plan.first_month ? s.plan.one_time_cents : 0) }));
  const rate = [...s.months.map((m) => m.savings_cents / m.span), ...planned.map((m) => m.cents)];
  const scale = Math.min(52 / Math.max(1, ...rate), 82 / Math.max(1, ...rate.map((v) => -v)));
  const bar = (v) => {
    const h = Math.max(2, Math.abs(v) * scale);
    return `top:${v >= 0 ? 56 - h : 57}px;height:${h}px;border-radius:${v >= 0 ? "4px 4px 0 0" : "0 0 4px 4px"};`;
  };
  const side = (i, n) => (i > n / 2 ? "right:0" : "left:0");
  const outcome = (v) => (v >= 0 ? `${money(v)} saved` : `${money(-v)} over income`);
  const total = planned.reduce((n, m) => n + m.cents, 0);

  return html`<section class="time" aria-label="Savings by month" ref=${box}><div class="in" style=${`min-width:${(units + planned.length) * 30}px`}>
    <div class="line">
      ${s.terms.map((t) => html`<div key=${t.first_month} class=${"band" + (t.first_month === s.term.first_month ? " on" : "")} title=${`${termName(t.term)}, ${signed(t.savings_cents, 0)}`} style=${`flex:${t.month_count} 1 0`}>
        <div>${termName(t.term)}</div><div class=${"small " + tone(t.savings_cents)}>${signed(t.savings_cents, 0)}</div></div>`)}
      ${planned.length > 0 && html`<div class="band" style=${`flex:${planned.length} 1 0`}><div>${s.plan.name} plan</div><div class=${"small " + tone(total)}>${signed(total, 0)}</div></div>`}
    </div>
    <div class="line">
      ${s.months.map((m, i) => html`<button type="button" key=${m.month} class="cell has-tip" style=${`flex:${m.span} 1 0`} aria-pressed=${m.month === s.selected.month}
          aria-label=${`${entryTitle(m)}, ${outcome(m.savings_cents)}`} onClick=${() => app.pickMonth(m.month)}>
        <span class="zero"></span><span class="fill" style=${bar(m.savings_cents / m.span) + `background:var(--${m.savings_cents >= 0 ? "up" : "down"})`}></span>
        <span class="lab">${m.span > 1 ? entryTitle(m, true).replace(/ \d+$/, "") : monthName(m.month)[0]}</span>
        <span class="tip" style=${"top:60px;" + side(i, s.months.length)}><b>${entryTitle(m)}</b><br />${outcome(m.savings_cents)}<br />${money(m.income_cents)} in, ${money(m.spending_cents)} out</span>
      </button>`)}
      ${planned.map((m) => html`<button type="button" key=${m.month} class="cell has-tip" style="flex:1 1 0" aria-pressed="false" aria-label=${`${monthTitle(m.month)}, planned`} onClick=${() => app.go("terms")}>
        <span class="zero"></span><span class="fill" style=${bar(m.cents) + `border-radius:4px;border:1.5px dashed var(--${m.cents >= 0 ? "up" : "down"})`}></span>
        <span class="lab">${monthName(m.month)[0]}</span>
        <span class="tip" style="top:60px;right:0"><b>${monthTitle(m.month)}, planned</b><br />${outcome(m.cents)}<br />Open the plan</span>
      </button>`)}
    </div>
  </div></section>`;
}

// --- overview --------------------------------------------------------------

function Overview({ s, app }) {
  return html`
    <div class="row"><${MonthCard} s=${s} app=${app} /><${Pace} s=${s} /></div>
    <div class="row"><${BudgetCard} s=${s} app=${app} /><${NextTerm} s=${s} app=${app} /></div>
    <div class="row"><${Inbox} s=${s} app=${app} /><${Habits} s=${s} app=${app} /><${Latest} s=${s} app=${app} /></div>`;
}

function MonthCard({ s, app }) {
  const m = s.selected;
  const top = Math.max(m.income_cents, m.spending_cents, 1);
  const other = m.unitemized_cents;
  const place = s.term.entries.indexOf(m.month) + 1;
  const now = m.month === s.current;
  return html`<section class="card deep w5" style="justify-content:space-between;gap:20px">
    <div><h1 style="font-size:24px">${entryTitle(m)}</h1>
      ${m.term ? html`<div class="mut">${termName(m.term)}${m.span > 1 ? `, ${m.span} months logged as one` : `, month ${place}${now ? "" : ` of ${s.term.entries.length}`}`}</div>`
        : html`<${TermPrompt} s=${s} app=${app} />`}</div>
    <div><div class="big">${money(Math.abs(m.savings_cents))}</div>
      <div class="mut" style="margin-top:8px">${m.savings_cents < 0 ? `spent beyond your income${now ? " so far" : ""}` : now ? "saved so far" : "saved"}</div></div>
    <div class="stack">
      <div class="split"><div style=${`width:${m.recurring_cents / top * 100}%;background:#64748f`}></div>
        <div style=${`width:${Math.max(0, m.expenses_cents + other) / top * 100}%;background:#cdd7e6`}></div>
        ${m.savings_cents > 0 && html`<div style="flex:1;background:#5b97f5"></div>`}</div>
      <div class="grid3">
        <label class="f">Income<${Field} key=${m.month} class="strong" inputmode="decimal" value=${plain(m.income_cents)} save=${(v) => app.run("update_month", { month: m.month, changes: { income: v } })} /></label>
        <div class="small mut"><span class="dot" style="background:#64748f"></span>Recurring<div class="figure" style="color:#fff">${money(m.recurring_cents)}</div></div>
        <div class="small mut"><span class="dot" style="background:#cdd7e6"></span>${other ? "Spending" : "Expenses"}<div class="figure" style="color:#fff">${money(m.expenses_cents + other)}</div></div>
      </div>
    </div>
  </section>`;
}

// A new month has no term until you name one.
function TermPrompt({ s, app }) {
  const [name, setName] = useState(s.plan.months.some((m) => m.month === s.selected.month) ? s.plan.name : termName(s.terms.at(-2)?.term || "").replace("No term yet", ""));
  const save = () => name.trim() && app.run("update_month", { month: s.selected.month, changes: { term: name } });
  return html`<div style="display:flex;gap:8px;margin-top:8px;align-items:flex-end"><label class="f" style="flex:1">Which term is this?<input class="i" value=${name} onInput=${(e) => setName(e.target.value)} onKeyDown=${(e) => e.key === "Enter" && save()} /></label>
    <button type="button" class="b" style="color:var(--ink)" onClick=${save}>Save term</button></div>`;
}

function Pace({ s }) {
  const p = s.pace;
  if (!p) {
    return html`<section class="card w7"><div><h2>Spending pace</h2><div class="mut">${s.selected.month === s.current ? "Add this month's first expense to start the line."
      : s.selected.unitemized_cents ? `${entryTitle(s.selected)} was logged as one total, with no single expenses.` : `No expenses were logged in ${entryTitle(s.selected)}.`}</div></div></section>`;
  }
  const n = p.days_in_month;
  const prev = (p.previous_running || []).slice(0, n);
  const top = Math.ceil(Math.max(p.budget_cents, ...p.running, ...prev, 10000) * 1.06 / 25000) * 25000;
  const x = (i) => i / n * 1000;
  const y = (v) => 300 - v / top * 300;
  const steps = (list, from = 0) => list.slice(from).map((v, i) => `L${x(from + i)} ${y(v)} L${x(from + i + 1)} ${y(v)}`).join(" ");
  const over = p.crossed_on ? +p.crossed_on.slice(8) - 1 : -1;
  const each = top > 1000000 ? 500000 : top > 200000 ? 100000 : 50000;
  const ticks = [];
  for (let v = 0; v <= top; v += each) ticks.push(v);
  const last = p.running.length;
  const end = p.running[last - 1];
  const budget = p.budget_cents;
  const say = !budget ? `${money(end, 0)} in expenses. This month has no budgets.`
    : over >= 0 ? `Expenses passed the ${money(budget, 0)} budget on ${dayShort(p.crossed_on)}.`
    : `Expenses ${p.month === s.current ? "are" : "stayed"} under the ${money(budget, 0)} budget.`;
  return html`<section class="card w7">
    <div class="head" style="align-items:flex-start"><div><h2>Spending pace</h2><div class="mut">${say}</div></div>
      <div class="key"><span><i style="background:var(--ink)"></i>${monthName(p.month)}</span>
        ${prev.length > 0 && html`<span><i style="background:var(--ghost)"></i>${monthName(p.previous_month)}</span>`}
        ${budget > 0 && html`<span><i style="height:0;border-top:2px dashed var(--mut)"></i>Budget</span>`}</div></div>
    <div class="plot">
      ${ticks.map((v) => html`<div class="tick" style=${`top:${(1 - v / top) * 100}%`}><span>${money(v, 0)}</span></div>`)}
      <svg viewBox="0 0 1000 300" preserveAspectRatio="none" role="img" aria-label=${say}>
        ${prev.length > 0 && html`<path d=${"M0 300 " + steps(prev)} fill="none" stroke="var(--ghost)" stroke-width="2" vector-effect="non-scaling-stroke" />`}
        ${budget > 0 && html`<path d=${`M0 ${y(budget)} L1000 ${y(budget)}`} fill="none" stroke="var(--mut)" stroke-width="1.5" stroke-dasharray="5 5" vector-effect="non-scaling-stroke" />`}
        <path d=${"M0 300 " + steps(p.running)} fill="none" stroke="var(--ink)" stroke-width="2.5" stroke-linejoin="round" vector-effect="non-scaling-stroke" />
        ${over >= 0 && html`<path d=${`M${x(over)} ${y(budget)} ` + steps(p.running, over)} fill="none" stroke="var(--down)" stroke-width="3" stroke-linejoin="round" vector-effect="non-scaling-stroke" />`}
      </svg>
      <div class="days">${Array.from({ length: n }, (_, i) => html`<div class="day has-tip">${i < last && html`<div class="tip" style=${"top:8px;" + (i > n / 2 ? "right:100%" : "left:100%")}>
        <b>${monthName(p.month)} ${i + 1}</b><br />${money(p.days[i])} that day<br />${money(p.running[i])} so far</div>`}</div>`)}</div>
      <div class="end" style=${last / n > 0.9 ? `right:0;top:${y(end) / 3}%;transform:translateY(-120%)` : `left:${last / n * 100}%;top:${y(end) / 3}%;transform:translate(8px,-50%)`}>${money(end, 0)}</div>
    </div>
    <div class="axis">${Array.from({ length: n }, (_, i) => html`<span>${i === 0 || (i + 1) % 5 === 0 ? i + 1 : ""}</span>`)}</div>
  </section>`;
}

const budgetState = (c) => (c.budget_cents === 0 ? "no budget" : c.over ? `${money(-c.remaining_cents, 0)} over` : `${money(c.remaining_cents, 0)} left`);
function budgetLine(s) {
  if (s.selected.unitemized_cents) return "This was logged as one total, so there's no split by category";
  const over = s.report.categories.filter((c) => c.over).length;
  if (!s.report.budget_cents) return `${money(s.report.spent_cents, 0)} spent, no budgets set`;
  return `${money(s.report.spent_cents, 0)} of ${money(s.report.budget_cents, 0)} spent, ${over ? `${count(over, "category", "categories")} over` : "nothing over"}`;
}

function BudgetCard({ s, app }) {
  return html`<section class="card w7">
    <div class="head"><div><h2>Budgets</h2><div class="mut">${budgetLine(s)}</div></div><button type="button" class="b" onClick=${() => app.go("budgets")}>Edit budgets</button></div>
    <div>${s.report.categories.map((c) => html`<div class="budget" key=${c.category_id}><${Icon} name=${c.icon} /><span class="name">${c.name}</span>
      <span class="track">${c.budget_cents > 0 && html`<span style=${`width:${c.over ? c.budget_cents / c.spent_cents * 100 : Math.max(0, c.spent_cents) / c.budget_cents * 100}%`}></span>${c.over && html`<span class="o" style="flex:1"></span>`}`}</span>
      <span><b>${money(c.spent_cents)}</b> <span class=${"small " + (c.over ? "down" : "mut")}>${budgetState(c)}</span></span></div>`)}
      ${s.report.uncategorized_cents !== 0 && html`<div class="budget"><span></span><span class="name">No category</span><span></span><span><b>${money(s.report.uncategorized_cents)}</b></span></div>`}</div>
  </section>`;
}

function planHeadline(p) {
  if (!p.runs_out) return [`${money(p.end_cents, 0)} left`, `at the end of ${monthName(p.months.at(-1).month)}, spending ${money(p.spending_cents, 0)} a month`];
  if (p.runs_out === p.first_month + "-01") return ["Short from day one", `spending ${money(p.spending_cents, 0)} a month`];
  return [`Until ${dayShort(p.runs_out)}`, `at ${money(p.spending_cents, 0)} a month`];
}
function NextTerm({ s, app }) {
  const p = s.plan;
  const [big, label] = planHeadline(p);
  return html`<section class="card w5" style="gap:20px">
    <div><h2>${p.name} and how far your money goes</h2>${p.funding && html`<div class="mut">Your ${termName(p.funding.term)} savings have to carry ${p.name}.</div>`}</div>
    <div class="grid2">${p.funding && html`<div><div class="mid">${money(p.funding.savings_cents)}</div><div class="mut">saved since ${monthTitle(p.funding.first_month)}</div></div>`}
      <div><div class="mid">${big}</div><div class="mut">${label}</div></div></div>
    <div class="cover">${p.months.map((m) => html`<div key=${m.month}><div class="box"><div style=${`width:${m.covered * 100}%`}></div></div>${monthName(m.month).slice(0, p.months.length > 5 ? 3 : 99)}</div>`)}</div>
    <button type="button" class="b push" onClick=${() => app.go("terms")}>Plan ${p.name}</button>
  </section>`;
}

function Inbox({ s, app }) {
  const { count: total, suggested, rows } = s.inbox;
  const file = (x, id) => id && app.run("update_expense", { id: x.id, changes: { category_id: +id } });
  return html`<section class="card w4">
    <div class="head"><div><h2>Needs a category</h2><div class="mut">${total ? count(total, "expense") : "Everything has a category."}</div></div>
      ${suggested > 1 && html`<button type="button" class="b" onClick=${app.acceptAll}>Accept ${suggested === total ? "all" : suggested}</button>`}</div>
    <div>${rows.map((x) => html`<div class="item" key=${x.id}><span><span class="name">${x.name}</span><br /><span class="small mut">${dayShort(x.date)}, ${money(x.amount_cents)}</span></span>
      ${x.suggested_category_id ? html`<button type="button" class="b" aria-label=${`Put ${x.name} in ${app.categoryName(x.suggested_category_id)}`} onClick=${() => file(x, x.suggested_category_id)}>${app.categoryName(x.suggested_category_id)}</button>`
        : html`<select class="i" aria-label=${`Category for ${x.name}`} value="" onChange=${(e) => file(x, e.target.value)}><${CategoryOptions} categories=${s.categories} none="Choose one" /></select>`}</div>`)}</div>
    ${total > 0 && html`<button type="button" class="b push" onClick=${() => app.show({ scope: "all", category: "none", search: "" }, "expenses")}>See ${total === 1 ? "it" : `all ${total}`} in Expenses</button>`}
  </section>`;
}

function Habits({ s, app }) {
  const months = s.habits[0]?.months || [];
  return html`<section class="card w4">
    <div class="head" style="align-items:flex-end"><div><h2>Habits</h2><div class="mut">Times per month</div></div>
      <div class="months4" aria-hidden="true">${months.map((m) => html`<span>${monthName(m.month).slice(0, 3)}</span>`)}</div></div>
    <div class="stack" style="gap:10px">${s.habits.map((h) => {
      const most = Math.max(1, ...h.months.map((m) => m.count));
      return html`<div class="habit" key=${h.name}><span><span class="name">${h.name}</span><br /><span class="small mut">${money(h.total_cents, 0)} over ${count(h.count, "time")}</span></span>
        <span class="bars">${h.months.map((m, i) => html`<span aria-label=${`${monthName(m.month)}: ${m.count}`}>${m.count}<i style=${`height:${Math.max(2, m.count / most * 30)}px;background:var(--${i === h.months.length - 1 ? "bar" : "ghost"})`}></i></span>`)}</span>
        <button type="button" class="b n mut" aria-label=${`Stop tracking ${h.name}`} title="Stop tracking" onClick=${() => app.removeHabit(h.name)}>\u00d7</button></div>`;
    })}</div>
    <div style="margin-top:auto"><${AddRow} label="Track a word, like laundry" button="Track" add=${(word) => app.run("add_habit", { word })} /></div>
  </section>`;
}

function Latest({ s, app }) {
  return html`<section class="card w4">
    <div class="head"><div><h2>Latest</h2>${!s.latest.length && html`<div class="mut">Nothing logged yet.</div>`}</div>
      <button type="button" class="b" onClick=${() => app.show({ scope: "all", category: "all", search: "" }, "expenses")}>All expenses</button></div>
    <div class="ruled">${s.latest.map((x) => html`<div class="item" key=${x.id}><span class="when">${dayShort(x.date)}</span><span class="name" style="flex:1">${x.name}</span><span>${money(x.amount_cents)}</span></div>`)}</div>
  </section>`;
}

// --- expenses ----------------------------------------------------------------

function Expenses({ s, app, view }) {
  const [sort, setSort] = useState({ by: "date", down: true });
  const [shown, setShown] = useState(25);
  const [editing, setEditing] = useState(null);
  const key = [view.scope, view.search, view.category, s.selected.month].join("|");
  useEffect(() => setShown(25), [key]);
  const rows = sort.by === "date" ? (sort.down ? s.expenses : [...s.expenses].reverse()) : [...s.expenses].sort((a, b) => (a.amount_cents - b.amount_cents) * (sort.down ? -1 : 1));
  const by = (what) => setSort({ by: what, down: sort.by === what ? !sort.down : true });
  const arrow = (what) => (sort.by === what ? (sort.down ? " \u2193" : " \u2191") : "");
  const scopes = [["month", entryTitle(s.selected, true)], ["term", termName(s.term.term)], ["all", "All time"]];
  const filtered = view.search || view.category !== "all";
  return html`<section class="card">
    <div class="head"><div><h1>Expenses</h1><div class="mut">${count(rows.length, "expense")}, ${money(s.expenses_cents)}</div></div>
      <div class="row" style="gap:8px"><div style="display:flex;gap:4px">${scopes.map(([id, name]) => html`<button type="button" class="b n" key=${id} aria-pressed=${view.scope === id} onClick=${() => app.show({ scope: id })}>${name}</button>`)}</div>
        <input class="i" style="width:200px" aria-label="Search names and notes" placeholder="Search" value=${view.search} onInput=${(e) => app.show({ search: e.target.value })} />
        <select class="i" style="width:190px" aria-label="Filter by category" value=${view.category} onChange=${(e) => app.show({ category: e.target.value })}>
          <option value="all">All categories</option><option value="none">No category</option>${s.categories.map((c) => html`<option key=${c.id} value=${c.id}>${c.name}</option>`)}</select></div></div>
    ${rows.length === 0 ? html`<div class="mut" style="padding:32px 0">${filtered ? "No expenses match. Try another word or category."
      : s.selected.unitemized_cents ? `${entryTitle(s.selected)} was logged as one total of ${money(s.selected.unitemized_cents)}, with no single expenses.` : "No expenses here yet. Add one in the bar at the top."}</div>` : html`
    <div class="scroll"><table style="min-width:860px"><thead><tr><th scope="col" style="width:14%"><button type="button" class="sort" onClick=${() => by("date")}>Date${arrow("date")}</button></th><th scope="col" style="width:26%">Name</th><th scope="col" style="width:20%">Category</th>
      <th scope="col" class="r" style="width:12%"><button type="button" class="sort" onClick=${() => by("amount")}>Amount${arrow("amount")}</button></th><th scope="col" style="width:16%">Note</th><th scope="col" style="width:12%"></th></tr></thead>
      <tbody>${rows.slice(0, shown).map((x) => (editing === x.id ? html`<${EditRow} key=${x.id} x=${x} s=${s} app=${app} done=${() => setEditing(null)} />`
        : html`<tr key=${x.id}><td>${dayShort(x.date)}${x.date.slice(0, 4) !== s.today.slice(0, 4) ? ", " + x.date.slice(0, 4) : ""} <span class="mut">${weekday(x.date)}</span></td><th scope="row">${x.name}</th>
          <td><select class=${"i plain" + (x.category_id ? "" : " missing")} aria-label=${`Category for ${x.name}`} value=${x.category_id || ""} onChange=${(e) => app.run("update_expense", { id: x.id, changes: { category_id: e.target.value ? +e.target.value : null } })}><${CategoryOptions} categories=${s.categories} none="Choose one" /></select></td>
          <td class="r"><b>${money(x.amount_cents)}</b></td><td class="mut">${x.note}</td>
          <td><div class="actions"><button type="button" class="b n tight" aria-label=${`Edit ${x.name}`} onClick=${() => setEditing(x.id)}>Edit</button><button type="button" class="b n tight" aria-label=${`Delete ${x.name}`} onClick=${() => app.removeExpense(x)}>Delete</button></div></td></tr>`))}</tbody></table></div>
    ${rows.length > shown && html`<button type="button" class="b push" onClick=${() => setShown(shown + 100)}>Show ${Math.min(100, rows.length - shown)} more</button>`}`}
  </section>`;
}

function EditRow({ x, s, app, done }) {
  const [d, setD] = useState({ date: x.date, name: x.name, category_id: x.category_id || "", amount: plain(x.amount_cents), note: x.note });
  const set = (k) => (e) => setD({ ...d, [k]: e.target.value });
  const save = async () => { if (await app.run("update_expense", { id: x.id, changes: { ...d, category_id: d.category_id ? +d.category_id : null } })) done(); };
  const keys = (e) => { if (e.key === "Enter" && e.target.tagName === "INPUT") save(); if (e.key === "Escape") done(); };
  return html`<tr onKeyDown=${keys}><td><input class="i" type="date" aria-label="Date" value=${d.date} onInput=${set("date")} /></td><td><input class="i" aria-label="Name" value=${d.name} onInput=${set("name")} ref=${(el) => { if (el && !el.dataset.f) { el.dataset.f = 1; el.focus(); } }} /></td>
    <td><select class="i" aria-label="Category" value=${d.category_id} onChange=${set("category_id")}><${CategoryOptions} categories=${s.categories} /></select></td>
    <td><input class="i r" inputmode="decimal" aria-label="Amount" value=${d.amount} onInput=${set("amount")} /></td><td><input class="i" aria-label="Note" value=${d.note} onInput=${set("note")} /></td>
    <td><div class="actions"><button type="button" class="b p" style="min-height:40px" onClick=${save}>Save</button><button type="button" class="b n tight" onClick=${done}>Cancel</button></div></td></tr>`;
}

// --- budgets -------------------------------------------------------------------

function Budgets({ s, app }) {
  const r = s.report;
  const month = r.month;
  return html`<section class="card" style="flex-direction:row;flex-wrap:wrap;justify-content:space-between;align-items:flex-end;gap:16px 40px">
      <div><h1>Budgets for ${entryTitle(s.selected)}</h1><div class="mut">${budgetLine(s)}. Changes apply from ${monthTitle(month)} on.</div></div>
      <div class="row" style="gap:8px 32px">${[["Category budgets", money(r.budget_cents, 0)], ["Recurring", money(s.selected.recurring_cents)], ["Saved if you hit every budget", money(r.savings_on_budget_cents, 0)]]
        .map(([label, value]) => html`<div><div class="small mut">${label}</div><div style="font-size:22px;font-weight:600">${value}</div></div>`)}</div></section>
    <div class="cards">${r.categories.map((c) => html`<${CategoryCard} key=${c.category_id} c=${c} s=${s} app=${app} month=${month} />`)}
      <section class="card"><div><h2>New category</h2><div class="mut">It starts with no budget.</div></div><${AddRow} label="Category name" button="Add category" add=${(name) => app.run("save_category", { name })} /></section></div>`;
}

function CategoryCard({ c, s, app, month }) {
  const [editing, setEditing] = useState(false);
  const saved = s.categories.find((x) => x.id === c.category_id);
  const most = Math.max(1, ...c.history.map((h) => h.spent_cents));
  const past = c.history.length - 1;
  if (editing) return html`<${EditCategory} category=${saved} app=${app} done=${() => setEditing(false)} />`;
  return html`<section class="card">
    <div style="display:flex;align-items:center;gap:10px"><${Icon} name=${c.icon} /><h2 style="flex:1;font-size:17px">${c.name}</h2><span class=${"name " + (c.over ? "down" : "mut")} style="font-size:14px">${budgetState(c)}</span>
      <button type="button" class="b n tight" aria-label=${`Edit the ${c.name} category`} onClick=${() => setEditing(true)}>Edit</button></div>
    <div style="display:flex;align-items:flex-end;gap:16px"><div style="flex:1"><div style="font-size:30px;font-weight:600;letter-spacing:-.03em;line-height:1.1">${money(c.spent_cents)}</div>
        <div class="small mut">${past ? `Typical month ${money(c.typical_cents, 0)}` : "No earlier months"}</div></div>
      <label class="f" style="width:110px">Budget<${Field} key=${month} class="strong" inputmode="decimal" value=${plain(c.budget_cents).replace(/\.00$/, "")} save=${(v) => app.run("set_budget", { category_id: c.category_id, amount: v || "0", month })} /></label></div>
    <div class="history">${c.history.map((h, i) => html`<div class="has-tip" key=${h.month}><i style=${`height:${Math.max(2, Math.max(0, h.spent_cents) / most * 52)}px;background:var(--${i === past ? "bar" : "ghost"})`}></i>${monthName(h.month).slice(0, 3)}
      <div class="tip" style=${"bottom:100%;" + (i > past / 2 ? "right:0" : "left:0")}><b>${monthTitle(h.month)}</b><br />${money(h.spent_cents)}</div></div>`)}</div>
  </section>`;
}

function EditCategory({ category, app, done }) {
  const [name, setName] = useState(category.name);
  const [words, setWords] = useState(category.keywords.split(",").join(", "));
  const [sure, setSure] = useState(false);
  const save = async () => { if (await app.run("save_category", { name, category_id: category.id, keywords: words.split(",").map((w) => w.trim()).filter(Boolean).join(",") })) done(); };
  return html`<section class="card"><h2 style="font-size:17px">Edit ${category.name}</h2>
    <label class="f">Name<input class="i" value=${name} onInput=${(e) => setName(e.target.value)} /></label>
    <label class="f">Words that suggest this category<input class="i" value=${words} onInput=${(e) => setWords(e.target.value)} /></label>
    ${sure ? html`<div>Delete ${category.name}? Its expenses stay, with no category. Its budgets go.</div>
      <div style="display:flex;gap:8px"><button type="button" class="b" onClick=${() => app.run("delete_category", { category_id: category.id })}>Delete category</button><button type="button" class="b n" onClick=${() => setSure(false)}>Keep it</button></div>`
      : html`<div style="display:flex;gap:8px"><button type="button" class="b p" onClick=${save}>Save</button><button type="button" class="b n" onClick=${done}>Cancel</button>
      <button type="button" class="b n mut" style="margin-left:auto" onClick=${() => setSure(true)}>Delete</button></div>`}</section>`;
}

// --- recurring -----------------------------------------------------------------

function Recurring({ s, app }) {
  const month = addMonths(s.selected.month, s.selected.span - 1);
  const total = s.recurring.reduce((n, r) => n + r.amount_cents, 0);
  const [name, setName] = useState("");
  const [amount, setAmount] = useState("");
  const add = async () => {
    if ((name.trim() || amount.trim()) && await app.run("add_recurring", { name, amount, month })) { setName(""); setAmount(""); }
  };
  const row = (r, from) => html`<tr key=${r.id}><th scope="row">${r.name}${from && html` <span class="small mut" style="font-weight:400">from ${monthTitle(r.start_month)}</span>`}</th>
    <td><${Field} class="strong" style="width:130px" inputmode="decimal" aria-label=${`Monthly amount for ${r.name}`} value=${plain(r.amount_cents)} save=${(v) => app.run("change_recurring", { id: r.id, amount: v, month: from ? r.start_month : month })} /></td>
    <td class="r">${money(r.amount_cents * 12, 0)}</td><td class="r"><button type="button" class="b n tight" aria-label=${`Stop ${r.name}`} onClick=${() => app.stopRecurring(r, from ? r.start_month : month)}>Stop</button></td></tr>`;
  return html`<div class="row">
    <section class="card w7"><div><h1>Recurring in ${monthTitle(month)}</h1><div class="mut">Counted every month for you. New prices, additions and stops apply from ${monthTitle(month)} on.</div></div>
      ${s.recurring.length + s.upcoming.length > 0 && html`<div class="scroll"><table style="min-width:520px"><thead><tr><th scope="col" style="width:42%">Expense</th><th scope="col" style="width:24%">Monthly</th><th scope="col" class="r" style="width:20%">Per year</th><th scope="col" style="width:14%"></th></tr></thead>
        <tbody>${s.recurring.map((r) => row(r, false))}${s.upcoming.map((r) => row(r, true))}</tbody></table></div>`}
      <div class="row" style="gap:8px"><input class="i" style="flex:1 1 180px;width:auto" aria-label="New recurring expense" placeholder="Name" value=${name} onInput=${(e) => setName(e.target.value)} onKeyDown=${(e) => e.key === "Enter" && add()} />
        <input class="i" style="width:160px" inputmode="decimal" aria-label="Monthly amount" placeholder="Monthly amount" value=${amount} onInput=${(e) => setAmount(e.target.value)} onKeyDown=${(e) => e.key === "Enter" && add()} />
        <button type="button" class="b p" onClick=${add}>Add recurring</button></div></section>
    <section class="card deep w5" style="gap:0;align-self:flex-start"><div style="font-size:48px;font-weight:600;letter-spacing:-.04em;line-height:1.1">${money(total)}</div><div class="mut">every month before you buy anything</div>
        <div class="row" style="gap:12px 32px;margin-top:20px"><div><div style="font-size:20px;font-weight:600">${s.selected.income_cents > 0 ? Math.round(total * s.selected.span / s.selected.income_cents * 100) + "%" : "No income"}</div><div class="small mut">${s.selected.income_cents > 0 ? "of" : "in"} ${monthName(month)}${s.selected.income_cents > 0 ? " income" : ""}</div></div>
          <div><div style="font-size:20px;font-weight:600">${money(total * 12, 0)}</div><div class="small mut">per year</div></div></div></section></div>`;
}

// --- terms ---------------------------------------------------------------------

function Terms({ s, app, view }) {
  const names = [...new Set(s.months.map((m) => m.term).filter(Boolean))];
  return html`<${Plan} s=${s} app=${app} />
    <div class="row">
      <section class="card" style="flex:5 1 480px"><div class="head"><div><h2>Every term so far</h2><div class="mut">Pick one to see its months.</div></div><button type="button" class="b n outline" aria-pressed=${view.leave_out} onClick=${() => app.show({ leave_out: !view.leave_out })}>Leave out expenses over $500</button></div>
        <div class="scroll"><table style="min-width:540px"><thead><tr><th scope="col" style="width:32%">Term</th>${["Income", "Spending", "Per month", "Savings"].map((h) => html`<th scope="col" class="r" style="width:17%">${h}</th>`)}</tr></thead>
          <tbody>${[...s.terms].reverse().map((t) => html`<tr key=${t.first_month}><th scope="row" style="padding-left:0"><button type="button" class="b n pick" aria-pressed=${t.first_month === s.term.first_month} onClick=${() => app.pickMonth(t.entries.at(-1))}>${termName(t.term)}<br /><small>${t.first_month === t.last_month ? monthShort(t.first_month) : `${monthShort(t.first_month)} to ${monthShort(t.last_month)}`}</small></button></th>
            <td class="r">${money(t.income_cents, 0)}</td><td class="r">${money(t.spending_cents, 0)}</td><td class="r">${money(t.spending_per_month_cents, 0)}</td><td class=${"r " + tone(t.savings_cents)}><b>${signed(t.savings_cents, 0)}</b></td></tr>`)}</tbody></table></div></section>
      <section class="card" style="flex:7 1 620px"><div><h2>${termName(s.term.term)}, month by month</h2><div class="mut">Type income, term and comments. Spending and savings fill themselves in.</div></div>
        <datalist id="terms">${names.map((n) => html`<option value=${n} />`)}</datalist>
        <div class="scroll"><table class="snug" style="min-width:680px"><thead><tr><th scope="col" style="width:14%">Month</th><th scope="col" style="width:16%">Income</th><th scope="col" class="r" style="width:15%">Spending</th><th scope="col" class="r" style="width:16%">Savings</th><th scope="col" style="width:20%">Term</th><th scope="col" style="width:19%">Comment</th></tr></thead>
          <tbody>${s.months.filter((m) => s.term.entries.includes(m.month)).map((m) => {
            const save = (key) => (v) => app.run("update_month", { month: m.month, changes: { [key]: v } });
            return html`<tr key=${m.month}><th scope="row" style="white-space:nowrap">${m.span > 1 ? entryTitle(m, true).replace(/ \d+$/, "") : monthShort(m.month)}</th>
              <td><${Field} inputmode="decimal" aria-label=${`Income for ${entryTitle(m)}`} value=${plain(m.income_cents)} save=${(v) => save("income")(v || "0")} /></td><td class="r">${money(m.spending_cents)}</td><td class=${"r " + tone(m.savings_cents)}><b>${signed(m.savings_cents)}</b></td>
              <td><${Field} list="terms" aria-label=${`Term for ${entryTitle(m)}`} placeholder="Term" value=${m.term} save=${save("term")} /></td><td><${Field} aria-label=${`Comment for ${entryTitle(m)}`} placeholder="Comment" value=${m.comment} save=${save("comment")} /></td></tr>`;
          })}</tbody></table></div></section>
    </div>`;
}

function Plan({ s, app }) {
  const p = s.plan;
  const [drag, setDrag] = useState(null);
  const save = (key) => (v) => app.run("save_plan", { [key]: v });
  const [big, label] = planHeadline(p);
  const high = Math.max(0, ...p.months.map((m) => m.end_cents)), low = Math.min(0, ...p.months.map((m) => m.end_cents));
  const k = 130 / (high - low || 1), zero = high * k;
  const spending = drag ?? p.spending_cents / 100;
  const last = p.months.at(-1).month;
  return html`<div class="row">
    <section class="card w5"><div><h1>Plan ${p.name}</h1><div class="mut">${monthName(p.first_month)} to ${monthTitle(last)}</div></div>
      <div class="grid2" style="gap:12px">
        <label class="f">Name<${Field} class="strong" value=${p.name} save=${save("name")} /></label>
        <label class="f">First month<input class="i strong" type="month" value=${p.first_month} onChange=${(e) => e.target.value && save("first_month")(e.target.value)} /></label>
        <label class="f">Length<select class="i strong" value=${p.month_count} onChange=${(e) => save("month_count")(+e.target.value)}>${Array.from({ length: 12 }, (_, i) => html`<option value=${i + 1}>${count(i + 1, "month")}</option>`)}</select></label>
        <label class="f">Money you start with<${Field} class="strong" inputmode="decimal" value=${p.start} save=${save("start")} /></label>
        <label class="f">Income per month<${Field} class="strong" inputmode="decimal" value=${p.income} save=${save("income")} /></label>
        <label class="f">Tuition and one-time costs<${Field} class="strong" inputmode="decimal" value=${p.one_time} save=${save("one_time")} /></label></div>
      <label><span style="display:flex;justify-content:space-between"><span>Spending per month</span><b>${money(spending * 100, 0)}</b></span>
        <input type="range" min="500" max=${Math.max(5000, Math.ceil(spending / 1000) * 1000)} step="10" value=${spending} onInput=${(e) => setDrag(+e.target.value)}
          onChange=${async (e) => { await save("spending")(e.target.value); setDrag(null); }} /></label></section>
    <section class="card deep w7" style="gap:20px;justify-content:space-between"><div><div style="font-size:clamp(36px,4vw,56px);font-weight:600;letter-spacing:-.04em;line-height:1.05">${big}</div><div class="mut" style="margin-top:6px">${label}</div></div>
      <div class="balance">${p.months.map((m) => html`<div key=${m.month}><span class="zero" style=${`top:${zero}px`}></span>
        <span class="fill" style=${`top:${m.end_cents >= 0 ? zero - m.end_cents * k : zero + 1}px;height:${Math.max(2, Math.abs(m.end_cents) * k)}px;background:${m.end_cents >= 0 ? "#5b97f5" : "#e8743b"};border-radius:${m.end_cents >= 0 ? "4px 4px 0 0" : "0 0 4px 4px"}`}></span>
        <span class="lab"><b>${money(m.end_cents, 0)}</b><br />end of ${p.months.length > 5 ? monthName(m.month).slice(0, 3) : monthName(m.month)}</span></div>`)}</div></section></div>`;
}
