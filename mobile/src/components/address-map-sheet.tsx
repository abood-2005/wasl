import Ionicons from '@expo/vector-icons/Ionicons';
import { Linking, Modal, Platform, Pressable, StyleSheet, Text, View } from 'react-native';
import MapView, { Marker, PROVIDER_GOOGLE } from 'react-native-maps';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import type { Address } from '@/checkout/addresses-context';
import { addressTitle, labelIcon, labelText } from '@/components/address-form';
import type { Governorate } from '@/data/checkout-api';
import { useSettings } from '@/settings/settings-context';

// How close the map zooms in on the pin: a few streets around it.
const CLOSE = { latitudeDelta: 0.004, longitudeDelta: 0.004 };

type Props = {
  address: Address;
  governorates: Governorate[];
  onEdit: () => void;
  onClose: () => void;
};

// Saved addresses -> tap an address: its pin on the map, its name and details, and a button
// to open it in Google Maps. An address typed in without a pin says so and offers Edit to add one.
export default function AddressMapSheet({ address, governorates, onEdit, onClose }: Props) {
  const { colors, isRTL, language, t } = useSettings();
  const insets = useSafeAreaInsets();
  const place = addressTitle(address, governorates, language, t('pinnedLocation'));
  const name = labelText(address.label, t);
  const pin = address.location;

  function openInMaps() {
    if (!pin) return;
    const query = `${pin.latitude.toFixed(6)},${pin.longitude.toFixed(6)}`;
    Linking.openURL(`https://www.google.com/maps/search/?api=1&query=${query}`).catch(() => {});
  }

  return (
    <Modal animationType="slide" presentationStyle="pageSheet" onRequestClose={onClose}>
      {/* A modal is drawn outside the app's root view, so it needs its own direction. */}
      <View
        style={[
          styles.sheet,
          {
            backgroundColor: colors.background,
            direction: isRTL ? 'rtl' : 'ltr',
            paddingTop: Platform.OS === 'ios' ? 0 : insets.top,
            paddingBottom: insets.bottom + 12,
          },
        ]}>
        <View style={[styles.header, { borderColor: colors.border }]}>
          <View style={styles.headerTitle}>
            <Ionicons name={labelIcon(address.label)} size={22} color={colors.tint} />
            <Text style={[styles.title, { color: colors.text }]} numberOfLines={1}>
              {name ?? place}
            </Text>
          </View>
          <Pressable onPress={onClose} hitSlop={12} accessibilityLabel={t('close')}>
            <Ionicons name="close" size={26} color={colors.text} />
          </Pressable>
        </View>

        {pin ? (
          <MapView
            provider={PROVIDER_GOOGLE}
            style={styles.map}
            initialRegion={{ ...pin, ...CLOSE }}
            rotateEnabled={false}
            pitchEnabled={false}
            toolbarEnabled={false}>
            <Marker coordinate={pin} pinColor={colors.tint} />
          </MapView>
        ) : (
          <View style={[styles.noPin, { backgroundColor: colors.surface }]}>
            <Ionicons name="map-outline" size={40} color={colors.muted} />
            <Text style={[styles.noPinText, { color: colors.muted }]}>{t('addressNoPin')}</Text>
          </View>
        )}

        <View style={styles.details}>
          {name && <Text style={[styles.place, { color: colors.text, textAlign: 'left' }]}>{place}</Text>}
          {address.street !== '' && (
            <Text style={[styles.detail, { color: colors.muted, textAlign: 'left' }]}>{address.street}</Text>
          )}
          {address.landmark !== '' && (
            <Text style={[styles.detail, { color: colors.muted, textAlign: 'left' }]}>{address.landmark}</Text>
          )}
        </View>

        <View style={styles.buttons}>
          <Pressable onPress={onEdit} style={[styles.button, styles.outline, { borderColor: colors.border }]}>
            <Ionicons name="create-outline" size={18} color={colors.text} />
            <Text style={[styles.buttonText, { color: colors.text }]}>{t('edit')}</Text>
          </Pressable>
          {pin && (
            <Pressable
              onPress={openInMaps}
              style={[styles.button, styles.wide, { backgroundColor: colors.tint }]}>
              <Ionicons name="navigate-outline" size={18} color="#FFFFFF" />
              {/* Smaller letters rather than out of the button on a narrow phone. */}
              <Text
                numberOfLines={1}
                adjustsFontSizeToFit
                minimumFontScale={0.7}
                style={[styles.buttonText, styles.shrink, { color: '#FFFFFF' }]}>
                {t('openInMaps')}
              </Text>
            </Pressable>
          )}
        </View>
      </View>
    </Modal>
  );
}

const styles = StyleSheet.create({
  sheet: {
    flex: 1,
  },
  header: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    gap: 12,
    padding: 16,
    borderBottomWidth: 1,
  },
  headerTitle: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
  },
  title: {
    flexShrink: 1,
    fontSize: 18,
    fontWeight: '600',
  },
  map: {
    flex: 1,
  },
  noPin: {
    flex: 1,
    alignItems: 'center',
    justifyContent: 'center',
    gap: 12,
    margin: 16,
    borderRadius: 22,
    padding: 24,
  },
  noPinText: {
    fontSize: 15,
    lineHeight: 22,
    textAlign: 'center',
  },
  details: {
    gap: 4,
    paddingHorizontal: 16,
    paddingTop: 16,
  },
  place: {
    fontSize: 16,
    fontWeight: '700',
  },
  detail: {
    fontSize: 14,
  },
  buttons: {
    flexDirection: 'row',
    gap: 10,
    paddingHorizontal: 16,
    paddingTop: 16,
  },
  button: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 6,
    height: 50,
    borderRadius: 25,
  },
  outline: {
    borderWidth: 1,
  },
  // "Open in Google Maps" is longer than "Edit": more of the row.
  wide: {
    flex: 1.6,
    paddingHorizontal: 14,
  },
  shrink: {
    flexShrink: 1,
  },
  buttonText: {
    fontSize: 16,
    fontWeight: '700',
  },
});
