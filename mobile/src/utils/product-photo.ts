import { ImageManipulator, SaveFormat } from 'expo-image-manipulator';
import * as ImagePicker from 'expo-image-picker';
import { Alert, Linking } from 'react-native';

import type { StringKey } from '@/i18n/strings';

// A photo for the shopping assistant's search by photo: taken with the camera or chosen from the
// phone's photos, then made smaller (at most LONGEST_SIDE pixels, JPEG), so it is quick to send
// and cheap to read. The original photo is never sent.

const LONGEST_SIDE = 1024;
const JPEG_QUALITY = 0.7;

export type ProductPhoto = {
  // The smaller copy on the phone, shown in the chat.
  uri: string;
  // The same copy in base64, sent to the API.
  base64: string;
};

// The camera permission: the phone asks while it still can (an iPhone asks only once, Android
// until "Don't ask again"); after that, this offers to open the phone's Settings instead.
async function askForCamera(t: (key: StringKey) => string): Promise<boolean> {
  const current = await ImagePicker.getCameraPermissionsAsync();
  if (current.granted) return true;
  if (current.canAskAgain) {
    const answer = await ImagePicker.requestCameraPermissionsAsync();
    return answer.granted;
  }
  Alert.alert(t('cameraOffTitle'), t('cameraOff'), [
    { text: t('cancel'), style: 'cancel' },
    { text: t('openSettings'), onPress: () => Linking.openSettings() },
  ]);
  return false;
}

// The photo, ready to send; null when the customer cancelled or didn't allow the camera.
export async function pickProductPhoto(
  source: 'camera' | 'library',
  t: (key: StringKey) => string,
): Promise<ProductPhoto | null> {
  if (source === 'camera' && !(await askForCamera(t))) return null;
  const options: ImagePicker.ImagePickerOptions = { mediaTypes: 'images', quality: 1 };
  const picked =
    source === 'camera'
      ? await ImagePicker.launchCameraAsync(options)
      : await ImagePicker.launchImageLibraryAsync(options);
  const asset = picked.canceled ? null : picked.assets[0];
  if (!asset) return null;

  // Decoded at most twice the final size, so a 50-megapixel photo never fills the phone's memory.
  const context = ImageManipulator.manipulate(asset.uri, {
    maxWidth: LONGEST_SIDE * 2,
    maxHeight: LONGEST_SIDE * 2,
  });
  if (asset.width >= asset.height && asset.width > LONGEST_SIDE) {
    context.resize({ width: LONGEST_SIDE });
  } else if (asset.height > asset.width && asset.height > LONGEST_SIDE) {
    context.resize({ height: LONGEST_SIDE });
  }
  const image = await context.renderAsync();
  const saved = await image.saveAsync({ compress: JPEG_QUALITY, format: SaveFormat.JPEG, base64: true });
  if (!saved.base64) return null;
  // Only the photo's own data: some platforms put a "data:image/jpeg;base64," label first.
  return { uri: saved.uri, base64: saved.base64.replace(/^data:[^,]*,/, '') };
}
