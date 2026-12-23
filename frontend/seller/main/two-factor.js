import { sellerApi } from "../api.js";
import { showMessage, showStatus } from "./helpers.js";

// Profile page: turn two-step sign-in (a code from an authenticator app) on or off.
export const twoFactorMethods = {
  async loadTwoFactor() {
    const status = document.querySelector("#two-factor-status");
    showMessage("#two-factor-message", "");
    try {
      const result = await sellerApi.request("/api/store/two-factor");
      this.twoFactor = { enabled: result.enabled, requiredByStore: result.requiredByStore };
      this.renderTwoFactor();
    } catch (error) {
      status.textContent = "Could not check two-step sign-in.";
      this.showTwoFactorStep(null);
      showMessage("#two-factor-message", error.message, true);
    }
  },

  renderTwoFactor() {
    const { enabled, requiredByStore } = this.twoFactor;
    const note = !enabled
      ? "Sign-in asks only for your password"
      : requiredByStore
        ? "Your store requires it, so it stays on"
        : "Sign-in asks for a code from your authenticator app";
    showStatus("#two-factor-status", enabled ? "On" : "Off", enabled ? "live" : "", note);
    this.showTwoFactorStep(enabled ? (requiredByStore ? null : "off") : "start");
  },

  // Shows one form: "start" (it is off), "confirm" (scanning the QR code) or "off" (it is on).
  showTwoFactorStep(step) {
    const forms = {
      start: document.querySelector("#two-factor-start-form"),
      confirm: document.querySelector("#two-factor-confirm-form"),
      off: document.querySelector("#two-factor-off-form")
    };
    for (const [name, form] of Object.entries(forms)) {
      form.hidden = name !== step;
      if (form.hidden) form.reset();
    }
    if (step !== "confirm") {
      const qr = document.querySelector("#two-factor-qr");
      if (qr.src) URL.revokeObjectURL(qr.src);
      qr.removeAttribute("src");
      document.querySelector("#two-factor-secret").textContent = "";
    }
  },

  async sendTwoFactor(form, path, body) {
    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;
    try {
      return await sellerApi.request(path, { method: "POST", body });
    } catch (error) {
      showMessage(
        "#two-factor-message",
        error.message || "Something went wrong. Please try again.",
        true
      );
      return null;
    } finally {
      button.disabled = false;
    }
  },

  async startTwoFactorSetup(form) {
    const data = new FormData(form);
    const result = await this.sendTwoFactor(form, "/api/store/two-factor/setup", {
      current_password: String(data.get("currentPassword") ?? "")
    });
    if (!result) return;

    this.showTwoFactorStep("confirm");
    showStatus("#two-factor-status", "Setting up", "", "It turns on once you enter the code");
    // The QR code comes as SVG text; a blob address shows it as a picture.
    document.querySelector("#two-factor-qr").src = URL.createObjectURL(
      new Blob([result.qrSvg], { type: "image/svg+xml" })
    );
    document.querySelector("#two-factor-secret").textContent = result.secret
      .replace(/(.{4})/g, "$1 ")
      .trim();
    showMessage("#two-factor-message", "");
    document.querySelector('#two-factor-confirm-form [name="code"]').focus();
  },

  async turnOnTwoFactor(form) {
    const data = new FormData(form);
    const result = await this.sendTwoFactor(form, "/api/store/two-factor/enable", {
      code: String(data.get("code") ?? "").trim()
    });
    if (!result) return;

    this.twoFactor.enabled = true;
    this.renderTwoFactor();
    showMessage(
      "#two-factor-message",
      "Two-step sign-in is on. Your other sessions were signed out."
    );
  },

  async turnOffTwoFactor(form) {
    const data = new FormData(form);
    const result = await this.sendTwoFactor(form, "/api/store/two-factor/disable", {
      current_password: String(data.get("currentPassword") ?? ""),
      code: String(data.get("code") ?? "").trim()
    });
    if (!result) return;

    this.twoFactor.enabled = false;
    this.renderTwoFactor();
    showMessage(
      "#two-factor-message",
      "Two-step sign-in is off. Your other sessions were signed out."
    );
  }
};

export function bindTwoFactor(portal) {
  const forms = {
    "#two-factor-start-form": (form) => portal.startTwoFactorSetup(form),
    "#two-factor-confirm-form": (form) => portal.turnOnTwoFactor(form),
    "#two-factor-off-form": (form) => portal.turnOffTwoFactor(form)
  };
  for (const [selector, action] of Object.entries(forms)) {
    document.querySelector(selector).addEventListener("submit", (event) => {
      event.preventDefault();
      action(event.currentTarget);
    });
  }
  document
    .querySelector("#two-factor-cancel")
    .addEventListener("click", () => portal.loadTwoFactor());
  document
    .querySelector('[data-page="profile"]')
    .addEventListener("click", () => portal.loadTwoFactor());
}
