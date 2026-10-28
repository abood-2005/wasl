import { createApiClient } from "../shared/api-client.js";

export const sellerApi = createApiClient({
  tokenKey: "wasl-store-api-token-v1",
  signInUrl: new URL("./sign_in_seller/sign_in.html", import.meta.url).href
});
