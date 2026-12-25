import { apiRequest } from "../api.js";

const day = (iso) =>
  iso
    ? new Date(iso).toLocaleDateString("en-GB", {
        timeZone: "Asia/Baghdad",
        day: "numeric",
        month: "short",
        year: "numeric"
      })
    : "—";

// Why customers report (backend/content_reports.py).
const REASONS = {
  offensive: "Offensive",
  photo: "Unsuitable photo",
  private: "Private information",
  spam: "Spam or fake",
  unsafe: "Dangerous",
  wrong: "Wrong",
  other: "Something else"
};
const reasonName = (reason) => REASONS[reason] ?? reason;

function cell(row, text) {
  const element = row.insertCell();
  element.textContent = text;
  return element;
}

function hiddenNote(hidden) {
  const note = document.createElement("p");
  note.className = "product-browse-hidden";
  note.textContent =
    `Hidden ${day(hidden.at)}${hidden.by ? ` by ${hidden.by}` : ""}: ${hidden.reason}`;
  return note;
}

// The admin Comments page (backend/admin_rating_comments.py): the customers' rating
// comments and photos of every store, newest first; an abusive one can be hidden from the
// store's Ratings page and the app, and shown again. Comment and photo are hidden apart.
export class CommentsView {
  constructor(panel) {
    this.panel = panel;
    this.form = panel.querySelector("#comment-browse");
    this.body = panel.querySelector("#comment-browse-body");
    this.message = panel.querySelector("#comment-browse-message");
    this.more = panel.querySelector("#comment-browse-more");
    this.requestId = 0;
    this.nextOffset = null;
    this.photoUrls = [];
    this.answersBody = panel.querySelector("#answer-reports-body");
    this.answersMessage = panel.querySelector("#answer-reports-message");

    this.form.addEventListener("submit", (event) => {
      event.preventDefault();
      this.load();
    });
    this.form.elements.show.addEventListener("change", () => this.load());
    this.more.addEventListener("click", () => this.load({ append: true }));
  }

  // Each time the page opens: the reported reviews first, or the list shown before when
  // nothing is reported.
  async open() {
    this.loadAnswers();
    const { show, q } = this.form.elements;
    const before = show.value === "reported" ? "visible" : show.value;
    show.value = "reported";
    q.value = "";
    const loaded = await this.load();
    // Not after a failure, or when another list was chosen meanwhile.
    if (!loaded || this.body.rows.length) return;
    show.value = before;
    await this.load();
  }

  // True once the list is shown; false after a failure or when a newer load took over.
  async load({ append = false } = {}) {
    const requestId = ++this.requestId;
    const params = new URLSearchParams({
      show: this.form.elements.show.value,
      q: this.form.elements.q.value.trim(),
      offset: append ? String(this.nextOffset ?? 0) : "0"
    });
    this.message.textContent = "Loading...";
    this.more.disabled = true;
    try {
      const result = await apiRequest(`/api/admin/rating-comments?${params}`);
      if (requestId !== this.requestId) return false;
      if (!Array.isArray(result?.items)) throw new Error("Invalid comments response.");
      if (!append) {
        this.body.replaceChildren();
        for (const url of this.photoUrls) URL.revokeObjectURL(url);
        this.photoUrls = [];
      }
      this.render(result.items);
      this.nextOffset = result.nextOffset;
      this.more.hidden = result.nextOffset === null;
      const shown = this.body.rows.length;
      const reported = params.get("show") === "reported";
      this.message.textContent = shown
        ? `${shown} ${reported ? "reported, to look at." : "shown."}`
        : reported
          ? "No reported reviews."
          : "No comments or photos.";
      return true;
    } catch (error) {
      if (requestId !== this.requestId) return false;
      this.message.textContent = error.message || "Could not load the comments.";
      return false;
    } finally {
      this.more.disabled = false;
    }
  }

  render(items) {
    for (const item of items) {
      const row = this.body.insertRow();
      cell(row, day(item.ratedAt));
      cell(row, item.storeName).dir = "auto";
      cell(row, item.reference);
      cell(row, item.customer || "—").dir = "auto";
      cell(row, item.stars ? `${item.stars} ★` : "—");
      const comment = cell(row, item.comment || (item.photo ? "—" : "Stars only, no words"));
      comment.dir = "auto";
      comment.className = "comment-text";
      const photo = cell(row, item.photo ? "Loading..." : "—");
      photo.className = "rating-photo";
      if (item.photo) this.showPhoto(photo, item);

      const actions = row.insertCell();
      const box = document.createElement("div");
      box.className = "rating-actions";
      actions.append(box);
      const button = (part, hidden) => {
        if (hidden) box.append(hiddenNote(hidden));
        const element = document.createElement("button");
        element.type = "button";
        element.className = hidden ? "table-action" : "table-action danger";
        const what = part === "photo" ? "photo" : "comment";
        element.textContent = hidden ? `Show ${what} again` : `Hide ${what}`;
        element.addEventListener("click", () => this.toggle(item, part, element));
        box.append(element);
      };
      const reports = Object.entries(item.reports ?? {});
      if (reports.length) {
        const note = document.createElement("p");
        note.className = "product-browse-hidden";
        const reasons = reports.map(([reason, count]) => `${reasonName(reason)} (${count})`);
        note.textContent = `Reported: ${reasons.join(", ")}`;
        box.append(note);
      }
      if (item.comment) button("comment", item.hidden);
      if (item.photo) button("photo", item.photo.hidden);
      if (reports.length) {
        const done = document.createElement("button");
        done.type = "button";
        done.className = "table-action";
        done.textContent = "Done with report";
        done.addEventListener("click", () => this.closeReports(item, done));
        box.append(done);
      }
    }
  }

  // The review was looked at: it leaves the "Reported" list, hidden or not.
  async closeReports(item, button) {
    button.disabled = true;
    this.message.textContent = "Saving...";
    try {
      await apiRequest("/api/admin/rating-comments/close-reports", {
        method: "POST",
        body: { storeId: item.storeId, reference: item.reference }
      });
      await this.load();
      this.message.textContent = "Report closed.";
    } catch (error) {
      this.message.textContent = error.message || "Could not save.";
      button.disabled = false;
    }
  }

  async loadAnswers() {
    this.answersMessage.textContent = "Loading...";
    try {
      const result = await apiRequest("/api/admin/answer-reports");
      if (!Array.isArray(result?.items)) throw new Error("Invalid reports response.");
      this.answersBody.replaceChildren();
      for (const report of result.items) {
        const row = this.answersBody.insertRow();
        cell(row, day(report.at));
        cell(row, reasonName(report.reason));
        for (const text of [report.question || "—", report.answer]) {
          const words = cell(row, text);
          words.dir = "auto";
          words.className = "comment-text";
        }
        const done = document.createElement("button");
        done.type = "button";
        done.className = "table-action";
        done.textContent = "Done";
        done.addEventListener("click", () => this.closeAnswer(report, done));
        row.insertCell().append(done);
      }
      this.answersMessage.textContent = result.items.length
        ? `${result.items.length} to look at.`
        : "No reported answers.";
    } catch (error) {
      this.answersMessage.textContent = error.message || "Could not load the reported answers.";
    }
  }

  async closeAnswer(report, button) {
    button.disabled = true;
    try {
      await apiRequest(`/api/admin/answer-reports/${report.id}/close`, { method: "POST" });
      await this.loadAnswers();
    } catch (error) {
      this.answersMessage.textContent = error.message || "Could not save.";
      button.disabled = false;
    }
  }

  async showPhoto(target, item) {
    try {
      const path =
        `/api/admin/rating-comments/${encodeURIComponent(item.storeId)}/` +
        `${encodeURIComponent(item.reference)}/photo?v=${encodeURIComponent(item.photo.version)}`;
      const blob = await apiRequest(path, { responseType: "blob" });
      const url = URL.createObjectURL(blob);
      this.photoUrls.push(url);
      const link = document.createElement("a");
      link.href = url;
      link.target = "_blank";
      link.rel = "noopener";
      link.title = "Open the photo";
      const image = document.createElement("img");
      image.src = url;
      image.alt = `Photo with the rating of ${item.reference}`;
      link.append(image);
      target.replaceChildren(link);
      // The product the photo is of; the app's reviews show it on that product only.
      if (item.photo.product) {
        const about = document.createElement("small");
        about.className = "muted";
        about.dir = "auto";
        about.textContent = `Photo of: ${item.photo.product}`;
        target.append(about);
      }
    } catch {
      target.textContent = "Photo not loaded";
    }
  }

  async toggle(item, part, button) {
    const body = { storeId: item.storeId, reference: item.reference };
    const isPhoto = part === "photo";
    const what = isPhoto ? "photo" : "comment";
    const hidden = isPhoto ? item.photo.hidden : item.hidden;
    if (hidden) {
      if (!window.confirm(`Show the ${what} on ${item.reference} again?`)) return;
    } else {
      const reason = window.prompt(
        `Why hide the ${what} on ${item.reference}? Only Mooda and the store's activity ` +
          "log see this.",
        isPhoto ? "Not suitable" : "Abusive words"
      );
      if (reason === null) return;
      if (reason.trim().length < 3) {
        this.message.textContent = "Write why, in 3 letters or more.";
        return;
      }
      body.reason = reason.trim();
    }
    button.disabled = true;
    this.message.textContent = "Saving...";
    try {
      const action = `${hidden ? "unhide" : "hide"}${isPhoto ? "-photo" : ""}`;
      await apiRequest(`/api/admin/rating-comments/${action}`, { method: "POST", body });
      const done = hidden ? "Shown again." : "Hidden.";
      await this.load();
      this.message.textContent = done;
    } catch (error) {
      this.message.textContent = error.message || "Could not save.";
    } finally {
      button.disabled = false;
    }
  }
}
