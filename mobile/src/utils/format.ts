export function formatPrice(price: number, currency: string) {
  return `${price.toLocaleString('en-US')} ${currency}`;
}

// Short counts for ratings: 950 -> "950", 1240 -> "1.2K", 12000 -> "12K".
export function formatCount(count: number) {
  if (count < 1000) {
    return String(count);
  }
  return `${(count / 1000).toFixed(1).replace(/\.0$/, '')}K`;
}

// Reads an amount typed with Western or Arabic digits ("25000" or "٢٥٠٠٠").
// Returns null when nothing was typed.
export function parseAmount(text: string): number | null {
  const digits = text
    .replace(/[٠-٩]/g, (d) => String(d.charCodeAt(0) - 0x0660))
    .replace(/[۰-۹]/g, (d) => String(d.charCodeAt(0) - 0x06f0))
    .replace(/[^0-9]/g, '');
  return digits === '' ? null : Number(digits);
}