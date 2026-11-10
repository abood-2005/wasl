import { useEffect, useState } from 'react';

import { apiGet, apiSend } from '@/data/api-client';
import { toOrder, type ApiOrder } from '@/data/orders-api';
import { toDetails, type ApiDetails } from '@/data/products-api';
import type { ProductCardItem } from '@/data/types';
import type { Language } from '@/i18n/strings';
import type { Order } from '@/orders/orders-context';

// The shopping assistant on the Mooda API (backend/ai.py and ai_chat.py): Claude finds products
// from the customer's own words and answers about their orders. It only reads; each message
// uses one of the customer's AI messages for the day.

// One turn of the conversation as the API wants it. `productIds` are the cards shown under an
// answer, so "the second one" can be found again.
export type ChatTurn = { role: 'user' | 'assistant'; text: string; productIds?: string[] };

export type AssistantAnswer = {
  reply: string;
  products: ProductCardItem[];
  orders: Order[];
  // The customer's AI messages left today.
  messagesLeft: number;
};

// The photo search's answer: what Claude saw, and the products most like it.
export type PhotoAnswer = {
  reply: string;
  products: ProductCardItem[];
  // The customer's photo searches left today.
  photosLeft: number;
};

// What is left of the customer's AI allowance today; null when the API can't say.
export type LeftToday = { messages: number | null; photos: number | null };

type ApiStatus = { available: boolean; messagesLeft: number | null; photosLeft: number | null };
type ApiAnswer = { reply: string; products: ApiDetails[]; orders: ApiOrder[]; messagesLeft: number };
type ApiPhotoAnswer = { reply: string; products: ApiDetails[]; photosLeft: number };

// An answer can take several searches; the API itself gives up after about a minute.
const ANSWER_TIMEOUT = 90000;
// The API reads at most this many recent turns; older ones are not sent.
const TURNS_SENT = 20;
// The API's longest message.
const LONGEST_TEXT = 2000;

// Whether the assistant is switched on, asked once while the app is open. A failed answer is
// asked again next time, so a moment offline doesn't hide the button until the app restarts.
let switchedOn: Promise<boolean> | null = null;

export function isAssistantOn(): Promise<boolean> {
  switchedOn ??= apiGet<ApiStatus>('/api/customer/ai')
    .then((status) => status.available === true)
    .catch(() => {
      switchedOn = null;
      return false;
    });
  return switchedOn;
}

// For the button on Home and Search: false until the API says the assistant is on.
export function useAssistantOn(): boolean {
  const [on, setOn] = useState(false);
  useEffect(() => {
    let current = true;
    isAssistantOn().then((value) => {
      if (current) setOn(value);
    });
    return () => {
      current = false;
    };
  }, []);
  return on;
}

// The signed-in customer's AI messages and photo searches left today.
export async function fetchLeftToday(token: string): Promise<LeftToday> {
  const status = await apiGet<ApiStatus>('/api/customer/ai', {}, token);
  return status.available
    ? { messages: status.messagesLeft, photos: status.photosLeft }
    : { messages: null, photos: null };
}

function toCard(details: ApiDetails): ProductCardItem {
  const { store, ...product } = toDetails(details);
  return { ...product, storeName: store.name };
}

// Products like the one in the photo (a JPEG in base64). Throws ApiError: code 'ai_daily_limit'
// when today's photos are used up, 'ai_bad_photo' for a file the API can't read,
// 'ai_unavailable' when the assistant is off or busy.
export async function searchByPhoto(token: string, image: string, language: Language): Promise<PhotoAnswer> {
  const answer = (await apiSend<ApiPhotoAnswer>('/api/customer/ai/photo', {
    method: 'POST',
    body: { image, language },
    token,
    timeout: ANSWER_TIMEOUT,
  })) as ApiPhotoAnswer;
  return { reply: answer.reply, products: answer.products.map(toCard), photosLeft: answer.photosLeft };
}

// The assistant's answer to the last turn (the customer's). Throws ApiError: code
// 'ai_daily_limit' when today's messages are used up, 'ai_unavailable' when it is off or busy.
export async function askAssistant(token: string, turns: ChatTurn[], language: Language): Promise<AssistantAnswer> {
  const messages = turns.slice(-TURNS_SENT).map((turn) => ({
    role: turn.role,
    text: turn.text.slice(0, LONGEST_TEXT),
    productIds: (turn.productIds ?? []).slice(0, 6),
  }));
  const answer = (await apiSend<ApiAnswer>('/api/customer/ai/chat', {
    method: 'POST',
    body: { messages, language },
    token,
    timeout: ANSWER_TIMEOUT,
  })) as ApiAnswer;
  return {
    reply: answer.reply,
    products: answer.products.map(toCard),
    orders: answer.orders.map(toOrder),
    messagesLeft: answer.messagesLeft,
  };
}
