
import { apiRequest, clearAdminToken } from "../api.js";


export class AdminProfileView {
  constructor(section, profile, headerProfile) {
    this.section = section;
    this.profile = profile;
    this.photoUrl = null;

    this.name = section.querySelector("#profile-name");
    this.email = section.querySelector("#profile-email");
    this.role = section.querySelector("#profile-role");
    this.initials = section.querySelector("#profile-initials");
    this.photo = section.querySelector("#profile-photo");
    this.photoInput = section.querySelector("#profile-photo-input");
    this.fileName = section.querySelector("#profile-file-name");
    this.passwordForm = section.querySelector("#profile-password-form");
    this.passwordAccount = section.querySelector("#profile-password-account");
    this.passwordMessage = section.querySelector("#profile-password-message");

    this.headerName = headerProfile.querySelector("#header-profile-name");
    this.headerInitials = headerProfile.querySelector(
      "#header-profile-initials"
    );
    this.headerPhoto = headerProfile.querySelector("#header-profile-photo");

    this.photoInput.addEventListener("change", () => this.previewPhoto());
    this.passwordForm.addEventListener("submit", (event) => {
      event.preventDefault();
      this.changePassword();
    });

    window.addEventListener("beforeunload", () => {
      if (this.photoUrl) URL.revokeObjectURL(this.photoUrl);
    });
  }

  render() {
    this.name.textContent = this.profile.name;
    this.email.textContent = this.profile.email;
    this.role.textContent = this.profile.role;
    this.initials.textContent = this.profile.initials;

    this.headerName.textContent = this.profile.name;
    this.headerInitials.textContent = this.profile.initials;
    this.renderPasswordTargets();
  }


  renderPasswordTargets() {
  this.passwordAccount.replaceChildren(
    new Option(`${this.profile.name} (${this.profile.email})`, "admin")
  );
}

  async changePassword() {
  const data = new FormData(this.passwordForm);
  const target = String(data.get("account") ?? "");
  const currentPassword = String(data.get("currentPassword") ?? "");
  const newPassword = String(data.get("password") ?? "");
  const confirmation = String(data.get("confirmPassword") ?? "");

  const show = (text, error = false) => {
    this.passwordMessage.textContent = text;
    this.passwordMessage.classList.toggle("error", error);
  };

  if (target !== "admin") {
    return show("Seller account passwords are not connected here yet.", true);
  }
  if (!currentPassword) return show("Enter your current password.", true);
  if (newPassword.length < 12) return show("Use at least 12 characters.", true);
  if (newPassword !== confirmation) {
    return show("The passwords do not match.", true);
  }

  const button = this.passwordForm.querySelector('button[type="submit"]');
  button.disabled = true;

  try {
    await apiRequest("/api/auth/admin/password", {
      method: "POST",
      body: {
        current_password: currentPassword,
        new_password: newPassword
      }
    });

    this.passwordForm.reset();
    try {
      clearAdminToken();
    } catch {
      // The server has already invalidated the session.
    }
    window.alert("Password changed. Sign in again.");
    window.location.replace("../sign_in/sign_in.html");
  } catch (error) {
    show(error.message || "Could not change the password.", true);
  } finally {
    button.disabled = false;
  }
}

  previewPhoto() {
    const file = this.photoInput.files[0];
    if (!file) return;

    const allowedTypes = ["image/png", "image/jpeg"];
    const maximumSize = 2 * 1024 * 1024;

    if (!allowedTypes.includes(file.type) || file.size > maximumSize) {
      window.alert("Choose a PNG or JPEG image smaller than 2 MB.");
      this.photoInput.value = "";
      return;
    }

    if (this.photoUrl) URL.revokeObjectURL(this.photoUrl);

    this.photoUrl = URL.createObjectURL(file);

    this.photo.src = this.photoUrl;
    this.photo.hidden = false;
    this.initials.hidden = true;

    this.headerPhoto.src = this.photoUrl;
    this.headerPhoto.hidden = false;
    this.headerInitials.hidden = true;

    this.fileName.textContent = file.name;
  }
}
