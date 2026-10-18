export class DemoAccountService {
  activeOwnerCount(store) {
    return store.accounts.filter(
      (account) => !account.deletedAt && account.role === "Owner" && !account.blocked
    ).length;
  }

  createAccount(store, data) {
    const name = String(data.name ?? "").trim();
    const email = String(data.email ?? "").trim().toLowerCase();
    const role = String(data.role ?? "");

    if (!name || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      return { ok: false, message: "Enter a name and valid email." };
    }

    if (!["Owner", "Seller", "Accountant"].includes(role)) {
      return { ok: false, message: "Choose a valid role." };
    }

    const emailAlreadyUsed = store.accounts.some(
      (account) => !account.deletedAt && account.email.toLowerCase() === email
    );

    if (emailAlreadyUsed) {
      return {
        ok: false,
        message: "An account with this email already exists in the store."
      };
    }

    const account = {
      name,
      email,
      role,
      blocked: false
    };

    store.accounts.push(account);
    return { ok: true, account };
  }

  changeRole(store, account, newRole) {
    if (account.deletedAt) return { ok: false, message: "Account was deleted." };
    const removingActiveOwner =
      account.role === "Owner" &&
      !account.blocked &&
      newRole !== "Owner";

    if (removingActiveOwner && this.activeOwnerCount(store) === 1) {
      return {
        ok: false,
        message: "A store must have at least one active Owner."
      };
    }

    account.role = newRole;
    return { ok: true };
  }

  toggleBlocked(store, account) {
    if (account.deletedAt) return { ok: false, message: "Account was deleted." };
    const blockingLastOwner =
      !account.blocked &&
      account.role === "Owner" &&
      this.activeOwnerCount(store) === 1;

    if (blockingLastOwner) {
      return {
        ok: false,
        message: "A store must have at least one active Owner."
      };
    }

    account.blocked = !account.blocked;
    return { ok: true };
  }

  deleteAccount(store, account) {
    if (!store.accounts.includes(account) || account.deletedAt) {
      return { ok: false, message: "Account was not found." };
    }

    if (
      account.role === "Owner" &&
      !account.blocked &&
      this.activeOwnerCount(store) === 1
    ) {
      return {
        ok: false,
        message: "A store must have at least one active Owner."
      };
    }

    account.deletedAt = new Date().toISOString();
    return { ok: true };
  }
}
