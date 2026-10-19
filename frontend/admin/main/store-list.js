export class StoreListView {
  constructor(tableBody, searchInput, onManage) {
    this.tableBody = tableBody;
    this.searchInput = searchInput;
    this.onManage = onManage;
  }

  render(stores) {
    this.tableBody.replaceChildren();
    const query = this.searchInput.value.trim().toLowerCase();
    const visibleStores = stores.filter((store) =>
      [store.id, store.name, store.owner].some((value) =>
        String(value).toLowerCase().includes(query)
      )
    );

    if (visibleStores.length === 0) {
      const row = this.tableBody.insertRow();
      const cell = row.insertCell();
      cell.colSpan = 6;
      cell.textContent = query ? "No stores match this search." : "No stores yet.";
      return;
    }

    for (const store of visibleStores) {
      const row = this.tableBody.insertRow();

      const values = [
        store.name,
        store.owner,
        String(store.accounts.filter((account) => !account.deletedAt).length),
        store.subscription.amountIqd.toLocaleString("en-US"),
        store.createdAt
      ];

      for (const value of values) {
        row.insertCell().textContent = value;
      }

      const actionCell = row.insertCell();
      const manageButton = document.createElement("button");

      manageButton.type = "button";
      manageButton.className = "table-action";
      manageButton.textContent = "Manage";
      manageButton.addEventListener("click", () => this.onManage(store));

      actionCell.append(manageButton);
    }
  }
}
