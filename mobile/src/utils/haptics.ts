import * as Haptics from 'expo-haptics';

// Small vibrations that confirm a tap. If the phone has no vibration (or it is turned off),
// nothing happens and nothing breaks.

// A light tap, for ♡ (saving or removing a product or store).
export function tapFeedback() {
  Haptics.impactAsync(Haptics.ImpactFeedbackStyle.Light).catch(() => {});
}

// A short "done" pattern, for adding to the cart.
export function successFeedback() {
  Haptics.notificationAsync(Haptics.NotificationFeedbackType.Success).catch(() => {});
}