import { adminCredentialKey, ownerCredentialKey, adminSessionKey, newDemoCredential } from "./demo-passwords.js";

const sellerStorageKey = "wasl-seller-demo-back-office-v1";
const demoOwnerEmail = "owner@demo.test";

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

  sellerData() {
    try {
      return JSON.parse(localStorage.getItem(sellerStorageKey));
    } catch {
      return null;
    }
  }

  renderPasswordTargets() {
    const previous = this.passwordAccount.value;
    this.passwordAccount.replaceChildren(new Option(`${this.profile.name} (${this.profile.email})`, "admin"));
    const savedAccounts = this.sellerData()?.accounts;
    const accounts = Array.isArray(savedAccounts) ? savedAccounts : [];
    const owner = accounts.find((account) => account.email?.toLowerCase() === demoOwnerEmail);
    this.passwordAccount.add(new Option(`${owner?.name ?? "Demo Owner"} (${demoOwnerEmail})`, `seller:${demoOwnerEmail}`));
    for (const account of accounts) {
      const email = account.email?.toLowerCase();
      if (!email || email === demoOwnerEmail) continue;
      this.passwordAccount.add(new Option(`${account.name} (${email})${account.blocked ? " — blocked" : ""}`, `seller:${email}`));
    }
    if ([...this.passwordAccount.options].some((option) => option.value === previous)) this.passwordAccount.value = previous;
  }

  async changePassword() {
    const data = new FormData(this.passwordForm);
    const target = String(data.get("account") ?? "");
    const password = String(data.get("password") ?? "");
    const confirmation = String(data.get("confirmPassword") ?? "");
    const show = (text, error = false) => {
      this.passwordMessage.textContent = text;
      this.passwordMessage.classList.toggle("error", error);
    };
    if (password.length < 8) return show("Use at least 8 characters.", true);
    if (password !== confirmation) return show("The passwords do not match.", true);

    try {
      const credential = await newDemoCredential(password);
      if (target === "admin") {
        localStorage.setItem(adminCredentialKey, JSON.stringify(credential));
        sessionStorage.setItem(adminSessionKey, credential.salt);
      } else if (target === `seller:${demoOwnerEmail}`) {
        localStorage.setItem(ownerCredentialKey, JSON.stringify(credential));
      } else if (target.startsWith("seller:")) {
        const sellerData = this.sellerData();
        const account = sellerData?.accounts?.find((item) => item.email?.toLowerCase() === target.slice(7));
        if (!account) return show("This Seller account is no longer available. Refresh the list.", true);
        account.salt = credential.salt;
        account.passwordHash = credential.passwordHash;
        localStorage.setItem(sellerStorageKey, JSON.stringify(sellerData));
      } else {
        return show("Choose an account.", true);
      }
      const label = this.passwordAccount.selectedOptions[0]?.textContent ?? "account";
      this.passwordForm.reset();
      this.renderPasswordTargets();
      show(`Password changed for ${label}. Use the new password at the next sign-in.`);
    } catch {
      show("Could not save the password in this browser.", true);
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
