import { sellerApi } from "../api.js";

// A product's video in the product form (backend/product_videos.py): one clip of up to
// 20 seconds and 40 MB, shown in the app among the photos, first or after them.
// The file goes straight to R2 with a link the API gives; the API then checks it.

const maxVideoBytes = 40 * 1024 * 1024;
const maxSeconds = 20;
// Phones write a little over the length a clip was stopped at.
const secondsRoom = 0.5;
// The cover picture: a frame near the start, at most this wide.
const coverWidth = 1080;

// What the form holds: the chosen file and its cover, or removing the current video.
let chosen = null; // { file, contentType, seconds, cover }
let removing = false;
let previewUrl = null;

const element = (id) => document.querySelector(id);
const videoPath = (productId) => `/api/store/products/${encodeURIComponent(productId)}/video`;

function contentTypeOf(file) {
  if (["video/mp4", "video/quicktime"].includes(file.type)) return file.type;
  // Windows often gives a .mov no type.
  const name = file.name.toLowerCase();
  if (name.endsWith(".mov")) return "video/quicktime";
  if (name.endsWith(".mp4") || name.endsWith(".m4v")) return "video/mp4";
  return null;
}

function waitFor(target, event, ms = 10000) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error("timeout")), ms);
    target.addEventListener(
      event,
      () => {
        clearTimeout(timer);
        resolve();
      },
      { once: true }
    );
    target.addEventListener(
      "error",
      () => {
        clearTimeout(timer);
        reject(new Error("unreadable"));
      },
      { once: true }
    );
  });
}

// The clip's length and a cover picture from its start. Both null when this browser
// can't open the video (the API still checks it when it's saved).
async function inspect(file) {
  const url = URL.createObjectURL(file);
  const video = document.createElement("video");
  video.muted = true;
  video.playsInline = true;
  video.preload = "auto";
  video.src = url;
  try {
    await waitFor(video, "loadedmetadata");
    const seconds = Number.isFinite(video.duration) ? video.duration : null;
    let cover = null;
    if (seconds !== null && video.videoWidth > 0) {
      video.currentTime = Math.min(0.5, seconds / 2);
      await waitFor(video, "seeked");
      const scale = Math.min(1, coverWidth / video.videoWidth);
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(video.videoWidth * scale);
      canvas.height = Math.round(video.videoHeight * scale);
      canvas.getContext("2d").drawImage(video, 0, 0, canvas.width, canvas.height);
      cover = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.85));
    }
    return { seconds, cover };
  } catch {
    return { seconds: null, cover: null };
  } finally {
    video.removeAttribute("src");
    video.load();
    URL.revokeObjectURL(url);
  }
}

function setStatus(text, isError = false) {
  const status = element("#product-video-status");
  status.textContent = text;
  status.classList.toggle("error-text", isError);
}

function showPreview(url) {
  const preview = element("#product-video-preview");
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = url.startsWith("blob:") ? url : null;
  preview.src = url;
  preview.hidden = false;
}

function hidePreview() {
  const preview = element("#product-video-preview");
  preview.pause();
  preview.removeAttribute("src");
  preview.load();
  preview.hidden = true;
  if (previewUrl) URL.revokeObjectURL(previewUrl);
  previewUrl = null;
}

const secondsText = (seconds) => `${Math.round(seconds * 10) / 10} s`;

// The form opened for `product` (null for a new one).
export function showProductVideo(product) {
  chosen = null;
  removing = false;
  hidePreview();
  element("#product-video-input").value = "";
  const video = product?.video ?? null;
  setStatus(video ? `This product has a video (${secondsText(video.seconds)}).` : "No video");
  element("#watch-product-video").hidden = !video;
  element("#remove-product-video").hidden = !video;
  element("#product-video-place").hidden = !video;
  element("#product-video-place select").value = video?.first ? "first" : "last";
}

async function chooseVideo(file) {
  chosen = null;
  hidePreview();
  if (!file) return;
  const contentType = contentTypeOf(file);
  if (!contentType) return setStatus("Choose an MP4 or MOV video.", true);
  if (file.size > maxVideoBytes) return setStatus("Choose a video of 40 MB or less.", true);
  setStatus("Reading the video…");
  const { seconds, cover } = await inspect(file);
  if (seconds !== null && seconds > maxSeconds + secondsRoom) {
    element("#product-video-input").value = "";
    return setStatus("Choose a video of 20 seconds or less.", true);
  }
  chosen = { file, contentType, seconds, cover };
  removing = false;
  element("#remove-product-video").hidden = false;
  element("#product-video-place").hidden = false;
  if (seconds === null) {
    setStatus(`${file.name}: this browser can't show it; it is checked when you save.`);
  } else {
    setStatus(`${file.name} (${secondsText(seconds)}): saved with the product.`);
    showPreview(URL.createObjectURL(file));
  }
}

// Sends the file to R2 with the upload link, showing how much has gone.
function sendFile(link, file) {
  return new Promise((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("PUT", link.url);
    request.setRequestHeader("Content-Type", link.contentType);
    request.upload.addEventListener("progress", (event) => {
      if (event.lengthComputable) {
        setStatus(`Uploading the video… ${Math.round((event.loaded / event.total) * 100)}%`);
      }
    });
    request.addEventListener("load", () =>
      request.status >= 200 && request.status < 300
        ? resolve()
        : reject(new Error("The video upload failed. Try again."))
    );
    request.addEventListener("error", () =>
      reject(new Error("The video upload failed. Check the connection and try again."))
    );
    request.send(file);
  });
}

// After the product is saved: its video added, changed, moved or removed. Updates
// `product.video`. Returns an error message, or null.
export async function saveProductVideo(product) {
  const first = element("#product-video-place select").value === "first";
  try {
    if (chosen) {
      const link = await sellerApi.request(`${videoPath(product.id)}/upload`, {
        method: "POST",
        body: { size: chosen.file.size, contentType: chosen.contentType }
      });
      await sendFile(link, chosen.file);
      setStatus("Checking the video…");
      const saved = await sellerApi.request(videoPath(product.id), {
        method: "POST",
        body: { key: link.key, first }
      });
      product.video = { ...saved, coverVersion: null };
      if (chosen.cover) {
        try {
          await sellerApi.request(`${videoPath(product.id)}/photo`, {
            method: "PUT",
            file: chosen.cover,
            responseType: "none"
          });
          product.video.coverVersion = "new";
        } catch {
          // The video plays without a cover; choosing it again makes one.
        }
      }
    } else if (removing && product.video) {
      await sellerApi.request(videoPath(product.id), { method: "DELETE", responseType: "none" });
      product.video = null;
    } else if (product.video && product.video.first !== first) {
      await sellerApi.request(videoPath(product.id), { method: "PATCH", body: { first } });
      product.video.first = first;
    }
    return null;
  } catch (error) {
    return error.message || "The video was not saved.";
  }
}

export function setupProductVideo(portal) {
  element("#choose-product-video").addEventListener("click", () => {
    element("#product-video-input").click();
  });
  element("#product-video-input").addEventListener("change", (event) => {
    chooseVideo(event.currentTarget.files[0]);
  });
  element("#remove-product-video").addEventListener("click", () => {
    const product = portal.editingProductId ? portal.product(portal.editingProductId) : null;
    chosen = null;
    element("#product-video-input").value = "";
    hidePreview();
    removing = Boolean(product?.video);
    element("#remove-product-video").hidden = true;
    element("#watch-product-video").hidden = true;
    element("#product-video-place").hidden = true;
    setStatus(removing ? "The video is removed when you save." : "No video");
  });
  element("#watch-product-video").addEventListener("click", async () => {
    const product = portal.editingProductId ? portal.product(portal.editingProductId) : null;
    if (!product?.video) return;
    try {
      const { url } = await sellerApi.request(videoPath(product.id));
      showPreview(url);
    } catch (error) {
      setStatus(error.message || "Could not load the video.", true);
    }
  });
}

// The form closed.
export function resetProductVideo() {
  chosen = null;
  removing = false;
  hidePreview();
  element("#product-video-input").value = "";
  setStatus("No video");
}
