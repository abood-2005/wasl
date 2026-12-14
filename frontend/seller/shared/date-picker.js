// Calendar pickers for the seller and admin sites: a day, a range of days
// (optionally with times), a month, or a range of months. No library: the
// CSP only allows the site's own scripts.
//
// Each picker keeps the page's original <input>s, hidden, as the real value
// in their usual format (YYYY-MM-DD, YYYY-MM, YYYY-MM-DDTHH:MM), so forms,
// FormData and code that reads or sets .value keep working. A button shows
// the value and opens the calendar. A range announces one "change" event, on
// its end field, once both ends are set.
//
// The same file is in frontend/seller/shared and frontend/admin/shared: each
// site is published on its own, so they can't share a single copy.

// In Arabic (the seller site's language.js sets window.moodaLanguage): the month names
// used in Iraq, and the arrows swapped for right to left.
const ARABIC = window.moodaLanguage === "ar";
const ARABIC_MONTHS = [
  "كانون الثاني",
  "شباط",
  "آذار",
  "نيسان",
  "أيار",
  "حزيران",
  "تموز",
  "آب",
  "أيلول",
  "تشرين الأول",
  "تشرين الثاني",
  "كانون الأول"
];
const MONTHS = ARABIC
  ? ARABIC_MONTHS
  : ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const MONTH_NAMES = ARABIC
  ? ARABIC_MONTHS
  : [
      "January",
      "February",
      "March",
      "April",
      "May",
      "June",
      "July",
      "August",
      "September",
      "October",
      "November",
      "December"
    ];
const DAY_NAMES = ARABIC
  ? ["الأحد", "الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت"]
  : ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
// Weeks start on Saturday, like the settlement reports' Saturday–Friday week.
const WEEK_START = 6;
const WEEKDAY_HEADS = ARABIC
  ? ["س", "ح", "ن", "ث", "ر", "خ", "ج"]
  : ["Sa", "Su", "Mo", "Tu", "We", "Th", "Fr"];
const NS = "http://www.w3.org/2000/svg";

const pad = (number) => String(number).padStart(2, "0");
const isoDay = (date) => `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
const isoMonth = (date) => `${date.getFullYear()}-${pad(date.getMonth() + 1)}`;
const addDays = (date, days) =>
  new Date(date.getFullYear(), date.getMonth(), date.getDate() + days);
const addMonths = (date, months) => new Date(date.getFullYear(), date.getMonth() + months, 1);
const startOfDay = (date) => new Date(date.getFullYear(), date.getMonth(), date.getDate());
// The same day of another month, or that month's last day (31 Mar → 28 Feb).
function shiftMonthKeepDay(date, months) {
  const lastDay = new Date(date.getFullYear(), date.getMonth() + months + 1, 0).getDate();
  return new Date(date.getFullYear(), date.getMonth() + months, Math.min(date.getDate(), lastDay));
}

function parseDay(text) {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(text ?? "");
  return match ? new Date(Number(match[1]), Number(match[2]) - 1, Number(match[3])) : null;
}
function parseMonth(text) {
  const match = /^(\d{4})-(\d{2})/.exec(text ?? "");
  return match ? new Date(Number(match[1]), Number(match[2]) - 1, 1) : null;
}
const parseTime = (text) => /T(\d{2}:\d{2})/.exec(text ?? "")?.[1] ?? null;

const dayText = (date) => `${date.getDate()} ${MONTHS[date.getMonth()]} ${date.getFullYear()}`;
const monthText = (date) => `${MONTHS[date.getMonth()]} ${date.getFullYear()}`;

function svgIcon(className, paths) {
  const icon = document.createElementNS(NS, "svg");
  icon.setAttribute("viewBox", "0 0 24 24");
  icon.setAttribute("aria-hidden", "true");
  icon.setAttribute("class", className);
  for (const d of paths) {
    const path = document.createElementNS(NS, "path");
    path.setAttribute("d", d);
    icon.append(path);
  }
  return icon;
}

function button(className, text, label) {
  const element = document.createElement("button");
  element.type = "button";
  element.className = className;
  element.textContent = text;
  if (label) element.setAttribute("aria-label", label);
  return element;
}

const KINDS = {
  date: { unit: "day" },
  dateRange: { unit: "day", range: true },
  dateTimeRange: { unit: "day", range: true, time: true },
  month: { unit: "month" },
  monthRange: { unit: "month", range: true }
};

const VALUE = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value");
const DISABLED = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "disabled");

/** One day, in an <input type="date">. */
export function datePicker(input, { placeholder = "Pick a day" } = {}) {
  return createPicker("date", input, null, placeholder);
}

/** A range of days, in two <input type="date"> (or "datetime-local" withTime). */
export function dateRangePicker(start, end, { placeholder = "Pick days", withTime = false } = {}) {
  return createPicker(withTime ? "dateTimeRange" : "dateRange", start, end, placeholder);
}

/** One month, in an <input type="month">. */
export function monthPicker(input, { placeholder = "Pick a month" } = {}) {
  return createPicker("month", input, null, placeholder);
}

/** A range of months, in two <input type="month">. */
export function monthRangePicker(start, end, { placeholder = "Pick months" } = {}) {
  return createPicker("monthRange", start, end, placeholder);
}

function createPicker(kind, start, end, placeholder) {
  const { unit, range = false, time = false } = KINDS[kind];
  const months = unit === "month";
  const parse = months ? parseMonth : parseDay;
  const sources = end ? [start, end] : [start];
  const optional = !start.required;
  const label = start.closest("label");
  const dialogName =
    [...(label?.childNodes ?? [])]
      .filter((node) => node.nodeType === Node.TEXT_NODE)
      .map((node) => node.textContent.trim())
      .join(" ")
      .trim() || placeholder;

  let popover = null;
  let draft = null;
  let view = null; // 1st of the month shown (days), or 1 Jan of the year (months)
  let focusDate = null;
  let hoverDate = null;
  let cells = [];

  // The button goes first, so a click anywhere on the label opens it.
  const trigger = button("dp-trigger", "");
  trigger.setAttribute("aria-haspopup", "dialog");
  trigger.setAttribute("aria-expanded", "false");
  const triggerText = document.createElement("span");
  triggerText.className = "dp-trigger-text";
  trigger.append(
    svgIcon("dp-trigger-icon", ["M4 6.5h16v13H4z", "M4 10.5h16", "M8.5 4v4", "M15.5 4v4"]),
    triggerText
  );
  start.before(trigger);
  for (const source of sources) {
    source.hidden = true;
    source.classList.add("dp-source");
  }

  function committed() {
    return {
      start: parse(start.value),
      end: end ? parse(end.value) : null,
      startTime: time ? parseTime(start.value) : null,
      endTime: time && end ? parseTime(end.value) : null
    };
  }

  function describe(value) {
    const format = months ? monthText : dayText;
    const at = (date, clock) => (clock ? `${format(date)} ${clock}` : format(date));
    if (!range) return value.start ? format(value.start) : "";
    if (value.start && value.end) {
      if (time) return `${at(value.start, value.startTime)} – ${at(value.end, value.endTime)}`;
      if (format(value.start) === format(value.end)) return format(value.end);
      const short =
        value.start.getFullYear() === value.end.getFullYear()
          ? months
            ? MONTHS[value.start.getMonth()]
            : `${value.start.getDate()} ${MONTHS[value.start.getMonth()]}`
          : format(value.start);
      return `${short} – ${format(value.end)}`;
    }
    if (value.start) return `From ${at(value.start, value.startTime)}`;
    if (value.end) return `Until ${at(value.end, value.endTime)}`;
    return "";
  }

  function refresh() {
    const text = describe(committed());
    triggerText.textContent = text || placeholder;
    trigger.classList.toggle("is-empty", !text);
    trigger.disabled = sources.some((source) => DISABLED.get.call(source));
    if (trigger.disabled && popover) close({ restoreFocus: false });
  }

  // Code elsewhere sets .value / .disabled on the original inputs (filling a
  // form to edit, clearing a filter, disabling while loading): keep the
  // button in step with those.
  for (const source of sources) {
    Object.defineProperty(source, "value", {
      configurable: true,
      get() {
        return VALUE.get.call(this);
      },
      set(next) {
        VALUE.set.call(this, next);
        refresh();
      }
    });
    Object.defineProperty(source, "disabled", {
      configurable: true,
      get() {
        return DISABLED.get.call(this);
      },
      set(next) {
        DISABLED.set.call(this, next);
        refresh();
      }
    });
  }
  start.form?.addEventListener("reset", () => setTimeout(refresh));

  function commit(draft) {
    const write = (source, date, clock) => {
      if (!date) {
        source.value = "";
        return;
      }
      const base = months ? isoMonth(date) : isoDay(date);
      source.value = time ? `${base}T${clock}` : base;
    };
    write(start, draft.start, draft.startTime ?? "00:00");
    if (end) write(end, draft.end, draft.endTime ?? "23:59");
    (end ?? start).dispatchEvent(new Event("change", { bubbles: true }));
  }

  // --- The calendar ---------------------------------------------------------

  const sameUnit = (a, b) =>
    Boolean(a && b) && (months ? isoMonth(a) === isoMonth(b) : isoDay(a) === isoDay(b));
  const viewOf = (date) =>
    months ? new Date(date.getFullYear(), 0, 1) : new Date(date.getFullYear(), date.getMonth(), 1);
  const move = (date, steps) => (months ? addMonths(date, steps) : addDays(date, steps));

  function open() {
    if (popover || trigger.disabled) return;
    draft = committed();
    const anchor = draft.start ?? draft.end ?? new Date();
    focusDate = months ? new Date(anchor.getFullYear(), anchor.getMonth(), 1) : startOfDay(anchor);
    view = viewOf(focusDate);
    hoverDate = null;

    popover = document.createElement("div");
    popover.className = "dp-popover";
    popover.setAttribute("role", "dialog");
    popover.setAttribute("aria-label", dialogName);
    popover.addEventListener("keydown", onKeydown);
    // Inside an open dialog (such as the flash sale form), the calendar goes in the dialog:
    // a dialog shows above everything else on the page, so one on the page would be hidden
    // behind it.
    (trigger.closest("dialog[open]") ?? document.body).append(popover);
    build();
    place();

    trigger.setAttribute("aria-expanded", "true");
    document.addEventListener("pointerdown", onOutside, true);
    window.addEventListener("scroll", place, true);
    window.addEventListener("resize", place);
    focusCurrent();
  }

  function close({ restoreFocus = true } = {}) {
    if (!popover) return;
    document.removeEventListener("pointerdown", onOutside, true);
    window.removeEventListener("scroll", place, true);
    window.removeEventListener("resize", place);
    popover.remove();
    popover = null;
    trigger.setAttribute("aria-expanded", "false");
    if (restoreFocus) trigger.focus();
  }

  // A press on the field's own label is left to the button's click, which
  // closes it; closing here too would make that click open it again.
  function onOutside(event) {
    const inside = [popover, trigger, label].some((element) => element?.contains(event.target));
    if (!inside) close({ restoreFocus: false });
  }

  // Fixed to the window, under the button (above it when there's no room
  // below), kept inside the screen's edges.
  function place() {
    if (!popover) return;
    const box = trigger.getBoundingClientRect();
    const width = popover.offsetWidth;
    const height = popover.offsetHeight;
    const left = Math.max(8, Math.min(box.left, window.innerWidth - width - 8));
    let top = box.bottom + 6;
    if (top + height > window.innerHeight - 8 && box.top - height - 6 >= 8) {
      top = box.top - height - 6;
    }
    popover.style.left = `${left}px`;
    popover.style.top = `${top}px`;
  }

  function build() {
    popover.replaceChildren();

    const header = document.createElement("div");
    header.className = "dp-header";
    const previous = button(
      "dp-nav",
      ARABIC ? "›" : "‹",
      months ? "Previous year" : "Previous month"
    );
    const next = button("dp-nav", ARABIC ? "‹" : "›", months ? "Next year" : "Next month");
    const title = document.createElement("span");
    title.className = "dp-title";
    title.setAttribute("aria-live", "polite");
    title.textContent = months
      ? String(view.getFullYear())
      : `${MONTH_NAMES[view.getMonth()]} ${view.getFullYear()}`;
    previous.addEventListener("click", () => showView(months ? -12 : -1));
    next.addEventListener("click", () => showView(months ? 12 : 1));
    header.append(previous, title, next);
    popover.append(header);

    if (!months) {
      const weekdays = document.createElement("div");
      weekdays.className = "dp-weekdays";
      weekdays.setAttribute("aria-hidden", "true");
      for (const head of WEEKDAY_HEADS) {
        const span = document.createElement("span");
        span.textContent = head;
        weekdays.append(span);
      }
      popover.append(weekdays);
    }

    const grid = document.createElement("div");
    grid.className = months ? "dp-grid is-months" : "dp-grid";
    let dates;
    if (months) {
      dates = MONTHS.map((_name, month) => new Date(view.getFullYear(), month, 1));
    } else {
      // Always six weeks, so the calendar keeps its height month to month.
      const first = addDays(view, -((view.getDay() - WEEK_START + 7) % 7));
      dates = Array.from({ length: 42 }, (_, i) => addDays(first, i));
    }
    cells = dates.map((date) => {
      const cell = document.createElement("div");
      cell.className = "dp-cell";
      const day = button(
        "dp-day",
        months ? MONTHS[date.getMonth()] : String(date.getDate()),
        months
          ? `${MONTH_NAMES[date.getMonth()]} ${date.getFullYear()}`
          : `${DAY_NAMES[date.getDay()]} ${dayText(date)}`
      );
      day.addEventListener("click", () => pick(date));
      day.addEventListener("pointerenter", () => preview(date));
      cell.append(day);
      grid.append(cell);
      return { date, cell, day };
    });
    grid.addEventListener("pointerleave", () => preview(null));
    popover.append(grid);

    const footer = buildFooter();
    if (footer) popover.append(footer);
    paint();
  }

  function buildFooter() {
    if (!range && !optional) return null;
    const footer = document.createElement("div");
    footer.className = "dp-footer";

    if (time) {
      const times = document.createElement("div");
      times.className = "dp-times";
      const timeField = (text, key, fallback) => {
        const field = document.createElement("label");
        field.className = "dp-time";
        const input = document.createElement("input");
        input.type = "time";
        input.value = draft[key] ?? fallback;
        input.addEventListener("change", () => {
          draft[key] = input.value || fallback;
        });
        field.append(text, input);
        return field;
      };
      times.append(timeField("From", "startTime", "00:00"), timeField("To", "endTime", "23:59"));
      footer.append(times);
    }

    if (optional) {
      const clear = button("dp-action", "Clear");
      clear.addEventListener("click", () => {
        commit({ start: null, end: null });
        close();
      });
      footer.append(clear);
    }
    if (range) {
      const done = button("dp-action dp-primary", time ? "Apply" : "Done");
      done.addEventListener("click", () => {
        commit(draft);
        close();
      });
      footer.append(done);
    }
    return footer;
  }

  // Selection classes, in place (no rebuild), so hovering stays cheap.
  function paint() {
    const today = startOfDay(new Date());
    const from = draft.start;
    let to = draft.end;
    if (range && from && !to && hoverDate && hoverDate >= from) to = hoverDate;
    const lone = (from && !to) || (!from && to) ? (from ?? to) : null;

    for (const { date, cell, day } of cells) {
      const isStart = range && Boolean(from) && sameUnit(date, from) && !lone;
      const isEnd = range && Boolean(to) && sameUnit(date, to) && !lone;
      const selected = range ? sameUnit(date, lone) : sameUnit(date, from);
      cell.classList.toggle("range-start", isStart);
      cell.classList.toggle("range-end", isEnd);
      cell.classList.toggle("in-range", Boolean(from && to && !lone) && date > from && date < to);
      cell.classList.toggle("is-selected", selected);
      cell.classList.toggle(
        "is-today",
        months ? sameUnit(date, today) : isoDay(date) === isoDay(today)
      );
      cell.classList.toggle("is-outside", !months && date.getMonth() !== view.getMonth());
      day.setAttribute("aria-pressed", String(isStart || isEnd || selected));
      day.tabIndex = sameUnit(date, focusDate) ? 0 : -1;
    }
  }

  function focusCurrent() {
    cells.find(({ date }) => sameUnit(date, focusDate))?.day.focus();
  }

  function showView(steps) {
    view = months ? new Date(view.getFullYear() + steps / 12, 0, 1) : addMonths(view, steps);
    if (!sameUnit(viewOf(focusDate), view)) {
      focusDate = months ? new Date(view.getFullYear(), focusDate.getMonth(), 1) : view;
    }
    build();
    place();
  }

  function preview(date) {
    if (!range || !draft.start || draft.end) return;
    if (sameUnit(date, hoverDate) || (!date && !hoverDate)) return;
    hoverDate = date;
    paint();
  }

  function pick(date) {
    if (!range) {
      commit({ start: date, end: null });
      close();
      return;
    }
    if (!draft.start || draft.end) {
      draft.start = date;
      draft.end = null;
    } else if (date < draft.start) {
      draft.start = date;
    } else {
      draft.end = date;
      if (!time) {
        commit(draft);
        close();
        return;
      }
    }
    hoverDate = null;
    focusDate = date;
    if (!sameUnit(viewOf(date), view)) {
      view = viewOf(date);
      build();
      focusCurrent();
    } else {
      paint();
    }
  }

  function onKeydown(event) {
    if (event.key === "Escape") {
      event.preventDefault();
      close();
      return;
    }
    if (!event.target.classList.contains("dp-day")) return;
    const steps = months
      ? { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -3, ArrowDown: 3 }
      : { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };
    let next = null;
    if (event.key in steps) next = move(focusDate, steps[event.key]);
    else if (!months && event.key === "PageUp") next = shiftMonthKeepDay(focusDate, -1);
    else if (!months && event.key === "PageDown") next = shiftMonthKeepDay(focusDate, 1);
    if (!next) return;
    event.preventDefault();
    focusDate = next;
    if (!sameUnit(viewOf(next), view)) {
      view = viewOf(next);
      build();
    } else {
      paint();
    }
    focusCurrent();
  }

  trigger.addEventListener("click", () => (popover ? close() : open()));
  refresh();
  return { refresh };
}
