import { sellerApi } from "../api.js";
import { showMessage } from "./helpers.js";

// Share store (backend/store_links.py): the store's link for its Instagram bio, which opens
// the store in the Mooda app or the app's download page, and a ready-made "Shop on Mooda"
// poster (to print, with a QR code) and Instagram story, drawn here with the store's name.
// The Mooda logos are mooda-logo-dark.png and mooda-logo-cream.png next to this file; without
// them the pictures show the word MOODA instead.

const COLORS = {
  sand: "#F4F3EE",
  brown: "#33261F",
  taupe: "#9C8C7B",
  muted: "#7A6E64",
  white: "#FFFFFF"
};
const FONT = '"Segoe UI", Tahoma, "Geeza Pro", Arial, sans-serif';
const ARABIC = /[؀-ۿ]/;

function loadImage(src) {
  return new Promise((resolve) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = () => resolve(null);
    image.src = src;
  });
}

// One centered line, made smaller until it fits `width`.
function line(context, text, { y, size, color, weight = 400, width }) {
  let fontSize = size;
  context.direction = ARABIC.test(text) ? "rtl" : "ltr";
  do {
    context.font = `${weight} ${fontSize}px ${FONT}`;
    fontSize -= 2;
  } while (context.measureText(text).width > width && fontSize > 12);
  context.fillStyle = color;
  context.textAlign = "center";
  context.textBaseline = "middle";
  context.fillText(text, context.canvas.width / 2, y);
}

function roundedBox(context, x, y, width, height, radius, color) {
  context.fillStyle = color;
  context.beginPath();
  context.roundRect(x, y, width, height, radius);
  context.fill();
}

// The Mooda logo, `width` wide and centered at `y`; the word MOODA without the file.
function logo(context, image, { y, width, color }) {
  if (image) {
    const height = (image.height / image.width) * width;
    context.drawImage(image, (context.canvas.width - width) / 2, y - height / 2, width, height);
    return;
  }
  line(context, "MOODA", { y, size: width / 4, color, weight: 700, width });
}

// The QR code on a white box; each of its `modules` squares a whole number of pixels, so it
// stays sharp when printed.
function qrBox(context, qr, modules, { y, size, padding, radius }) {
  const x = (context.canvas.width - size) / 2;
  roundedBox(context, x, y, size, size, radius, COLORS.white);
  if (!qr) return;
  const inner = Math.floor((size - padding * 2) / modules) * modules;
  const offset = Math.round((size - inner) / 2);
  context.drawImage(qr, x + offset, y + offset, inner, inner);
}

// A4 portrait at 150 dpi, light: to print and put by the till or on the packaging.
function drawPoster(canvas, { link, name, qr, modules, logoDark }) {
  canvas.width = 1240;
  canvas.height = 1754;
  const context = canvas.getContext("2d");
  const width = canvas.width - 160;
  context.fillStyle = COLORS.sand;
  context.fillRect(0, 0, canvas.width, canvas.height);
  logo(context, logoDark, { y: 190, width: 440, color: COLORS.brown });
  line(context, "تسوّق من متجرنا على مودة", {
    y: 400,
    size: 76,
    color: COLORS.brown,
    weight: 700,
    width
  });
  line(context, "Shop on Mooda", { y: 486, size: 46, color: COLORS.taupe, weight: 600, width });
  qrBox(context, qr, modules, { y: 570, size: 700, padding: 46, radius: 36 });
  line(context, name, { y: 1380, size: 84, color: COLORS.brown, weight: 700, width });
  line(context, "امسح الرمز بكاميرا هاتفك", { y: 1490, size: 44, color: COLORS.muted, width });
  line(context, "Scan with your phone camera", { y: 1552, size: 36, color: COLORS.muted, width });
  line(context, link.replace(/^https?:\/\//, ""), {
    y: 1654,
    size: 34,
    color: COLORS.taupe,
    weight: 600,
    width
  });
}

// An Instagram story, 1080 × 1920, dark; the top and bottom 250 pixels stay clear for
// Instagram's own buttons. Add Instagram's link sticker on top of the QR's caption.
function drawStory(canvas, { link, name, qr, modules, logoCream }) {
  canvas.width = 1080;
  canvas.height = 1920;
  const context = canvas.getContext("2d");
  const width = canvas.width - 140;
  context.fillStyle = COLORS.brown;
  context.fillRect(0, 0, canvas.width, canvas.height);
  logo(context, logoCream, { y: 380, width: 460, color: COLORS.sand });
  line(context, name, { y: 600, size: 92, color: COLORS.sand, weight: 700, width });
  line(context, "تسوّق من متجرنا على مودة", {
    y: 720,
    size: 64,
    color: COLORS.sand,
    weight: 600,
    width
  });
  line(context, "Shop on Mooda", { y: 800, size: 44, color: COLORS.taupe, weight: 600, width });
  qrBox(context, qr, modules, { y: 900, size: 560, padding: 38, radius: 32 });
  line(context, "الرابط في البايو · Link in bio", {
    y: 1560,
    size: 48,
    color: COLORS.sand,
    weight: 600,
    width
  });
  line(context, link.replace(/^https?:\/\//, ""), {
    y: 1640,
    size: 36,
    color: COLORS.taupe,
    width
  });
}

function download(blob, filename) {
  const anchor = document.createElement("a");
  anchor.href = URL.createObjectURL(blob);
  anchor.download = filename;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(anchor.href), 1000);
}

const canvasBlob = (canvas) => new Promise((resolve) => canvas.toBlob(resolve, "image/png"));

export const shareStoreMethods = {
  async loadShareLink() {
    showMessage("#share-message", "Loading...");
    try {
      this.shareLink = await sellerApi.request("/api/store/share-link");
      showMessage("#share-message", "");
    } catch (error) {
      this.shareLink = null;
      showMessage("#share-message", error.message || "Could not load your store link.", true);
    }
    await this.renderShareStore();
  },

  async renderShareStore() {
    const link = this.shareLink;
    document.querySelector("#share-link-card").hidden = !link;
    document.querySelector("#share-pictures-card").hidden = !link;
    if (!link) return;
    const anchor = document.querySelector("#share-link");
    anchor.href = link.url;
    anchor.textContent = link.url;
    const form = document.querySelector("#share-code-form");
    form.hidden = !this.can("editStore");
    form.elements.namedItem("code").value = link.code;
    document.querySelector("#share-code-prefix").textContent = link.url.slice(
      0,
      link.url.length - link.code.length
    );

    // The pictures need the QR code and the logos as images first.
    const svg = URL.createObjectURL(new Blob([link.qrSvg], { type: "image/svg+xml" }));
    const [qr, logoDark, logoCream] = await Promise.all([
      loadImage(svg),
      this.logoDark === undefined ? loadImage("./mooda-logo-dark.png") : this.logoDark,
      this.logoCream === undefined ? loadImage("./mooda-logo-cream.png") : this.logoCream
    ]);
    URL.revokeObjectURL(svg);
    this.logoDark = logoDark;
    this.logoCream = logoCream;
    // The QR code's size in squares, from its viewBox ("0 0 33 33").
    const modules = Number(/viewBox="0 0 (\d+)/.exec(link.qrSvg)?.[1]) || 33;
    const picture = { link: link.url, name: link.storeName, qr, modules, logoDark, logoCream };
    drawPoster(document.querySelector("#share-poster"), picture);
    drawStory(document.querySelector("#share-story"), picture);
  },

  async copyShareLink() {
    if (!this.shareLink) return;
    try {
      await navigator.clipboard.writeText(this.shareLink.url);
      showMessage("#share-message", "Link copied.");
    } catch {
      showMessage("#share-message", "Could not copy. Select the link and copy it.", true);
    }
  },

  async saveShareCode(event) {
    event.preventDefault();
    const form = event.currentTarget;
    const code = form.elements.namedItem("code").value.trim().toLowerCase();
    if (code === this.shareLink?.code) return;
    const button = form.querySelector("button[type=submit]");
    button.disabled = true;
    try {
      this.shareLink = await sellerApi.request("/api/store/share-link", {
        method: "PUT",
        body: { code }
      });
      showMessage("#share-message", "Store link changed.");
      await this.renderShareStore();
    } catch (error) {
      showMessage(
        "#share-message",
        error.message || "Use 3 to 30 English letters, numbers and dashes.",
        true
      );
    } finally {
      button.disabled = false;
    }
  },

  async downloadSharePicture(kind) {
    if (!this.shareLink) return;
    const canvas = document.querySelector(kind === "story" ? "#share-story" : "#share-poster");
    const blob = await canvasBlob(canvas);
    if (blob) download(blob, `mooda-${kind}-${this.shareLink.code}.png`);
  },

  downloadShareQr() {
    if (!this.shareLink) return;
    const blob = new Blob([this.shareLink.qrSvg], { type: "image/svg+xml" });
    download(blob, `mooda-qr-${this.shareLink.code}.svg`);
  }
};

export function bindShareStore(portal) {
  document
    .querySelector('[data-page="share"]')
    .addEventListener("click", () => portal.loadShareLink());
  document.querySelector("#share-copy").addEventListener("click", () => portal.copyShareLink());
  document
    .querySelector("#share-code-form")
    .addEventListener("submit", (event) => portal.saveShareCode(event));
  document
    .querySelector("#share-download-poster")
    .addEventListener("click", () => portal.downloadSharePicture("poster"));
  document
    .querySelector("#share-download-story")
    .addEventListener("click", () => portal.downloadSharePicture("story"));
  document.querySelector("#share-download-qr").addEventListener("click", () => {
    portal.downloadShareQr();
  });
}
