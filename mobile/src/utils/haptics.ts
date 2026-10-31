import * as Haptics from 'expo-haptics';

// Small vibrations that confirm a tap. If the phone has no vibration (or it is turned off),
// nothing happens and nothing breaks.

// A light tap, for ♡ (saving or removing a product or store).
export function tapFeedback() {
  Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light).catch(() => {});
}

// A firmer tap, for holding a product to see its photo big.
export function peekFeedback() {
  Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Medium).catch(() => {});
}

// A short "done" pattern
export function successFeedback() {
  Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success).catch(() => {});
}