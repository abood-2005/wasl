export class ApiOrderPreviewView {
  constructor(form, preview, copyButton) {
    this.form = form;
    this.preview = preview;
    this.copyButton = copyButton;

    this.form.addEventListener("submit", (event) => {
      event.preventDefault();
      this.renderRequest();
    });

    this.copyButton.addEventListener("click", () => {
      this.copyRequest();
    });
  }

  renderRequest() {
    const fields = Object.fromEntries(new FormData(this.form));
    const quantity = Number(fields.quantity);

    if (!Number.isSafeInteger(quantity) || quantity < 1) {
      window.alert("Quantity must be a whole number above zero.");
      return;
    }

    const request = {
      external_reference: fields.reference.trim(),
      customer: {
        name: fields.customerName.trim(),
        phone: fields.customerPhone.trim(),
        address: fields.address.trim()
      },
      items: [
        {
          sku: fields.sku.trim(),
          quantity
        }
      ]
    };

    this.preview.textContent = JSON.stringify(request, null, 2);
    this.copyButton.disabled = false;
  }

  async copyRequest() {
    try {
      await navigator.clipboard.writeText(this.preview.textContent);
      this.copyButton.textContent = "Copied";

      window.setTimeout(() => {
        this.copyButton.textContent = "Copy JSON";
      }, 1500);
    } catch {
      window.alert("Could not copy automatically. Select and copy the JSON.");
    }
  }
}