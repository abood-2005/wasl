import Ionicons from '@expo/vector-icons/Ionicons';
import * as Location from 'expo-location';
import { useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Alert, Linking, Modal, Platform, Pressable, StyleSheet, Text, View } from 'react-native';
import MapView, { PROVIDER_GOOGLE, type Region } from 'react-native-maps';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import type { Coords } from '@/checkout/addresses-context';
import type { StringKey } from '@/i18n/strings';
import { useSettings } from '@/settings/settings-context';

// How close the map zooms in on a pin: a few streets around it.
const CLOSE = { latitudeDelta: 0.004, longitudeDelta: 0.004 };
// Where the map starts if the phone's location can't be found: central Baghdad.
const START: Region = { latitude: 33.3152, longitude: 44.3661, latitudeDelta: 0.08, longitudeDelta: 0.08 };
const PIN_SIZE = 46;

// Finding the phone: stop as soon as it is this sure of where it is (metres), or after this long,
// keeping the best answer it gave. GPS often needs a few seconds, especially indoors.
const GOOD_ENOUGH_METRES = 25;
const LOOK_FOR_MS = 12000;
// Asks for the phone's location before the map opens, and says whether it was allowed.
// The phone shows its own question when it still can (an iPhone asks only once, Android until
// "Don't ask again"); after that, this offers to open the phone's Settings instead.
export async function askForLocation(t: (key: StringKey) => string): Promise<boolean> {
  const current = await Location.getForegroundPermissionsAsync();
  if (current.granted) return true;
  if (current.canAskAgain) {
    const answer = await Location.requestForegroundPermissionsAsync();
    return answer.granted;
  }
  Alert.alert(t('locationOffTitle'), t('locationOff'), [
    { text: t('cancel'), style: 'cancel' },
    { text: t('openSettings'), onPress: () => Linking.openSettings() },
  ]);
  return false;
}

// The name of the area around a pin, such as "Karrada, Baghdad", in the phone's language; undefined if unknown.
export async function placeNameAt(location: Coords): Promise<string | undefined> {
  try {
    const [place] = await Location.reverseGeocodeAsync(location);
    if (!place) return undefined;
    const parts = [place.district ?? place.subregion, place.city ?? place.region].filter(
      (part, index, all): part is string => !!part && all.indexOf(part) === index,
    );
    return parts.length > 0 ? parts.join(', ') : (place.name ?? undefined);
  } catch {
    // No answer (offline, for example): the address is shown as "Location on the map".
    return undefined;
  }
}

type Props = {
  // The pin saved before, if the customer is changing it.
  initial?: Coords;
  onConfirm: (coords: Coords) => void;
  onClose: () => void;
};

// A full-screen Google map to put the delivery address's pin on. Open it only after `askForLocation`
// allowed it. The pin stays in the middle of the screen and the customer moves the map under it.
export default function LocationPicker({ initial, onConfirm, onClose }: Props) {
  const { colors, isRTL, t } = useSettings();
  const insets = useSafeAreaInsets();
  const mapRef = useRef<MapView>(null);
  const [center, setCenter] = useState<Coords>(initial ?? { latitude: START.latitude, longitude: START.longitude });
  const [locating, setLocating] = useState(false);
  const [notFound, setNotFound] = useState(false);
  // The phone gives Mooda only an approximate location ("Precise" is off), which can be far off.
  const [approximate, setApproximate] = useState(false);
  // Set once the customer touches the map: from then on, a better fix no longer moves it.
  const touched = useRef(false);
  // Stops the current search for the phone's location, if one is running.
  const stopLooking = useRef<(() => void) | null>(null);

  function moveTo({ latitude, longitude }: Coords) {
    if (!touched.current) mapRef.current?.animateToRegion({ latitude, longitude, ...CLOSE }, 600);
  }

  // Shows the phone's location at once if it knows a recent one, then keeps asking GPS for up to
  // LOOK_FOR_MS, moving the map each time the answer gets more exact.
  async function goToMyLocation() {
    stopLooking.current?.();
    touched.current = false;
    setLocating(true);
    setNotFound(false);
    try {
      if (!(await Location.hasServicesEnabledAsync())) {
        // Android can show its "Turn on location" box; an iPhone can't, so the hint explains.
        if (Platform.OS === 'android') await Location.enableNetworkProviderAsync().catch(() => {});
        if (!(await Location.hasServicesEnabledAsync())) {
          setNotFound(true);
          return;
        }
      }

      const recent = await Location.getLastKnownPositionAsync({ maxAge: 60_000, requiredAccuracy: 100 }).catch(
        () => null,
      );
      if (recent) moveTo(recent.coords);

      const best = await new Promise<Location.LocationObjectCoords | null>((resolve) => {
        let found: Location.LocationObjectCoords | null = null;
        let subscription: Location.LocationSubscription | null = null;
        let done = false;
        const finish = () => {
          if (done) return;
          done = true;
          clearTimeout(timer);
          subscription?.remove();
          stopLooking.current = null;
          resolve(found);
        };
        const timer = setTimeout(finish, LOOK_FOR_MS);
        stopLooking.current = finish;
        Location.watchPositionAsync(
          { accuracy: Location.Accuracy.Highest, timeInterval: 1000, distanceInterval: 0 },
          ({ coords }) => {
            const metres = coords.accuracy ?? Infinity;
            if (!found || metres < (found.accuracy ?? Infinity)) {
              found = coords;
              moveTo(coords);
            }
            if (metres <= GOOD_ENOUGH_METRES) finish();
          },
          finish,
        )
          .then((started) => {
            subscription = started;
            if (done) started.remove();
          })
          .catch(finish);
      });

      // Neither a recent location nor a new one: the customer moves the map by hand.
      if (!best && !recent) setNotFound(true);
    } catch {
      setNotFound(true);
    } finally {
      setLocating(false);
    }
  }

  // A new pin starts at the phone's location; a saved pin starts where it was.
  useEffect(() => {
    Location.getForegroundPermissionsAsync()
      .then((permission) =>
        setApproximate(permission.ios?.accuracy === 'reduced' || permission.android?.accuracy === 'coarse'),
      )
      .catch(() => {});
    if (!initial) goToMyLocation();
    // Closing the map stops looking for the phone.
    return () => stopLooking.current?.();
    // Only when the map opens.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // A new pin starts at the phone's location; a saved pin starts where it was.
  useEffect(() => {
    if (!initial) goToMyLocation();
    // Only when the map opens.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <Modal animationType="slide" presentationStyle="fullScreen" onRequestClose={onClose}>
      {/* A modal is drawn outside the app's root view, so it needs its own direction. */}
      <View style={[styles.screen, { backgroundColor: colors.background, direction: isRTL ? 'rtl' : 'ltr' }]}>
        <MapView
          ref={mapRef}
          provider={PROVIDER_GOOGLE}
          style={styles.map}
          initialRegion={initial ? { ...initial, ...CLOSE } : START}
          showsUserLocation
          showsMyLocationButton={false}
          onTouchStart={() => {
            touched.current = true;
          }}
          onRegionChangeComplete={(region) => setCenter({ latitude: region.latitude, longitude: region.longitude })}
        />

        {/* The pin's point sits exactly on the middle of the map. */}
        <View style={styles.pinLayer}>
          <View style={styles.pin}>
            <Ionicons name="location" size={PIN_SIZE} color={colors.tint} />
          </View>
        </View>

        <View style={[styles.top, { top: insets.top + 10 }]}>
          <Pressable
            onPress={onClose}
            hitSlop={8}
            accessibilityLabel={t('close')}
            style={[styles.round, { backgroundColor: colors.card }]}>
            <Ionicons name="close" size={24} color={colors.text} />
          </Pressable>
          <View style={[styles.titlePill, { backgroundColor: colors.card }]}>
            <Text style={[styles.title, { color: colors.text }]}>{t('pinTitle')}</Text>
          </View>
          <View style={styles.roundSpace} />
        </View>

        <View style={[styles.bottom, { backgroundColor: colors.card, paddingBottom: insets.bottom + 16 }]}>
          <Pressable
            onPress={goToMyLocation}
            disabled={locating}
            accessibilityLabel={t('goToMyLocation')}
            style={[styles.round, styles.locate, { backgroundColor: colors.card }]}>
            {locating ? (
              <ActivityIndicator color={colors.tint} />
            ) : (
              <Ionicons name="navigate" size={22} color={colors.tint} />
            )}
          </Pressable>

          {approximate && !notFound ? (
            <Pressable onPress={() => Linking.openSettings()} accessibilityRole="link">
              <Text style={[styles.hint, { color: colors.danger, textAlign: 'left' }]}>
                {t('locationApproximate')}{' '}
                <Text style={styles.hintLink}>{t('openSettings')}</Text>
              </Text>
            </Pressable>
          ) : (
            <Text style={[styles.hint, { color: notFound ? colors.danger : colors.muted, textAlign: 'left' }]}>
              {notFound ? t('locationNotFound') : t('pinHint')}
            </Text>
          )}
          <Pressable onPress={() => onConfirm(center)} style={[styles.confirm, { backgroundColor: colors.tint }]}>
            <Text style={styles.confirmText}>{t('confirmLocation')}</Text>
          </Pressable>
        </View>
      </View>
    </Modal>
  );
}

// A small still map of a pinned address, for the address form.
export function PinPreview({ location }: { location: Coords }) {
  const { colors } = useSettings();

  return (
    <View style={styles.preview}>
      <MapView
        // A new pin draws a new map, centered on it.
        key={`${location.latitude},${location.longitude}`}
        provider={PROVIDER_GOOGLE}
        style={styles.map}
        initialRegion={{ ...location, ...CLOSE }}
        scrollEnabled={false}
        zoomEnabled={false}
        rotateEnabled={false}
        pitchEnabled={false}
        toolbarEnabled={false}
        liteMode
      />
      <View style={styles.pinLayer}>
        <View style={styles.smallPin}>
          <Ionicons name="location" size={34} color={colors.tint} />
        </View>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
  },
  map: {
    flex: 1,
  },
  pinLayer: {
    position: 'absolute',
    top: 0,
    right: 0,
    bottom: 0,
    left: 0,
    alignItems: 'center',
    justifyContent: 'center',
    pointerEvents: 'none',
  },
  pin: {
    // Lifts the icon so its point, not its middle, is on the map's center.
    marginBottom: PIN_SIZE,
  },
  smallPin: {
    marginBottom: 34,
  },
  preview: {
    height: 140,
    borderRadius: 14,
    overflow: 'hidden',
    pointerEvents: 'none',
  },
  top: {
    position: 'absolute',
    left: 16,
    right: 16,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
  },
  round: {
    width: 44,
    height: 44,
    borderRadius: 22,
    alignItems: 'center',
    justifyContent: 'center',
    boxShadow: '0px 4px 12px rgba(0, 0, 0, 0.15)',
  },
  roundSpace: {
    width: 44,
  },
  titlePill: {
    borderRadius: 22,
    paddingHorizontal: 18,
    paddingVertical: 11,
    boxShadow: '0px 4px 12px rgba(0, 0, 0, 0.15)',
  },
  title: {
    fontSize: 16,
    fontWeight: '700',
  },
  bottom: {
    gap: 14,
    borderTopLeftRadius: 26,
    borderTopRightRadius: 26,
    paddingHorizontal: 20,
    paddingTop: 20,
  },
  locate: {
    position: 'absolute',
    top: -60,
    end: 16,
  },
  hint: {
    fontSize: 15,
  },
  hintLink: {
    fontWeight: '700',
    textDecorationLine: 'underline',
  },
  confirm: {
    alignItems: 'center',
    borderRadius: 24,
    paddingVertical: 15,
  },
  confirmText: {
    color: '#FFFFFF',
    fontSize: 16,
    fontWeight: '700',
  },
});