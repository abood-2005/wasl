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

function cell(row, text) {
  const element = row.insertCell();
  element.textContent = text;
  return element;
}

// The admin Comments page (backend/admin_rating_comments.py): the customers' rating
// comments of every store, newest first; an abusive one can be hidden from the store's
// Ratings page and the app, and shown again.
export class CommentsView {
  constructor(panel) {
    this.panel = panel;
    this.form = panel.querySelector("#comment-browse");
    this.body = panel.querySelector("#comment-browse-body");
    this.message = panel.querySelector("#comment-browse-message");
    this.more = panel.querySelector("#comment-browse-more");
    this.requestId = 0;
    this.nextOffset = null;
    this.loaded = false;

    this.form.addEventListener("submit", (event) => {
      event.preventDefault();
      this.load();
    });
    this.form.elements.show.addEventListener("change", () => this.load());
    this.more.addEventListener("click", () => this.load({ append: true }));
  }

  open() {
    if (!this.loaded) this.load();
  }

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
      if (requestId !== this.requestId) return;
      if (!Array.isArray(result?.items)) throw new Error("Invalid comments response.");
      this.loaded = true;
      if (!append) this.body.replaceChildren();
      this.render(result.items);
      this.nextOffset = result.nextOffset;
      this.more.hidden = result.nextOffset === null;
      const shown = this.body.rows.length;
      this.message.textContent = shown ? `${shown} shown.` : "No comments.";
    } catch (error) {
      if (requestId !== this.requestId) return;
      this.message.textContent = error.message || "Could not load the comments.";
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
      const comment = cell(row, item.comment);
      comment.dir = "auto";
      comment.className = "comment-text";

      const actions = row.insertCell();
      if (item.hidden) {
        const note = document.createElement("p");
        note.className = "product-browse-hidden";
        note.textContent =
          `Hidden ${day(item.hidden.at)}` +
          `${item.hidden.by ? ` by ${item.hidden.by}` : ""}: ${item.hidden.reason}`;
        actions.append(note);
      }
      const button = document.createElement("button");
      button.type = "button";
      button.className = item.hidden ? "table-action" : "table-action danger";
      button.textContent = item.hidden ? "Show again" : "Hide";
      button.addEventListener("click", () => this.toggle(item, button));
      actions.append(button);
    }
  }

  async toggle(item, button) {
    const body = { storeId: item.storeId, reference: item.reference };
    if (item.hidden) {
      if (!window.confirm(`Show the comment on ${item.reference} again?`)) return;
    } else {
      const reason = window.prompt(
        `Why hide the comment on ${item.reference}? Only Mooda and the store's activity ` +
          "log see this.",
        "Abusive words"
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
      await apiRequest(
        `/api/admin/rating-comments/${item.hidden ? "unhide" : "hide"}`,
        { method: "POST", body }
      );
      const done = item.hidden ? "Shown again." : "Hidden.";
      await this.load();
      this.message.textContent = done;
    } catch (error) {
      this.message.textContent = error.message || "Could not save.";
    } finally {
      button.disabled = false;
    }
  }
}
