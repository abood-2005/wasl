import { sellerApi } from "../api.js";

// "Contact Mooda" in the header: a WhatsApp chat with Mooda's support number, which the API gives
// (the Railway setting SUPPORT_WHATSAPP). It stays hidden when no number is set.
export async function showWhatsAppContact(storeName) {
  const link = document.querySelector("#seller-contact-whatsapp");
  try {
    const contact = await sellerApi.request("/api/contact", { authenticated: false });
    if (!contact?.whatsapp) return;
    const text = storeName
      ? `Hello Mooda, I'm writing from the store "${storeName}".`
      : "Hello Mooda, I need help with my store.";
    link.href = `https://wa.me/${contact.whatsapp}?text=${encodeURIComponent(text)}`;
    link.hidden = false;
  } catch {
    // No button when the API can't say.
  }
}
