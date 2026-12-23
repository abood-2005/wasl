import { sellerApi } from "../api.js";
import { showMessage } from "./helpers.js";

// Profile page: change your own password. It ends every session of the account, this one
// too, so the page goes back to sign-in, which says the password was changed.
export const changePasswordMethods = {
  async changePassword(form) {
    const data = new FormData(form);
    const newPassword = String(data.get("newPassword") ?? "");
    if (newPassword !== String(data.get("repeatPassword") ?? "")) {
      showMessage("#change-password-message", "The two new passwords are not the same.", true);
      form.elements.repeatPassword.focus();
      return;
    }

    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;
    showMessage("#change-password-message", "");
    try {
      await sellerApi.request("/api/auth/store/password", {
        method: "POST",
        body: {
          current_password: String(data.get("currentPassword") ?? ""),
          new_password: newPassword
        },
        responseType: "none"
      });
      form.reset();
      sellerApi.clearToken();
      window.location.replace("../sign_in_seller/sign_in.html?changed=1");
    } catch (error) {
      showMessage(
        "#change-password-message",
        error.message || "Could not change password.",
        true
      );
      button.disabled = false;
    }
  }
};

export function bindChangePassword(portal) {
  const form = document.querySelector("#change-password-form");
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    portal.changePassword(form);
  });
  // Passwords typed and left behind don't wait there when the page is opened again.
  document.querySelector('[data-page="profile"]').addEventListener("click", () => {
    form.reset();
    showMessage("#change-password-message", "");
  });
}
