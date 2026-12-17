import { apiRequest } from "../api.js";

// Profile page: turn two-step sign-in (a code from an authenticator app) on or off.
export class AdminTwoFactorView {
  constructor(card) {
    this.status = card.querySelector("#two-factor-status");
    this.startForm = card.querySelector("#two-factor-start-form");
    this.confirmForm = card.querySelector("#two-factor-confirm-form");
    this.offForm = card.querySelector("#two-factor-off-form");
    this.qr = card.querySelector("#two-factor-qr");
    this.secret = card.querySelector("#two-factor-secret");
    this.message = card.querySelector("#two-factor-message");
    this.qrUrl = null;

    this.startForm.addEventListener("submit", (event) => {
      event.preventDefault();
      this.startSetup();
    });
    this.confirmForm.addEventListener("submit", (event) => {
      event.preventDefault();
      this.turnOn();
    });
    this.offForm.addEventListener("submit", (event) => {
      event.preventDefault();
      this.turnOff();
    });
    card.querySelector("#two-factor-cancel").addEventListener("click", () => this.load());
  }

  show(text, error = false) {
    this.message.textContent = text;
    this.message.classList.toggle("error", error);
  }

  // Shows one form: "start" (it is off), "confirm" (scanning the QR code) or "off" (it is on).
  showStep(step) {
    this.startForm.hidden = step !== "start";
    this.confirmForm.hidden = step !== "confirm";
    this.offForm.hidden = step !== "off";
    if (step !== "confirm") this.clearQr();
    for (const form of [this.startForm, this.confirmForm, this.offForm]) {
      if (form.hidden) form.reset();
    }
  }

  clearQr() {
    if (this.qrUrl) URL.revokeObjectURL(this.qrUrl);
    this.qrUrl = null;
    this.qr.removeAttribute("src");
    this.secret.textContent = "";
  }

  async load() {
    this.show("");
    try {
      const { enabled } = await apiRequest("/api/auth/admin/two-factor");
      this.render(enabled);
    } catch (error) {
      this.status.textContent = "Could not check two-step sign-in.";
      this.showStep(null);
      this.show(error.message, true);
    }
  }

  // Every admin must use two-step sign-in, so it can't be turned off here. Lost phone: it is
  // reset in the database (backend/admin_two_factor.py), then set up again at sign-in.
  render(enabled) {
    this.status.textContent = enabled
      ? "On: sign-in asks for a code from your authenticator app. Every admin must use it."
      : "Off: set it up now. Every admin must use two-step sign-in.";
    this.showStep(enabled ? null : "start");
  }

  async send(form, path, body) {
    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;
    try {
      return await apiRequest(path, { method: "POST", body });
    } catch (error) {
      this.show(error.message || "Something went wrong. Please try again.", true);
      return null;
    } finally {
      button.disabled = false;
    }
  }

  async startSetup() {
    const data = new FormData(this.startForm);
    const result = await this.send(this.startForm, "/api/auth/admin/two-factor/setup", {
      current_password: String(data.get("currentPassword") ?? "")
    });
    if (!result) return;

    this.showStep("confirm");
    // The QR code comes as SVG text; a blob address shows it as a picture.
    this.qrUrl = URL.createObjectURL(new Blob([result.qrSvg], { type: "image/svg+xml" }));
    this.qr.src = this.qrUrl;
    this.secret.textContent = result.secret.replace(/(.{4})/g, "$1 ").trim();
    this.show("");
    this.confirmForm.querySelector('[name="code"]').focus();
  }

  async turnOn() {
    const data = new FormData(this.confirmForm);
    const result = await this.send(this.confirmForm, "/api/auth/admin/two-factor/enable", {
      code: String(data.get("code") ?? "").trim()
    });
    if (!result) return;

    this.render(true);
    this.show("Two-step sign-in is on. Other admin sessions were signed out.");
  }

  async turnOff() {
    const data = new FormData(this.offForm);
    const result = await this.send(this.offForm, "/api/auth/admin/two-factor/disable", {
      current_password: String(data.get("currentPassword") ?? ""),
      code: String(data.get("code") ?? "").trim()
    });
    if (!result) return;

    this.render(false);
    this.show("Two-step sign-in is off.");
  }
}
