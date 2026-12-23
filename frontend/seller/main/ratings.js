// The Ratings page: the store's average stars, each rated product's average (highest or
// lowest first), and the customers' comments and photos, newest first (GET /api/store/ratings).
import { sellerApi } from "../api.js";
import { emptyRow, shortDate, showMessage } from "./helpers.js";

// Five stars in gold up to the exact average: 4.5 is four and a half (style.css draws them).
function fillStars(element, stars) {
  const value = Math.max(0, Math.min(5, stars ?? 0));
  const fill = document.createElement("span");
  fill.className = "rating-stars-fill";
  fill.style.width = `${value * 20}%`;
  element.replaceChildren(fill);
  element.setAttribute("role", "img");
  element.setAttribute("aria-label", `${value} of 5 stars`);
  return element;
}

function part(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

// A name or comment as the customer or the store wrote it: Arabic or English, it reads in its
// own direction, but stays on the page's side and never mixes with the text beside it.
function written(text, className) {
  const element = part("bdi", className, text);
  element.translate = false;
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
    fillStars(document.querySelector("#ratings-average-stars"), average);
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
      name.append(written(product.name));
      if (product.deleted) name.append(part("small", "muted", " (deleted)"));
      const sku = row.insertCell();
      sku.className = "discount-figures";
      sku.append(written(product.sku));
      const stars = row.insertCell();
      stars.className = "discount-figures discount-nowrap";
      stars.append(
        fillStars(part("span", "rating-stars"), product.average),
        part("span", "rating-value", product.average.toFixed(1))
      );
      const count = row.insertCell();
      count.className = "discount-figures discount-amount";
      count.textContent = String(product.ratings);
    }
    if (!products.length) emptyRow(body, 4, "No product has been rated yet.");

    // Comments, newest first.
    const list = document.querySelector("#ratings-comments");
    list.replaceChildren();
    for (const comment of ratings.comments) {
      const item = part("li", "rating-comment");
      const heading = part("div", "rating-comment-heading");
      heading.append(fillStars(part("span", "rating-stars"), comment.stars));
      if (comment.customer) heading.append(written(comment.customer));
      if (comment.ratedAt) {
        heading.append(part("span", "rating-quiet", shortDate(comment.ratedAt)));
      }
      item.append(heading);
      if (comment.comment) {
        const text = part("p");
        text.append(written(comment.comment));
        item.append(text);
      }
      if (comment.photoVersion) {
        const photo = part("div", "rating-photo-box muted", "Loading photo...");
        showRatingPhoto(photo, comment);
        item.append(photo);
        // The product the photo is of; the app's reviews show it on that product only.
        if (comment.photoProduct) {
          item.append(part("span", "rating-quiet", `Photo of: ${comment.photoProduct}`));
        }
      }
      // The stars of each product, then the order's number.
      const about = part("div", "rating-about rating-quiet");
      for (const product of comment.products) {
        const rated = part("span", "rating-product");
        rated.append(
          written(product.name),
          part("span", "rating-value", String(product.stars)),
          part("span", "rating-star", "★")
        );
        about.append(rated);
      }
      about.append(written(comment.reference));
      item.append(about);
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
