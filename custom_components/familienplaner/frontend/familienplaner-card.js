/* Familienplaner Card – Tages- und Wochenplan pro Person (Home Assistant) */
const FP_CARD_VERSION = "0.1.1";

const FP_I18N = {
  de: {
    day: "Tag",
    week: "Woche",
    today: "Heute",
    prev_day: "Vorheriger Tag",
    next_day: "Nächster Tag",
    prev_week: "Vorherige Woche",
    next_week: "Nächste Woche",
    all_day: "Ganztägig",
    wk: "KW",
    today_rest: "Heute noch",
    day_events: "Termine",
    unassigned: "Nicht zugeordnet",
    assign_to: "Zuordnen zu (legt Regel an):",
    following_day: "Folgetag",
    no_events: "Keine Termine",
    no_persons:
      "Noch keine Personen angelegt. Einstellungen → Geräte & Dienste → Familienplaner → Konfigurieren → Personen.",
    no_calendars: "Keine Kalender ausgewählt. Einstellungen → Geräte & Dienste → Familienplaner → Konfigurieren.",
    loading: "Lädt …",
    error: "Fehler beim Laden",
    n_events: (n) => (n === 1 ? "1 Termin" : `${n} Termine`),
    more: (n) => `+${n} weitere`,
  },
  en: {
    day: "Day",
    week: "Week",
    today: "Today",
    prev_day: "Previous day",
    next_day: "Next day",
    prev_week: "Previous week",
    next_week: "Next week",
    all_day: "All day",
    wk: "W",
    today_rest: "Still today",
    day_events: "Events",
    unassigned: "Unassigned",
    assign_to: "Assign to (creates a rule):",
    following_day: "Next day",
    no_events: "No events",
    no_persons:
      "No people yet. Settings → Devices & services → Familienplaner → Configure → People.",
    no_calendars: "No calendars selected. Settings → Devices & services → Familienplaner → Configure.",
    loading: "Loading …",
    error: "Failed to load",
    n_events: (n) => (n === 1 ? "1 event" : `${n} events`),
    more: (n) => `+${n} more`,
  },
};

const fpEsc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fpPad = (n) => String(n).padStart(2, "0");
const fpHM = (d) => `${fpPad(d.getHours())}:${fpPad(d.getMinutes())}`;
const fpStartOfDay = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate());
const fpAddDays = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
const fpSameDay = (a, b) =>
  a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();
const fpDateOnly = (s) => {
  const [y, m, d] = s.split("-").map(Number);
  return new Date(y, m - 1, d);
};
const fpKey = (d) => `${d.getFullYear()}-${fpPad(d.getMonth() + 1)}-${fpPad(d.getDate())}`;
const fpMonday = (d) => fpAddDays(fpStartOfDay(d), -((d.getDay() + 6) % 7));
const fpIsoWeek = (d) => {
  const t = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()));
  const dayNum = t.getUTCDay() || 7;
  t.setUTCDate(t.getUTCDate() + 4 - dayNum);
  const yearStart = new Date(Date.UTC(t.getUTCFullYear(), 0, 1));
  return Math.ceil(((t - yearStart) / 86400000 + 1) / 7);
};
const fpColor = (c) => (/^#[0-9a-f]{3,8}$/i.test(c || "") ? c : "#6B7280");

class FamilienplanerCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._date = fpStartOfDay(new Date());
    this._view = "day";
    this._persons = [];
    this._events = [];
    this._loading = false;
    this._error = null;
    this._token = 0;
    this._loadedKey = null;
    this._timers = [];
    this.shadowRoot.addEventListener("click", (ev) => this._onClick(ev));
  }

  static getStubConfig() {
    return { type: "custom:familienplaner-card", view: "day" };
  }

  setConfig(config) {
    this._cfg = {
      view: "day",
      start_hour: 7,
      end_hour: 21,
      hour_height: 48,
      show_sidebar: true,
      week_max_items: 4,
      ...config,
    };
    this._cfg.start_hour = Math.max(0, Math.min(22, Number(this._cfg.start_hour)));
    this._cfg.end_hour = Math.max(this._cfg.start_hour + 1, Math.min(24, Number(this._cfg.end_hour)));
    this._view = this._cfg.view === "week" ? "week" : "day";
    // Unveränderte Konfiguration (z. B. Einbettung in andere Dashboards) löst kein Neuladen aus
    const sig = JSON.stringify(this._cfg);
    if (sig === this._cfgSig && this._loadedKey) return;
    this._cfgSig = sig;
    this._loadedKey = null;
    if (this._hass) this._load();
    else this._render();
  }

  set hass(hass) {
    const first = !this._hass;
    this._hass = hass;
    if (first) {
      this._lang = this._language();
      this._load();
    }
  }

  connectedCallback() {
    this._timers.push(setInterval(() => this._render(), 60000));
    this._timers.push(setInterval(() => this._load(true), 300000));
    // Wird die Karte nur umgehängt, genügen frische Daten (< 5 min) ohne erneuten Abruf
    const fresh = this._loadedAt && Date.now() - this._loadedAt < 300000;
    if (this._hass) {
      if (fresh && this._loadedKey) this._render();
      else this._load(true);
    }
  }

  disconnectedCallback() {
    this._timers.forEach(clearInterval);
    this._timers = [];
  }

  getCardSize() {
    return 12;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  _language() {
    return this._hass?.locale?.language || this._hass?.language || "de";
  }

  _t() {
    return String(this._language()).startsWith("de") ? FP_I18N.de : FP_I18N.en;
  }

  // ---- Daten ---------------------------------------------------------------

  _range() {
    if (this._view === "week") {
      const mon = fpMonday(this._date);
      return [mon, fpAddDays(mon, 7)];
    }
    return [this._date, fpAddDays(this._date, 2)];
  }

  async _load(force = false) {
    if (!this._hass || !this._cfg) return;
    const [start, end] = this._range();
    const key = `${this._view}|${fpKey(start)}`;
    if (!force && key === this._loadedKey) {
      this._render();
      return;
    }
    const token = ++this._token;
    this._loading = true;
    this._render();
    try {
      const res = await this._hass.callWS({
        type: "familienplaner/events",
        start: start.toISOString(),
        end: end.toISOString(),
      });
      if (token !== this._token) return;
      this._persons = res.persons || [];
      this._events = (res.events || []).map((e) => this._normalize(e));
      this._error = null;
      this._loadedKey = key;
      this._loadedAt = Date.now();
    } catch (err) {
      if (token !== this._token) return;
      this._error = err?.message || this._t().error;
    }
    this._loading = false;
    this._render();
  }

  _normalize(e) {
    if (e.all_day) {
      return { ...e, s: fpDateOnly(e.start), e: fpAddDays(fpDateOnly(e.end), 1) };
    }
    const s = new Date(e.start);
    let en = new Date(e.end);
    if (!(en > s)) en = new Date(s.getTime() + 30 * 60000);
    return { ...e, s, e: en };
  }

  _visiblePersons() {
    const filter = this._cfg?.persons;
    if (Array.isArray(filter) && filter.length) {
      return filter.map((id) => this._persons.find((p) => p.id === id)).filter(Boolean);
    }
    return this._persons;
  }

  _eventsOn(day) {
    const a = fpStartOfDay(day);
    const b = fpAddDays(a, 1);
    return this._events.filter((e) => e.s < b && e.e > a);
  }

  _personById(id) {
    return this._persons.find((p) => p.id === id);
  }

  // ---- Aktionen ----------------------------------------------------------------

  _onClick(ev) {
    const el = ev.target.closest("[data-action]");
    if (!el) return;
    const action = el.dataset.action;
    const step = this._view === "week" ? 7 : 1;
    switch (action) {
      case "prev":
        this._date = fpAddDays(this._date, -step);
        this._load();
        break;
      case "next":
        this._date = fpAddDays(this._date, step);
        this._load();
        break;
      case "today":
        this._date = fpStartOfDay(new Date());
        this._load();
        break;
      case "view":
        this._view = el.dataset.view === "week" ? "week" : "day";
        this._load();
        break;
      case "goto":
        this._date = fpDateOnly(el.dataset.date);
        this._view = "day";
        this._load();
        break;
      case "assign":
        this._assign(el.dataset.eid, el.dataset.pid);
        break;
      default:
    }
  }

  async _assign(eventId, personId) {
    const event = this._events.find((e) => e.id === eventId);
    if (!event || !personId) return;
    try {
      await this._hass.callWS({
        type: "familienplaner/add_rule",
        field: "summary",
        operator: "equals",
        pattern: event.summary,
        persons: [personId],
      });
      this._loading = true;
      this._render();
      setTimeout(() => this._load(true), 1500);
    } catch (err) {
      this._error = err?.message || this._t().error;
      this._render();
    }
  }

  // ---- Rendering -----------------------------------------------------------------

  _render() {
    if (!this._cfg) return;
    const t = this._t();
    const scroller = this.shadowRoot.querySelector(".scroll");
    const scrollLeft = scroller ? scroller.scrollLeft : 0;

    let body;
    const persons = this._visiblePersons();
    if (!this._hass) {
      body = `<div class="empty">${t.loading}</div>`;
    } else if (this._error) {
      body = `<div class="empty error">${fpEsc(this._error)}</div>`;
    } else if (!this._loadedKey && this._loading) {
      body = `<div class="empty">${t.loading}</div>`;
    } else if (!persons.length) {
      body = `<div class="empty">${t.no_persons}</div>`;
    } else {
      body = this._view === "week" ? this._renderWeek(persons) : this._renderDay(persons);
    }

    this.shadowRoot.innerHTML = `<style>${FP_STYLE}</style>
      <ha-card><div class="fp" style="--hh:${this._cfg.hour_height}px">
        ${this._renderHeader()}
        ${body}
      </div></ha-card>`;

    const newScroller = this.shadowRoot.querySelector(".scroll");
    if (newScroller) newScroller.scrollLeft = scrollLeft;
  }

  _fmt(opts) {
    return new Intl.DateTimeFormat(this._language(), opts);
  }

  _renderHeader() {
    const t = this._t();
    const d = this._date;
    let eyebrow;
    let title;
    if (this._view === "week") {
      const mon = fpMonday(d);
      const sun = fpAddDays(mon, 6);
      eyebrow = `${t.wk} ${fpIsoWeek(mon)}`;
      const f1 = this._fmt({ day: "numeric", month: mon.getMonth() === sun.getMonth() ? undefined : "long" });
      const f2 = this._fmt({ day: "numeric", month: "long", year: "numeric" });
      title = `${f1.format(mon)}–${f2.format(sun)}`;
    } else {
      eyebrow = `${this._fmt({ weekday: "long" }).format(d)} · ${t.wk} ${fpIsoWeek(d)}`;
      title = this._fmt({ day: "numeric", month: "long", year: "numeric" }).format(d);
    }

    const now = new Date();
    const clock = fpHM(now);
    let weather = "";
    const wEntity = this._cfg.weather_entity && this._hass?.states?.[this._cfg.weather_entity];
    if (wEntity) {
      const cond = this._hass.formatEntityState ? this._hass.formatEntityState(wEntity) : wEntity.state;
      const temp = wEntity.attributes.temperature;
      const unit = wEntity.attributes.temperature_unit || this._hass.config?.unit_system?.temperature || "°C";
      weather = `${fpEsc(cond)}${temp !== undefined ? ` · ${Math.round(temp)} ${fpEsc(unit)}` : ""}`;
    }
    const prevLabel = this._view === "week" ? t.prev_week : t.prev_day;
    const nextLabel = this._view === "week" ? t.next_week : t.next_day;
    const chevL = `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M15 6l-6 6 6 6"/></svg>`;
    const chevR = `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 6l6 6-6 6"/></svg>`;

    return `<header>
      <div class="titles"><div class="eyebrow">${fpEsc(eyebrow)}</div><h1>${fpEsc(title)}</h1></div>
      <div class="controls">
        <div class="nav">
          <button class="icon" data-action="prev" aria-label="${prevLabel}">${chevL}</button>
          <button class="primary" data-action="today">${t.today}</button>
          <button class="icon" data-action="next" aria-label="${nextLabel}">${chevR}</button>
        </div>
        <div class="seg" role="group">
          <button data-action="view" data-view="day" aria-pressed="${this._view === "day"}">${t.day}</button>
          <button data-action="view" data-view="week" aria-pressed="${this._view === "week"}">${t.week}</button>
        </div>
        <div class="clock"><div class="time">${clock}</div>${weather ? `<div class="weather">${weather}</div>` : ""}</div>
      </div>
    </header>${this._loading && this._loadedKey ? `<div class="bar" aria-hidden="true"></div>` : ""}`;
  }

  _personHead(p, count) {
    const t = this._t();
    return `<div class="phead" style="--c:${fpColor(p.color)}">
      <div class="avatar">${fpEsc(p.initial || p.name[0] || "?")}</div>
      <div><div class="pname">${fpEsc(p.name)}</div><div class="psub">${t.n_events(count)}</div></div>
    </div>`;
  }

  // ---- Tagesansicht ----------------------------------------------------------------------

  _renderDay(persons) {
    const t = this._t();
    const day = this._date;
    const dayStart = fpStartOfDay(day);
    const sh = this._cfg.start_hour;
    const eh = this._cfg.end_hour;
    const hh = this._cfg.hour_height;
    const total = (eh - sh) * hh;
    const dayEvents = this._eventsOn(day);
    const cols = `var(--gut) repeat(${persons.length}, minmax(140px, 1fr))`;

    const perPerson = persons.map((p) => dayEvents.filter((e) => e.persons.includes(p.id)));

    const heads = persons.map((p, i) => this._personHead(p, perPerson[i].length)).join("");

    const allDay = persons
      .map((p, i) => {
        const items = perPerson[i]
          .filter((e) => e.all_day)
          .map((e) => `<div class="chip" style="--c:${fpColor(p.color)}" title="${fpEsc(e.summary)}">${fpEsc(e.summary)}</div>`)
          .join("");
        return `<div class="acell">${items}</div>`;
      })
      .join("");

    const hourLabels = [];
    for (let h = sh; h < eh; h++) hourLabels.push(`<div class="hl" style="top:${(h - sh) * hh}px">${fpPad(h)}:00</div>`);

    const columns = persons
      .map((p, i) => {
        const items = perPerson[i]
          .filter((e) => !e.all_day)
          .map((e) => {
            const a = Math.max((e.s - dayStart) / 60000, sh * 60);
            let b = Math.min((e.e - dayStart) / 60000, eh * 60);
            if ((e.e - dayStart) / 60000 <= sh * 60 || (e.s - dayStart) / 60000 >= eh * 60) return null;
            b = Math.max(b, a + 25);
            return { e, a, b };
          })
          .filter(Boolean);
        this._lanes(items);
        const html = items
          .map(({ e, a, b, lane, lanes }) => {
            const top = ((a - sh * 60) / 60) * hh + 1;
            const height = Math.max(((b - a) / 60) * hh - 2, 16);
            const compact = height < 40;
            const w = 100 / lanes;
            const time = `${fpHM(e.s)}–${fpHM(e.e)}`;
            const meta = e.location ? `${time} · ${fpEsc(e.location)}` : time;
            const tip = `${e.summary} (${time}${e.location ? ", " + e.location : ""})`;
            return `<div class="ev${compact ? " compact" : ""}" style="--c:${fpColor(p.color)};top:${top}px;height:${height}px;left:calc(${lane * w}% + 4px);width:calc(${w}% - 8px)" title="${fpEsc(tip)}">
              <span class="t">${fpEsc(e.summary)}</span><span class="m">${compact ? fpHM(e.s) : meta}</span></div>`;
          })
          .join("");
        return `<div class="col" style="height:${total}px">${html}</div>`;
      })
      .join("");

    let nowLine = "";
    const now = new Date();
    if (fpSameDay(now, day)) {
      const m = (now - dayStart) / 60000;
      if (m >= sh * 60 && m <= eh * 60) {
        nowLine = `<div class="now" style="top:${((m - sh * 60) / 60) * hh}px"></div>`;
      }
    }

    const planner = `<section class="planner"><div class="scroll"><div class="inner" style="min-width:calc(56px + ${persons.length} * 140px)">
      <div class="row heads" style="grid-template-columns:${cols}"><div></div>${heads}</div>
      <div class="row allday" style="grid-template-columns:${cols}"><div class="gl">${t.all_day}</div>${allDay}</div>
      <div class="row body" style="grid-template-columns:${cols}">
        <div class="gutter" style="height:${total}px">${hourLabels.join("")}</div>${columns}${nowLine}
      </div>
    </div></div></section>`;

    return `<div class="main">${planner}${this._cfg.show_sidebar ? this._renderSidebar(persons, dayEvents) : ""}</div>`;
  }

  _lanes(items) {
    items.sort((x, y) => x.a - y.a || y.b - x.b);
    let cluster = [];
    let clusterEnd = -1;
    const flush = () => {
      const laneEnds = [];
      cluster.forEach((it) => {
        let lane = laneEnds.findIndex((end) => end <= it.a);
        if (lane === -1) {
          lane = laneEnds.length;
          laneEnds.push(it.b);
        } else {
          laneEnds[lane] = it.b;
        }
        it.lane = lane;
      });
      cluster.forEach((it) => (it.lanes = laneEnds.length));
      cluster = [];
    };
    items.forEach((it) => {
      if (cluster.length && it.a >= clusterEnd) {
        flush();
        clusterEnd = -1;
      }
      cluster.push(it);
      clusterEnd = Math.max(clusterEnd, it.b);
    });
    if (cluster.length) flush();
  }

  _renderSidebar(persons, dayEvents) {
    const t = this._t();
    const now = new Date();
    const isToday = fpSameDay(now, this._date);

    let list = [...dayEvents].sort((x, y) => (x.all_day === y.all_day ? x.s - y.s : x.all_day ? -1 : 1));
    if (isToday) list = list.filter((e) => e.e > now && e.persons.length);
    else list = list.filter((e) => e.persons.length);
    list = list.slice(0, 7);

    const items = list
      .map((e) => {
        const ps = e.persons.map((id) => this._personById(id)).filter(Boolean);
        const dots = ps.map((p) => `<span class="dot" style="--c:${fpColor(p.color)}"></span>`).join("");
        const time = e.all_day ? t.all_day : fpHM(e.s);
        return `<li><span class="dots">${dots}</span><span class="tm">${time}</span>
          <span class="tx"><span class="tt">${fpEsc(e.summary)}</span><span class="tp">${fpEsc(ps.map((p) => p.name).join(", "))}</span></span></li>`;
      })
      .join("");
    const listCard = `<div class="card side"><h2>${isToday ? t.today_rest : t.day_events}</h2>
      ${items ? `<ul class="list">${items}</ul>` : `<div class="muted">${t.no_events}</div>`}</div>`;

    // Nicht zugeordnet (aktueller Tag + Folgetag)
    const unassigned = this._events
      .filter((e) => !e.persons.length && e.e > now)
      .sort((x, y) => x.s - y.s)
      .slice(0, 4);
    const dateFmt = this._fmt({ weekday: "short", day: "numeric", month: "short" });
    const un = unassigned
      .map((e) => {
        const when = e.all_day ? `${dateFmt.format(e.s)} · ${t.all_day}` : `${dateFmt.format(e.s)} · ${fpHM(e.s)}`;
        const btns = this._persons
          .map(
            (p) =>
              `<button class="pbtn" style="--c:${fpColor(p.color)}" data-action="assign" data-eid="${fpEsc(e.id)}" data-pid="${fpEsc(p.id)}">${fpEsc(p.name)}</button>`
          )
          .join("");
        return `<div class="un"><div class="tt">${fpEsc(e.summary)}</div><div class="muted">${fpEsc(when)}</div>
          <div class="muted small">${t.assign_to}</div><div class="pbtns">${btns}</div></div>`;
      })
      .join("");
    const unCard = unassigned.length
      ? `<div class="card side"><div class="sh"><h2>${t.unassigned}</h2><span class="badge">${unassigned.length}</span></div>${un}</div>`
      : "";

    // Folgetag-Zähler
    const next = fpAddDays(this._date, 1);
    const nextEvents = this._eventsOn(next);
    const counts = persons
      .map((p) => {
        const n = nextEvents.filter((e) => e.persons.includes(p.id)).length;
        return `<div class="count" style="--c:${fpColor(p.color)}"><div class="n">${n}</div><div class="l">${fpEsc(p.name)}</div></div>`;
      })
      .join("");
    const nextCard = `<div class="card side"><div class="sh"><h2>${t.following_day}</h2><span class="muted">${fpEsc(
      this._fmt({ weekday: "short", day: "numeric", month: "short" }).format(next)
    )}</span></div><div class="counts">${counts}</div></div>`;

    return `<aside class="sidebar">${listCard}${unCard}${nextCard}</aside>`;
  }

  // ---- Wochenansicht ----------------------------------------------------------------------

  _renderWeek(persons) {
    const t = this._t();
    const mon = fpMonday(this._date);
    const days = Array.from({ length: 7 }, (_, i) => fpAddDays(mon, i));
    const today = new Date();
    const cols = `150px repeat(7, minmax(110px, 1fr))`;
    const wd = this._fmt({ weekday: "short" });

    const head = days
      .map((d) => {
        const isToday = fpSameDay(d, today);
        const weekend = d.getDay() === 0 || d.getDay() === 6;
        return `<button class="dhead${weekend ? " we" : ""}${isToday ? " today" : ""}" data-action="goto" data-date="${fpKey(d)}">
          <span class="wd">${fpEsc(wd.format(d))}</span><span class="dn">${d.getDate()}</span></button>`;
      })
      .join("");

    const max = Number(this._cfg.week_max_items) || 4;
    const rows = persons
      .map((p) => {
        const mine = this._events.filter((e) => e.persons.includes(p.id));
        const cells = days
          .map((d) => {
            const items = mine
              .filter((e) => e.s < fpAddDays(d, 1) && e.e > d)
              .sort((x, y) => (x.all_day === y.all_day ? x.s - y.s : x.all_day ? -1 : 1));
            const shown = items.slice(0, items.length > max ? max - 1 : max);
            const chips = shown
              .map(
                (e) =>
                  `<div class="chip" style="--c:${fpColor(p.color)}" title="${fpEsc(e.summary)}">${
                    e.all_day ? "" : `<b>${fpHM(e.s)}</b> `
                  }${fpEsc(e.summary)}</div>`
              )
              .join("");
            const more = items.length > shown.length ? `<div class="more">${t.more(items.length - shown.length)}</div>` : "";
            const weekend = d.getDay() === 0 || d.getDay() === 6;
            return `<div class="wcell${weekend ? " we" : ""}${fpSameDay(d, today) ? " today" : ""}">${chips}${more}</div>`;
          })
          .join("");
        return `<div class="row wrow" style="grid-template-columns:${cols}">
          <div class="wperson" style="--c:${fpColor(p.color)}"><div class="avatar">${fpEsc(p.initial || "?")}</div>
            <div><div class="pname">${fpEsc(p.name)}</div><div class="psub">${t.n_events(mine.filter((e) => days.some((d) => e.s < fpAddDays(d, 1) && e.e > d)).length)}</div></div></div>
          ${cells}</div>`;
      })
      .join("");

    return `<section class="planner week"><div class="scroll"><div class="inner" style="min-width:calc(150px + 7 * 110px)">
      <div class="row" style="grid-template-columns:${cols}"><div></div>${head}</div>
      ${rows}
    </div></div></section>`;
  }
}

const FP_STYLE = `
:host { display: block; }
ha-card { overflow: hidden; }
.fp {
  --gut: 56px;
  --ink: var(--primary-text-color, #1b2430);
  --muted: var(--secondary-text-color, #55606e);
  --line: var(--divider-color, #e3e8ee);
  --bg: var(--card-background-color, #fff);
  --soft: var(--secondary-background-color, #eef1f5);
  --radius: 14px;
  padding: 16px;
  color: var(--ink);
  container-type: inline-size;
  box-sizing: border-box;
}
button { font: inherit; color: inherit; cursor: pointer; }
header { display: flex; flex-wrap: wrap; gap: 12px 24px; align-items: center; justify-content: space-between; margin-bottom: 14px; }
.eyebrow { font-size: 14px; font-weight: 600; color: var(--muted); }
h1 { margin: 0; font-size: 30px; line-height: 1.1; font-weight: 800; letter-spacing: -0.4px; }
.controls { display: flex; flex-wrap: wrap; align-items: center; gap: 12px 20px; }
.nav { display: flex; gap: 8px; align-items: center; }
.nav button { height: 44px; border: none; border-radius: 14px; background: var(--soft); display: flex; align-items: center; justify-content: center; }
.nav .icon { width: 44px; }
.nav .primary { padding: 0 18px; font-weight: 700; background: var(--primary-text-color, #1b2430); color: var(--bg); }
.seg { display: flex; gap: 4px; padding: 4px; background: var(--soft); border-radius: 16px; }
.seg button { height: 44px; padding: 0 18px; border: none; border-radius: 12px; background: transparent; font-weight: 600; color: var(--muted); }
.seg button[aria-pressed="true"] { background: var(--bg); color: var(--ink); font-weight: 700; box-shadow: 0 1px 3px rgba(0,0,0,.2); }
.clock { text-align: right; }
.clock .time { font-size: 30px; line-height: 1.1; font-weight: 800; }
.clock .weather { font-size: 13px; font-weight: 600; color: var(--muted); }
.bar { height: 3px; margin: -8px 0 10px; border-radius: 2px; background: linear-gradient(90deg, transparent, var(--primary-color, #03a9f4), transparent); background-size: 200% 100%; animation: fp-load 1s linear infinite; }
@keyframes fp-load { from { background-position: 200% 0; } to { background-position: -200% 0; } }
.empty { padding: 40px 16px; text-align: center; color: var(--muted); }
.empty.error { color: var(--error-color, #c0392b); }

.main { display: flex; gap: 14px; align-items: flex-start; }
.planner { flex: 1; min-width: 0; border: 1px solid var(--line); border-radius: 18px; overflow: hidden; background: var(--bg); }
.scroll { overflow-x: auto; }
.row { display: grid; }
.heads, .allday { border-bottom: 1px solid var(--line); }
.phead, .wperson { display: flex; align-items: center; gap: 10px; padding: 10px 12px; border-left: 1px solid var(--line); min-width: 0; }
.wperson { border-left: none; }
.avatar { flex: none; width: 36px; height: 36px; box-sizing: border-box; border-radius: 50%; border: 2px solid var(--c); background: color-mix(in srgb, var(--c) 22%, var(--bg)); display: flex; align-items: center; justify-content: center; font-weight: 800; }
.pname { font-weight: 800; font-size: 16px; line-height: 1.2; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.psub { font-size: 12px; color: var(--muted); }
.gl { font-size: 11px; font-weight: 600; color: var(--muted); display: flex; align-items: center; justify-content: flex-end; padding-right: 8px; }
.acell { border-left: 1px solid var(--line); padding: 4px 6px; display: flex; flex-direction: column; gap: 3px; min-height: 36px; justify-content: center; }
.chip { box-sizing: border-box; border-radius: 8px; padding: 4px 8px; font-size: 12px; font-weight: 600; line-height: 1.3; background: color-mix(in srgb, var(--c) 22%, var(--bg)); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.chip b { font-weight: 800; }
.body { position: relative; }
.gutter { position: relative; }
.hl { position: absolute; right: 8px; transform: translateY(2px); font-size: 12px; font-weight: 600; color: var(--muted); }
.col { position: relative; border-left: 1px solid var(--line); background-image: repeating-linear-gradient(to bottom, var(--line) 0, var(--line) 1px, transparent 1px, transparent var(--hh)); }
.ev { position: absolute; box-sizing: border-box; overflow: hidden; border-radius: 10px; padding: 5px 9px; background: color-mix(in srgb, var(--c) 24%, var(--bg)); display: flex; flex-direction: column; gap: 1px; }
.ev .t { font-size: 13px; line-height: 1.2; font-weight: 700; overflow: hidden; text-overflow: ellipsis; }
.ev .m { font-size: 11px; line-height: 1.2; opacity: .85; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.ev.compact { flex-direction: row; align-items: center; gap: 6px; padding: 0 9px; }
.ev.compact .t { white-space: nowrap; font-size: 12px; }
.ev.compact .m { flex: none; }
.now { position: absolute; left: var(--gut); right: 0; height: 2px; background: #c2255c; pointer-events: none; z-index: 2; }
.now::before { content: ""; position: absolute; left: -5px; top: -4px; width: 10px; height: 10px; border-radius: 50%; background: #c2255c; }

.sidebar { width: 320px; flex: none; display: flex; flex-direction: column; gap: 14px; }
.card.side { border: 1px solid var(--line); border-radius: 18px; padding: 16px 18px; background: var(--bg); }
.card h2 { margin: 0 0 8px; font-size: 17px; font-weight: 800; }
.sh { display: flex; align-items: baseline; justify-content: space-between; }
.sh h2 { margin: 0 0 8px; }
.badge { min-width: 22px; height: 22px; box-sizing: border-box; padding: 0 7px; border-radius: 11px; background: var(--primary-text-color, #1b2430); color: var(--bg); font-size: 12px; font-weight: 800; display: inline-flex; align-items: center; justify-content: center; }
.list { list-style: none; margin: 0; padding: 0; }
.list li { display: flex; align-items: center; gap: 10px; min-height: 48px; border-bottom: 1px solid var(--line); }
.list li:last-child { border-bottom: none; }
.dots { display: inline-flex; gap: 3px; width: 14px; flex: none; flex-wrap: wrap; }
.dot { width: 12px; height: 12px; border-radius: 50%; background: var(--c); flex: none; }
.tm { width: 48px; flex: none; font-weight: 800; font-size: 13px; }
.tx { display: flex; flex-direction: column; min-width: 0; }
.tt { font-weight: 700; font-size: 14px; overflow: hidden; text-overflow: ellipsis; }
.tp, .muted { font-size: 12px; color: var(--muted); }
.small { margin-top: 6px; }
.un { padding: 6px 0 10px; }
.pbtns { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 8px; margin-top: 6px; }
.pbtn { min-height: 44px; border: none; border-radius: 12px; background: color-mix(in srgb, var(--c) 24%, var(--bg)); font-weight: 700; }
.counts { display: grid; grid-template-columns: repeat(auto-fit, minmax(60px, 1fr)); gap: 8px; }
.count { border-radius: 12px; background: color-mix(in srgb, var(--c) 22%, var(--bg)); padding: 8px 0; text-align: center; }
.count .n { font-size: 20px; font-weight: 800; line-height: 1.1; }
.count .l { font-size: 12px; font-weight: 600; }

.week .wrow { border-top: 1px solid var(--line); min-height: 130px; }
.week .row:first-child { border-top: none; }
.dhead { border: none; border-left: 1px solid var(--line); background: transparent; display: flex; flex-direction: column; align-items: center; justify-content: center; padding: 8px 0; min-height: 64px; }
.dhead .wd { font-size: 13px; font-weight: 600; color: var(--muted); }
.dhead .dn { font-size: 20px; font-weight: 800; width: 34px; height: 34px; display: flex; align-items: center; justify-content: center; border-radius: 50%; }
.dhead.today .dn { background: var(--primary-text-color, #1b2430); color: var(--bg); }
.dhead.today .wd { color: var(--ink); font-weight: 700; }
.dhead.we, .wcell.we { background: var(--soft); }
.wcell { border-left: 1px solid var(--line); padding: 8px; display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.wcell.today { background: color-mix(in srgb, var(--primary-color, #03a9f4) 8%, var(--bg)); }
.more { font-size: 12px; font-weight: 600; color: var(--muted); padding: 0 4px; }

@container (max-width: 980px) {
  .main { flex-direction: column; }
  .sidebar { width: 100%; }
}
@container (max-width: 520px) {
  h1 { font-size: 24px; }
  .clock { display: none; }
}
`;

if (!customElements.get("familienplaner-card")) {
  customElements.define("familienplaner-card", FamilienplanerCard);
}
window.customCards = window.customCards || [];
if (!window.customCards.some((c) => c.type === "familienplaner-card")) {
  window.customCards.push({
    type: "familienplaner-card",
    name: "Familienplaner",
    description: "Tages- und Wochenplan pro Person aus deinen Kalendern",
    preview: false,
    documentationURL: "https://github.com/SniperWCW/Familienkalender",
  });
}
console.info(`%c FAMILIENPLANER %c v${FP_CARD_VERSION} `, "background:#2F6FDE;color:#fff;font-weight:700", "background:#eee;color:#222");
