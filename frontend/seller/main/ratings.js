// The Ratings page: the store's average stars, each rated product's average (highest or
// lowest first), and the customers' comments and photos, newest first (GET /api/store/ratings).
import { sellerApi } from "../api.js";
import { emptyRow, showMessage } from "./helpers.js";

// "★★★★☆" for 4 stars (rounded to whole stars).
function starText(stars) {
  const full = Math.max(0, Math.min(5, Math.round(stars ?? 0)));
  return "★".repeat(full) + "☆".repeat(5 - full);
}

function part(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

// Loaded photos' addresses, by "reference:version", so drawing the list again (another sort)
// doesn't load them again.
const ratingPhotos = new Map();

function showRatingPhoto(target, comment) {
  const key = `${comment.reference}:${comment.photoVersion}`;
  let load = ratingPhotos.get(key);
  if (!load) {
    const path =
      `/api/store/ratings/${encodeURIComponent(comment.reference)}/photo` +
      `?v=${encodeURIComponent(comment.photoVersion)}`;
    load = sellerApi
      .request(path, { responseType: "blob" })
      .then((blob) => URL.createObjectURL(blob));
    // A photo that failed is asked for again next time.
    load.catch(() => ratingPhotos.delete(key));
    ratingPhotos.set(key, load);
  }
  load
    .then((url) => {
      const link = part("a", "rating-photo");
      link.href = url;
      link.target = "_blank";
      link.rel = "noopener";
      const image = document.createElement("img");
      image.src = url;
      image.alt = `The customer's photo with ${comment.reference}`;
      link.append(image);
      target.replaceChildren(link);
    })
    .catch(() => {
      target.textContent = "Photo not loaded";
    });
}

export const ratingsMethods = {
  async loadRatings({ append = false } = {}) {
    const offset = append ? this.ratingsNextOffset : 0;
    if (offset == null) return;
    const requestId = (this.ratingsRequestId ?? 0) + 1;
    this.ratingsRequestId = requestId;
    if (!append && !this.ratings) showMessage("#ratings-message", "Loading ratings...");

    try {
      const page = await sellerApi.request(`/api/store/ratings?offset=${offset}`);
      if (requestId !== this.ratingsRequestId) return;
      if (!Array.isArray(page?.comments)) throw new Error("Invalid ratings response.");
      if (append) {
        this.ratings.comments = [...this.ratings.comments, ...page.comments];
      } else {
        this.ratings = page;
      }
      this.ratingsNextOffset = page.commentsNextOffset;
      showMessage("#ratings-message", "");
      this.renderRatings();
    } catch (error) {
      if (requestId !== this.ratingsRequestId) return;
      showMessage("#ratings-message", error.message || "Could not load ratings.", true);
    }
  },

  renderRatings() {
    const ratings = this.ratings;
    if (!ratings) return;

    // The store's average.
    const { average, ratings: count } = ratings.store;
    document.querySelector("#ratings-average").textContent =
      average == null ? "—" : average.toFixed(1);
    document.querySelector("#ratings-average-stars").textContent = starText(average);
    document.querySelector("#ratings-count").textContent =
      count === 1 ? "from 1 rating" : `from ${count} ratings`;

    // Rated products, by their average: highest or lowest first; more ratings first on a tie.
    const highestFirst = document.querySelector("#ratings-sort").value !== "lowest";
    const products = [...ratings.products].sort(
      (a, b) =>
        (highestFirst ? b.average - a.average : a.average - b.average) || b.ratings - a.ratings
    );
    const body = document.querySelector("#ratings-products-body");
    body.replaceChildren();
    for (const product of products) {
      const row = body.insertRow();
      const name = row.insertCell();
      name.textContent = product.name;
      name.dir = "auto";
      if (product.deleted) name.append(part("small", "muted", " (deleted)"));
      row.insertCell().textContent = product.sku;
      const stars = row.insertCell();
      stars.append(
        part("span", "rating-stars", starText(product.average)),
        ` ${product.average.toFixed(1)}`
      );
      row.insertCell().textContent = String(product.ratings);
    }
    if (!products.length) emptyRow(body, 4, "No product has been rated yet.");

    // Comments, newest first.
    const list = document.querySelector("#ratings-comments");
    list.replaceChildren();
    for (const comment of ratings.comments) {
      const item = part("li", "rating-comment");
      const heading = part("div", "rating-comment-heading");
      heading.append(
        part("span", "rating-stars", starText(comment.stars)),
        part(
          "small",
          "muted",
          [
            comment.reference,
            comment.customer,
            comment.ratedAt ? new Date(comment.ratedAt).toLocaleDateString("en-GB") : ""
          ]
            .filter(Boolean)
            .join(" · ")
        )
      );
      item.append(heading);
      if (comment.comment) {
        const text = part("p", "", comment.comment);
        text.dir = "auto";
        item.append(text);
      }
      if (comment.photoVersion) {
        const photo = part("div", "rating-photo-box muted", "Loading photo...");
        showRatingPhoto(photo, comment);
        item.append(photo);
        // The product the photo is of; the app's reviews show it on that product only.
        if (comment.photoProduct) {
          const about = part("small", "muted", `Photo of: ${comment.photoProduct}`);
          about.dir = "auto";
          item.append(about);
        }
      }
      if (comment.products.length) {
        const products = part(
          "small",
          "muted",
          comment.products.map((product) => `${product.name} ${product.stars}★`).join(" · ")
        );
        products.dir = "auto";
        item.append(products);
      }
      list.append(item);
    }
    if (!ratings.comments.length) {
      list.append(part("li", "muted", "No comments or photos yet."));
    }
    document.querySelector("#ratings-more-comments").hidden = this.ratingsNextOffset == null;
  }
};

export function bindRatings(portal) {
  // Fresh ratings each time the page is opened.
  document
    .querySelector('[data-page="ratings"]')
    .addEventListener("click", () => portal.loadRatings());
  document.querySelector("#ratings-sort").addEventListener("change", () => portal.renderRatings());
  const more = document.querySelector("#ratings-more-comments");
  more.addEventListener("click", async () => {
    more.disabled = true;
    try {
      await portal.loadRatings({ append: true });
    } finally {
      more.disabled = false;
    }
  });
}
