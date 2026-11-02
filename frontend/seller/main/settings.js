import { sellerApi } from "../api.js";
import { formatIqd, showMessage } from "./helpers.js";

const maxPhotoBytes = 8 * 1024 * 1024;

export const settingsMethods = {
  async loadSettings() {
    try {
      const settings = await sellerApi.request("/api/store/settings");
      this.applySettings(settings);

      const form = document.querySelector("#settings-form");
      form.elements.namedItem("storeName").value = settings.storeName;
      form.elements.namedItem("deliveryFeeIqd").value = settings.deliveryFeeIqd ?? "";
      form.elements.namedItem("area").value = settings.area ?? "";
      form.elements.namedItem("requireTwoFactor").checked = Boolean(settings.requireTwoFactor);
    } catch (error) {
      if (this.can("editStore")) {
        showMessage("#settings-message", error.message || "Could not load store settings.", true);
      }
    }
  },

  applySettings(settings) {
    this.store.name = settings.storeName;
    this.store.deliveryFeeIqd = settings.deliveryFeeIqd;
    this.renderHeaderAndProfile();
    this.renderOrderPricePreview();
    document.querySelector("#settlement-fee").textContent =
      settings.deliveryFeeIqd == null ? "Unavailable" : formatIqd(settings.deliveryFeeIqd);
  },

  async saveSettings(form) {
    if (!this.can("editStore")) return;

    const data = new FormData(form);
    const storeName = String(data.get("storeName")).trim();
    const deliveryFeeIqd = Number(data.get("deliveryFeeIqd"));
    const requireTwoFactor = data.get("requireTwoFactor") === "on";
    // Left out while "Not set" is chosen, so the API keeps what is saved.
    const area = String(data.get("area") || "") || undefined;
    if (!storeName || !Number.isInteger(deliveryFeeIqd) || deliveryFeeIqd < 0) {
      return showMessage("#settings-message", "Enter a store name and a valid delivery fee.", true);
    }

    const saveButton = form.querySelector('button[type="submit"]');
    saveButton.disabled = true;
    try {
      const settings = await sellerApi.request("/api/store/settings", {
        method: "PUT",
        body: { storeName, deliveryFeeIqd, requireTwoFactor, area }
      });
      this.applySettings(settings);
      this.twoFactor.requiredByStore = settings.requireTwoFactor;
      this.renderTwoFactor();
      showMessage("#settings-message", "Store settings saved.");
    } catch (error) {
      form.elements.namedItem("requireTwoFactor").checked = this.twoFactor.requiredByStore;
      showMessage("#settings-message", error.message || "Could not save store settings.", true);
    } finally {
      saveButton.disabled = false;
    }
  },

  async loadStorePhoto() {
    if (!this.store.hasPhoto) return;
    // Versioned like product photos, so the browser keeps it until it changes.
    const version = this.store.photoVersion
      ? `?v=${encodeURIComponent(this.store.photoVersion)}`
      : "";
    try {
      let photo;
      try {
        photo = await sellerApi.request(`/api/store/photo${version}`, { responseType: "blob" });
      } catch (error) {
        if (error.status === 404) return; // No store photo yet.
        throw error;
      }
      if (this.store.photoUrl?.startsWith("blob:")) URL.revokeObjectURL(this.store.photoUrl);
      this.store.photoUrl = URL.createObjectURL(photo);
      this.renderHeaderAndProfile();
    } catch {
      showMessage("#photo-message", "Could not load the store photo.", true);
    }
  },

  async setStorePhoto(file) {
    if (!this.can("editStore") || !file) return;
    if (
      !["image/png", "image/jpeg"].includes(file.type) ||
      file.size === 0 ||
      file.size > maxPhotoBytes
    ) {
      showMessage("#photo-message", "Choose a PNG or JPEG photo under 8 MB.", true);
      return;
    }

    const button = document.querySelector("#choose-store-photo");
    button.disabled = true;
    showMessage("#photo-message", "Saving photo...");
    try {
      await sellerApi.request("/api/store/photo", { method: "PUT", file, responseType: "none" });
      if (this.store.photoUrl?.startsWith("blob:")) URL.revokeObjectURL(this.store.photoUrl);
      this.store.photoUrl = URL.createObjectURL(file);
      document.querySelector("#store-photo-filename").textContent = file.name;
      this.renderHeaderAndProfile();
      showMessage("#photo-message", "Store photo saved.");
    } catch (error) {
      showMessage("#photo-message", error.message || "Could not save the store photo.", true);
    } finally {
      button.disabled = false;
    }
  }
};

export function bindSettings(portal) {
  document.querySelector("#settings-form").addEventListener("submit", (event) => {
    event.preventDefault();
    portal.saveSettings(event.currentTarget);
  });
  document.querySelector("#choose-store-photo").addEventListener("click", () => {
    document.querySelector("#store-photo-input").click();
  });
  document.querySelector("#store-photo-input").addEventListener("change", (event) => {
    portal.setStorePhoto(event.currentTarget.files[0]);
  });
}
