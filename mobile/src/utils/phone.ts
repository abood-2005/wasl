import { toWesternDigits } from '@/utils/format';

// Iraqi mobile numbers: +964, then 10 digits that start with 7 (for example +964 770 123 4567).
// The app keeps only those 10 digits while the customer types.

// Whatever was typed or pasted ("0770 123 4567", "+964770…", Arabic digits) → "7701234567".
export function localDigits(text: string) {
  let digits = toWesternDigits(text).replace(/\D/g, '');
  if (digits.startsWith('964')) digits = digits.slice(3);
  if (digits.startsWith('0')) digits = digits.slice(1);
  return digits.slice(0, 10);
}

export function isValidLocal(digits: string) {
  return /^7\d{9}$/.test(digits);
}

// "7701234567" → "770 123 4567", also while it is still being typed.
export function groupLocal(digits: string) {
  return [digits.slice(0, 3), digits.slice(3, 6), digits.slice(6)].filter(Boolean).join(' ');
}

// The full number as stored and sent to the backend: "+9647701234567".
export function fullPhone(digits: string) {
  return `+964${digits}`;
}

// "+9647701234567" → "+964 770 123 4567" for showing on screen.
export function displayPhone(phone: string) {
  return `+964 ${groupLocal(localDigits(phone))}`;
}