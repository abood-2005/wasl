export class StoreFormView {
  constructor(form, showButton, cancelButton, onCreate) {
    this.form = form;
    this.onCreate = onCreate;

    showButton.addEventListener("click", () => {
      this.form.hidden = false;
      this.form.querySelector('input[name="name"]').focus();
    });

    cancelButton.addEventListener("click", () => {
      this.hide();
    });

    this.form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const button = this.form.querySelector('button[type="submit"]');
      if (button) button.disabled = true;

      try {
        const data = Object.fromEntries(new FormData(this.form));
        const result = await this.onCreate(data);

        if (!result.ok) {
          window.alert(result.message);
          return;
        }

        this.form.reset();
        this.hide();
      } catch (error) {
        window.alert(error.message || "Could not create store.");
      } finally {
        if (button) button.disabled = false;
      }
    });
  }

  hide() {
    this.form.hidden = true;
  }
}
