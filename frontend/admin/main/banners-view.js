import { apiRequest } from "../api.js";

const SECTIONS = [
  ["sale", "The Sale section"],
  ["trending", "The Trending section"],
  ["new-arrivals", "The New arrivals section"]
];
const PHOTO_TYPES = ["image/png", "image/jpeg", "image/gif"];
const MAX_PHOTO_BYTES = 8 * 1024 * 1024;

function cell(row, text) {
  const element = row.insertCell();
  element.textContent = text;
  return element;
}

// What the app does with the banner now.
function state(banner, today) {
  if (!banner.photoVersion) return "Not shown: no picture yet";
  if (!banner.shown) return "Hidden";
  if (banner.linkProblem) return `Not shown: ${banner.linkProblem}`;
  if (banner.lastDay && banner.lastDay < today) return "Ended";
  return "Shown";
}

// The admin Banners page (backend/admin_banners.py): pictures at the top of the app's Home
// page that open a store's page or a Home section when tapped.
export class BannersView {
  constructor(panel) {
    this.panel = panel;
    this.form = panel.querySelector("#banner-form");
    this.message = panel.querySelector("#banner-message");
    this.body = panel.querySelector("#banner-body");
    this.saveButton = panel.querySelector("#banner-save");
    this.cancelButton = panel.querySelector("#banner-cancel");
    this.fileName = panel.querySelector("#banner-file-name");
    this.lastDayNote = panel.querySelector("#banner-last-day-note");
    // Each event's last day, by id: an event's banner ends with it.
    this.eventEnds = new Map();
    this.items = [];
    this.today = "";
    this.editing = null;
    this.photoUrls = [];
    this.storesLoaded = false;

    const sections = this.form.querySelector("#banner-sections");
    for (const [kind, label] of SECTIONS) sections.append(new Option(label, `section:${kind}`));

    this.form.addEventListener("submit", (event) => {
      event.preventDefault();
      this.save();
    });
    this.cancelButton.addEventListener("click", () => this.stopEditing());
    this.form.elements.photo.addEventListener("change", () => this.showFileName());
    this.form.elements.opens.addEventListener("change", () => this.syncLastDay());
  }

  async open() {
    this.load();
    this.loadEvents();
    if (this.storesLoaded) return;
    try {
      const stores = await apiRequest("/api/admin/stores");
      const group = this.form.querySelector("#banner-stores");
      for (const store of stores.filter((item) => !item.deletedAt)) {
        group.append(new Option(`${store.name}'s store page`, `store:${store.id}`));
      }
      this.storesLoaded = true;
    } catch {
      // Sections and "Nothing" stay the choices.
    }
  }

  // Events change more often than stores: read again each time the page opens.
  async loadEvents() {
    try {
      const result = await apiRequest("/api/admin/events");
      const group = this.form.querySelector("#banner-events");
      const chosen = this.form.elements.opens.value;
      this.eventEnds = new Map(result.items.map((item) => [item.id, item.endsOn]));
      group.replaceChildren(
        ...result.items
          .filter((item) => item.state !== "ended")
          .map((item) => new Option(`The ${item.nameEn} event`, `event:${item.id}`))
      );
      this.form.elements.opens.value = chosen;
      this.syncLastDay();
    } catch {
      // The other choices stay.
    }
  }

  async load() {
    try {
      const result = await apiRequest("/api/admin/banners");
      if (!Array.isArray(result?.items)) throw new Error("Invalid banners response.");
      this.items = result.items;
      this.today = result.today;
      this.render();
    } catch (error) {
      this.message.textContent = error.message || "Could not load the banners.";
    }
  }

  render() {
    for (const url of this.photoUrls) URL.revokeObjectURL(url);
    this.photoUrls = [];
    this.body.replaceChildren();
    if (!this.items.length) {
      const empty = this.body.insertRow().insertCell();
      empty.colSpan = 6;
      empty.textContent = "No banners yet.";
    }
    this.items.forEach((banner, index) => {
      const row = this.body.insertRow();
      const photo = cell(row, banner.photoVersion ? "Loading..." : "No picture");
      photo.className = "banner-photo";
      if (banner.photoVersion) this.showPhoto(photo, banner);
      const title = cell(row, banner.titleEn);
      const arabic = document.createElement("div");
      arabic.dir = "rtl";
      arabic.textContent = banner.titleAr;
      title.append(arabic);
      cell(row, banner.opens);
      const fromEvent = banner.lastDayFromEvent ? " (the event's)" : "";
      cell(row, banner.lastDay ? `${banner.lastDay}${fromEvent}` : "—");
      cell(row, state(banner, this.today));

      // The buttons sit in a box inside the cell: a cell that is itself a flex box loses
      // the table's row line.
      const actions = document.createElement("div");
      actions.className = "category-actions";
      row.insertCell().append(actions);
      const button = (text, label, onClick, { disabled = false, danger = false } = {}) => {
        const element = document.createElement("button");
        element.type = "button";
        element.className = danger ? "table-action danger" : "table-action";
        element.textContent = text;
        element.setAttribute("aria-label", label);
        element.disabled = disabled;
        element.addEventListener("click", onClick);
        actions.append(element);
      };
      button("Edit", `Edit ${banner.titleEn}`, () => this.edit(banner));
      const toggle = banner.shown ? "Hide" : "Show";
      button(toggle, `${toggle} ${banner.titleEn}`, () =>
        this.change(
          `/api/admin/banners/${encodeURIComponent(banner.id)}`,
          { method: "PUT", body: { ...this.fieldsOf(banner), shown: !banner.shown } },
          banner.shown ? "Hidden from the app." : "Shown in the app."
        )
      );
      button("↑", `Move ${banner.titleEn} up`, () => this.move(banner, "up"), {
        disabled: index === 0
      });
      button("↓", `Move ${banner.titleEn} down`, () => this.move(banner, "down"), {
        disabled: index === this.items.length - 1
      });
      button("Delete", `Delete ${banner.titleEn}`, () => this.remove(banner), { danger: true });
    });
  }

  async showPhoto(target, banner) {
    try {
      const path =
        `/api/admin/banners/${encodeURIComponent(banner.id)}/photo` +
        `?v=${encodeURIComponent(banner.photoVersion)}`;
      const blob = await apiRequest(path, { responseType: "blob" });
      const url = URL.createObjectURL(blob);
      this.photoUrls.push(url);
      const image = document.createElement("img");
      image.src = url;
      image.alt = "";
      target.replaceChildren(image);
    } catch {
      target.textContent = "Picture not loaded";
    }
  }

  showFileName() {
    const photo = this.form.elements.photo.files[0];
    this.fileName.textContent = photo ? photo.name : "PNG, JPEG or GIF, under 8 MB";
  }

  // A banner's fields as the API takes them.
  fieldsOf(banner) {
    return {
      titleEn: banner.titleEn,
      titleAr: banner.titleAr,
      linkKind: banner.linkKind,
      linkTarget: banner.linkTarget,
      lastDay: banner.lastDay,
      shown: banner.shown
    };
  }

  // A banner that opens an event ends with it: its last day is the event's, not typed in.
  syncLastDay() {
    const field = this.form.elements.lastDay;
    const [kind, ...rest] = this.form.elements.opens.value.split(":");
    const fromEvent = kind === "event";
    if (fromEvent) {
      field.value = this.eventEnds.get(rest.join(":")) ?? "";
    } else if (field.disabled) {
      field.value = "";
    }
    field.disabled = fromEvent;
    this.lastDayNote.hidden = !fromEvent;
  }

  formFields() {
    const fields = this.form.elements;
    const [kind, ...rest] = fields.opens.value.split(":");
    return {
      titleEn: fields.titleEn.value.trim(),
      titleAr: fields.titleAr.value.trim(),
      linkKind: kind || "none",
      linkTarget: kind ? rest.join(":") : null,
      lastDay: fields.lastDay.disabled ? null : fields.lastDay.value || null,
      shown: fields.shown.checked
    };
  }

  edit(banner) {
    const fields = this.form.elements;
    this.editing = banner.id;
    fields.titleEn.value = banner.titleEn;
    fields.titleAr.value = banner.titleAr;
    fields.opens.value =
      banner.linkKind === "none" ? "" : `${banner.linkKind}:${banner.linkTarget}`;
    fields.lastDay.disabled = false;
    fields.lastDay.value = banner.lastDayFromEvent ? "" : banner.lastDay || "";
    this.syncLastDay();
    fields.shown.checked = banner.shown;
    fields.photo.value = "";
    this.fileName.textContent = "Choose a picture only to replace it";
    this.saveButton.textContent = "Save changes";
    this.cancelButton.hidden = false;
    this.message.textContent = fields.opens.value
      ? `Editing "${banner.titleEn}". Choose a picture only to replace it.`
      : `Editing "${banner.titleEn}". Choose what a tap opens again if its store was deleted.`;
    fields.titleEn.focus();
  }

  stopEditing() {
    this.editing = null;
    this.form.reset();
    this.syncLastDay();
    this.showFileName();
    this.saveButton.textContent = "Add banner";
    this.cancelButton.hidden = true;
    this.message.textContent = "";
  }

  async save() {
    const body = this.formFields();
    const photo = this.form.elements.photo.files[0];
    if (!this.editing && !photo) {
      this.message.textContent = "Choose the banner's picture.";
      return;
    }
    if (photo && !PHOTO_TYPES.includes(photo.type)) {
      this.message.textContent = "Choose a PNG, JPEG or GIF picture.";
      return;
    }
    if (photo && photo.size > MAX_PHOTO_BYTES) {
      this.message.textContent = "The picture must be under 8 MB.";
      return;
    }
    this.saveButton.disabled = true;
    this.message.textContent = "Saving...";
    let id = this.editing;
    try {
      if (id) {
        await apiRequest(`/api/admin/banners/${encodeURIComponent(id)}`, { method: "PUT", body });
      } else {
        id = (await apiRequest("/api/admin/banners", { method: "POST", body })).id;
      }
      if (photo) {
        await apiRequest(`/api/admin/banners/${encodeURIComponent(id)}/photo`, {
          method: "PUT",
          file: photo
        });
      }
      const added = !this.editing;
      this.stopEditing();
      await this.load();
      this.message.textContent = added ? "Banner added." : "Banner saved.";
    } catch (error) {
      // A new banner whose picture failed is in the list without one: choose Edit to add it.
      if (!this.editing && id) {
        this.stopEditing();
        await this.load();
      }
      this.message.textContent = error.message || "Could not save.";
    } finally {
      this.saveButton.disabled = false;
    }
  }

  async change(path, options, doneText) {
    this.message.textContent = "Saving...";
    try {
      await apiRequest(path, options);
      await this.load();
      this.message.textContent = doneText;
    } catch (error) {
      this.message.textContent = error.message || "Could not save.";
    }
  }

  move(banner, direction) {
    return this.change(
      `/api/admin/banners/${encodeURIComponent(banner.id)}/move`,
      { method: "POST", body: { direction } },
      "Order saved."
    );
  }

  remove(banner) {
    if (!window.confirm(`Delete the banner "${banner.titleEn}"? It can't be brought back.`)) {
      return null;
    }
    if (this.editing === banner.id) this.stopEditing();
    return this.change(
      `/api/admin/banners/${encodeURIComponent(banner.id)}`,
      { method: "DELETE" },
      "Banner deleted."
    );
  }
}
