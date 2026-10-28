export class SellerNavigation {
  constructor() {
    this.buttons = [...document.querySelectorAll(".nav-button")];
    this.pages = [...document.querySelectorAll("[data-view]")];
  }

  start(allowedPages) {
    this.allowedPages = new Set(allowedPages);
    this.buttons.forEach((button) => {
      button.hidden = !this.allowedPages.has(button.dataset.page);
      button.addEventListener("click", () => this.showPage(button.dataset.page));
    });
    this.showPage(this.allowedPages.has("overview") ? "overview" : allowedPages[0]);
  }

  showPage(pageName) {
    if (!this.allowedPages.has(pageName)) return;
    this.buttons.forEach((button) => {
      const active = button.dataset.page === pageName;
      button.classList.toggle("is-active", active);
      if (active) button.setAttribute("aria-current", "page");
      else button.removeAttribute("aria-current");
    });
    this.pages.forEach((page) => {
      page.hidden = page.dataset.view !== pageName;
    });
  }
}
