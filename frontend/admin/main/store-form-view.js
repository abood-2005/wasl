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

    this.form.addEventListener("submit", (event) => {
      event.preventDefault();

      const data = Object.fromEntries(new FormData(this.form));
      const result = this.onCreate(data);

      if (!result.ok) {
        window.alert(result.message);
        return;
      }

      this.form.reset();
      this.hide();
    });
  }

  hide() {
    this.form.hidden = true;
  }
}