import type { Color } from '@/data/colors';
import type { Product, Size } from '@/data/types';

// How many pieces of one size and colour the customer can buy now (the cart, checkout and the
// product page). A product with colours needs one of its colours in stock; a colour it no
// longer has, or a colour on a product without colours, counts as none left.
export function piecesLeft(product: Product, size: Size | null, color: Color | null): number {
  if (product.colors) {
    const option = product.colors.find((other) => other.color === color);
    if (!option) return 0;
    if (option.sizeStock) return size ? (option.sizeStock[size] ?? 0) : 0;
    return option.stock;
  }
  if (color) return 0;
  return size ? (product.sizeStock?.[size] ?? 0) : product.stock;
}
