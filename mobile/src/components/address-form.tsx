import Ionicons from '@expo/vector-icons/Ionicons';
import { useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import type { Address, Coords, NewAddress } from '@/checkout/addresses-context';
import LocationPicker, { askForLocation, PinPreview, placeNameAt } from '@/components/location-picker';
import OptionPicker from '@/components/option-picker';
import { placeNames, type Governorate } from '@/data/checkout-api';
import type { Language, StringKey } from '@/i18n/strings';
import { useSettings } from '@/settings/settings-context';

// The address parts used by Checkout, Saved addresses and by "Change address" on an order.
// An address is either pinned on the map (the pin plus optional details), or typed in
// (governorate, region, street and landmark).

// What `AddressChoices` returns when the customer picks "New address" instead of a saved one.
export const NEW_ADDRESS = 'new';

export type AddressDraft = {
  governorateId: string | null;
  regionId: string | null;
  // Street, alley and house number; for a pinned address, the optional extra details.
  street: string;
  landmark: string;
  location?: Coords;
  placeName?: string;
  // 'home', 'work', the customer's own words, or undefined for no name.
  label?: string;
};

export const EMPTY_DRAFT: AddressDraft = { governorateId: null, regionId: null, street: '', landmark: '' };

// A saved address as a draft, to edit it.
export function draftFrom(address: NewAddress): AddressDraft {
  return {
    governorateId: address.governorateId ?? null,
    regionId: address.regionId ?? null,
    street: address.street,
    landmark: address.landmark,
    location: address.location,
    placeName: address.placeName,
    label: address.label,
  };
}

// The longest name a customer can give an address.
export const LABEL_MAX = 30;

function cleanLabel(label: string | undefined): string | undefined {
  const clean = label?.trim().slice(0, LABEL_MAX);
  return clean ? clean : undefined;
}

// The finished address, or null while something is still missing.
export function completeAddress(draft: AddressDraft): NewAddress | null {
  const street = draft.street.trim();

  // A pin is enough on its own; the details only help the driver find the door.
  const label = cleanLabel(draft.label);
  if (draft.location) {
    const pinned: NewAddress = { street, landmark: '', location: draft.location };
    if (draft.placeName) pinned.placeName = draft.placeName;
    if (label) pinned.label = label;
    return pinned;
  }

  const landmark = draft.landmark.trim();
  if (!draft.governorateId || !draft.regionId || street.length < 3 || landmark.length < 2) return null;
  const typed: NewAddress = { governorateId: draft.governorateId, regionId: draft.regionId, street, landmark };
  if (label) typed.label = label;
  return typed;
}

// What a typed address still needs (the first missing part), for the line under a grey
// button; null when the address is complete.
export function missingAddressPart(draft: AddressDraft): StringKey | null {
  if (completeAddress(draft)) return null;
  if (!draft.governorateId) return 'addressNeedsGovernorate';
  if (!draft.regionId) return 'addressNeedsRegion';
  if (draft.street.trim().length < 3) return 'addressNeedsStreet';
  return 'addressNeedsLandmark';
}

// One line saying what the address still needs; nothing once it is complete.
export function AddressMissing({ draft }: { draft: AddressDraft }) {
  const { colors, t } = useSettings();
  const missing = missingAddressPart(draft);
  if (!missing) return null;
  return (
    <View style={styles.missing} accessibilityLiveRegion="polite">
      <Ionicons name="information-circle-outline" size={18} color={colors.muted} />
      <Text style={[styles.missingText, { color: colors.muted }]}>{t(missing)}</Text>
    </View>
  );
}

// The address's name as the customer reads it: "Home", "Work" or their own words.
export function labelText(label: string | undefined, t: (key: StringKey) => string): string | undefined {
  if (label === 'home') return t('labelHome');
  if (label === 'work') return t('labelWork');
  return label || undefined;
}

export function labelIcon(label: string | undefined): keyof typeof Ionicons.glyphMap {
  if (label === 'home') return 'home-outline';
  if (label === 'work') return 'briefcase-outline';
  return label ? 'bookmark-outline' : 'location-outline';
}

// Name this address: Home, Work, or Other with the customer's own words. Tapping the chosen one
// again takes the name away.
export function LabelPicker({ label, onChange }: { label?: string; onChange: (label: string | undefined) => void }) {
  const { colors, t } = useSettings();
  const own = label !== undefined && label !== 'home' && label !== 'work';
  // "Other" stays open while its box is empty, until another choice is picked.
  const [other, setOther] = useState(own);
  const chosen = own || other ? 'other' : label;
  const options: { id: string; text: string }[] = [
    { id: 'home', text: t('labelHome') },
    { id: 'work', text: t('labelWork') },
    { id: 'other', text: t('labelOther') },
  ];

  function choose(id: string) {
    if (id === chosen) {
      setOther(false);
      onChange(undefined);
    } else if (id === 'other') {
      setOther(true);
      onChange(undefined);
    } else {
      setOther(false);
      onChange(id);
    }
  }

  return (
    <View style={styles.form}>
      <Text style={[styles.label, { color: colors.text, textAlign: 'left' }]}>{t('addressNameTitle')}</Text>
      <View style={styles.labelRow}>
        {options.map((option) => {
          const selected = chosen === option.id;
          return (
            <Pressable
              key={option.id}
              onPress={() => choose(option.id)}
              accessibilityState={{ selected }}
              style={[
                styles.labelChip,
                { borderColor: selected ? colors.tint : colors.border, backgroundColor: selected ? colors.tint : 'transparent' },
              ]}>
              <Ionicons
                name={option.id === 'other' ? 'bookmark-outline' : labelIcon(option.id)}
                size={16}
                color={selected ? '#FFFFFF' : colors.text}
              />
              <Text style={[styles.labelChipText, { color: selected ? '#FFFFFF' : colors.text }]}>{option.text}</Text>
            </Pressable>
          );
        })}
      </View>
      {chosen === 'other' && (
        <TextInput
          value={own ? label : ''}
          onChangeText={(text) => onChange(text === '' ? undefined : text)}
          placeholder={t('addressNameHint')}
          placeholderTextColor={colors.muted}
          maxLength={LABEL_MAX}
          autoFocus={!own}
          style={[styles.input, { color: colors.text, backgroundColor: colors.surface, textAlign: 'left' }]}
        />
      )}
    </View>
  );
}

// The address's first line: "Baghdad, Karrada" for a typed address, the area's name for a pinned one.
export function addressTitle(
  address: NewAddress,
  governorates: Governorate[],
  language: Language,
  pinnedFallback: string,
): string {
  if (address.governorateId && address.regionId) {
    return placeNames(governorates, address.governorateId, address.regionId, language);
  }
  return address.placeName ?? pinnedFallback;
}

// The address as the store reads it on the seller site: the place, then the street and
// landmark, and for a pin on the map a Google Maps link to it.
export function addressText(
  address: NewAddress,
  governorates: Governorate[],
  language: Language,
  pinnedFallback: string,
): string {
  const parts = [addressTitle(address, governorates, language, pinnedFallback), address.street, address.landmark]
    .map((part) => part.trim())
    .filter(Boolean);
  const link = address.location
    ? ` https://maps.google.com/?q=${address.location.latitude.toFixed(6)},${address.location.longitude.toFixed(6)}`
    : '';
  // The API takes up to 250 letters; the link always fits.
  return parts.join(' — ').slice(0, 250 - link.length) + link;
}

// The saved addresses to pick from, plus "New address".
export function AddressChoices({
  addresses,
  governorates,
  choice,
  onChoose,
}: {
  addresses: Address[];
  governorates: Governorate[];
  choice: string;
  onChoose: (choice: string) => void;
}) {
  const { colors, language, t } = useSettings();

  if (addresses.length === 0) {
    return null;
  }

  const options = [...addresses.map((a) => ({ id: a.id, address: a as Address | null })), { id: NEW_ADDRESS, address: null }];

  return (
    <View style={styles.choices}>
      {options.map(({ id, address }) => {
        const selected = choice === id;
        return (
          <Pressable
            key={id}
            onPress={() => onChoose(id)}
            accessibilityState={{ selected }}
            style={[styles.choice, { borderColor: selected ? colors.tint : colors.border }]}>
            <Ionicons
              name={selected ? 'radio-button-on' : 'radio-button-off'}
              size={22}
              color={selected ? colors.tint : colors.muted}
            />
            <View style={styles.choiceText}>
              <View style={styles.choiceTitleRow}>
                {address?.label ? (
                  <Ionicons name={labelIcon(address.label)} size={15} color={colors.tint} />
                ) : (
                  address?.location && <Ionicons name="location" size={15} color={colors.tint} />
                )}
                <Text style={[styles.choiceTitle, { color: colors.text, textAlign: 'left' }]}>
                  {address
                    ? (labelText(address.label, t) ?? addressTitle(address, governorates, language, t('pinnedLocation')))
                    : t('newAddress')}
                </Text>
              </View>
              {address?.label && (
                <Text style={[styles.choiceDetail, { color: colors.muted, textAlign: 'left' }]}>
                  {addressTitle(address, governorates, language, t('pinnedLocation'))}
                </Text>
              )}
              {address && address.street !== '' && (
                <Text style={[styles.choiceDetail, { color: colors.muted, textAlign: 'left' }]}>{address.street}</Text>
              )}
              {address && address.landmark !== '' && (
                <Text style={[styles.choiceDetail, { color: colors.muted, textAlign: 'left' }]}>{address.landmark}</Text>
              )}
            </View>
          </Pressable>
        );
      })}
    </View>
  );
}

// "Use my current location" (a pin on the map), or the typed address: governorate, region,
// street details and the nearest landmark.
export function AddressFields({
  governorates,
  draft,
  onChange,
}: {
  governorates: Governorate[];
  draft: AddressDraft;
  onChange: (draft: AddressDraft) => void;
}) {
  const { colors, language, t } = useSettings();
  const [picker, setPicker] = useState<'governorate' | 'region' | 'map' | null>(null);
  const [asking, setAsking] = useState(false);
  const [naming, setNaming] = useState(false);
  const governorate = governorates.find((g) => g.id === draft.governorateId) ?? null;
  const region = governorate?.regions.find((r) => r.id === draft.regionId) ?? null;

  // The map opens only when location is allowed; otherwise the customer stays on this page.
  async function openMap() {
    setAsking(true);
    const allowed = await askForLocation(t);
    setAsking(false);
    if (allowed) setPicker('map');
  }

  async function usePin(location: Coords) {
    setPicker(null);
    onChange({ ...draft, location, placeName: undefined });
    setNaming(true);
    const placeName = await placeNameAt(location);
    setNaming(false);
    onChange({ ...draft, location, placeName });
  }

  const mapPicker = picker === 'map' && (
    <LocationPicker initial={draft.location} onConfirm={usePin} onClose={() => setPicker(null)} />
  );

  if (draft.location) {
    return (
      <View style={styles.form}>
        <View style={[styles.pinned, { backgroundColor: colors.surface }]}>
          <PinPreview location={draft.location} />
          <View style={styles.pinnedRow}>
            <Ionicons name="location" size={20} color={colors.tint} />
            {naming ? (
              <ActivityIndicator style={styles.pinnedName} color={colors.muted} />
            ) : (
              <Text style={[styles.pinnedName, { color: colors.text, textAlign: 'left' }]}>
                {draft.placeName ?? t('pinnedLocation')}
              </Text>
            )}
            <Pressable onPress={openMap} disabled={asking} hitSlop={8}>
              <Text style={[styles.pinnedAction, { color: colors.tint }]}>{t('changeLocation')}</Text>
            </Pressable>
            <Pressable
              onPress={() => onChange({ ...draft, location: undefined, placeName: undefined })}
              hitSlop={8}
              accessibilityLabel={t('removeLocation')}>
              <Ionicons name="close-circle" size={22} color={colors.muted} />
            </Pressable>
          </View>
        </View>

        <Text style={[styles.label, { color: colors.text, textAlign: 'left' }]}>{t('extraDetails')}</Text>
        <TextInput
          value={draft.street}
          onChangeText={(street) => onChange({ ...draft, street })}
          placeholder={t('extraDetailsHint')}
          placeholderTextColor={colors.muted}
          style={[styles.input, { color: colors.text, backgroundColor: colors.surface, textAlign: 'left' }]}
        />
        {mapPicker}
      </View>
    );
  }

  return (
    <View style={styles.form}>
      <Pressable onPress={openMap} disabled={asking} style={[styles.locationButton, { borderColor: colors.tint }]}>
        {asking ? <ActivityIndicator color={colors.tint} /> : <Ionicons name="navigate" size={22} color={colors.tint} />}
        <View style={styles.locationButtonText}>
          <Text style={[styles.locationButtonTitle, { color: colors.tint, textAlign: 'left' }]}>{t('useMyLocation')}</Text>
          <Text style={[styles.locationButtonHint, { color: colors.muted, textAlign: 'left' }]}>{t('useMyLocationHint')}</Text>
        </View>
      </Pressable>

      <Text style={[styles.or, { color: colors.muted }]}>{t('orEnterAddress')}</Text>

      <Text style={[styles.label, { color: colors.text, textAlign: 'left' }]}>{t('governorate')}</Text>
      <Pressable onPress={() => setPicker('governorate')} style={[styles.select, { backgroundColor: colors.surface }]}>
        <Text style={[styles.selectText, { color: governorate ? colors.text : colors.muted, textAlign: 'left' }]}>
          {governorate ? governorate.name[language] : t('chooseGovernorate')}
        </Text>
        <Ionicons name="chevron-down" size={18} color={colors.muted} />
      </Pressable>

      <Text style={[styles.label, { color: colors.text, textAlign: 'left' }]}>{t('region')}</Text>
      <Pressable
        onPress={() => setPicker('region')}
        disabled={!governorate}
        style={[styles.select, { backgroundColor: colors.surface }, !governorate && styles.disabled]}>
        <Text style={[styles.selectText, { color: region ? colors.text : colors.muted, textAlign: 'left' }]}>
          {region ? region.name[language] : t('chooseRegion')}
        </Text>
        <Ionicons name="chevron-down" size={18} color={colors.muted} />
      </Pressable>

      <Text style={[styles.label, { color: colors.text, textAlign: 'left' }]}>{t('street')}</Text>
      <TextInput
        value={draft.street}
        onChangeText={(street) => onChange({ ...draft, street })}
        placeholder={t('streetHint')}
        placeholderTextColor={colors.muted}
        style={[styles.input, { color: colors.text, backgroundColor: colors.surface, textAlign: 'left' }]}
      />

      <Text style={[styles.label, { color: colors.text, textAlign: 'left' }]}>{t('landmark')}</Text>
      <TextInput
        value={draft.landmark}
        onChangeText={(landmark) => onChange({ ...draft, landmark })}
        placeholder={t('landmarkHint')}
        placeholderTextColor={colors.muted}
        style={[styles.input, { color: colors.text, backgroundColor: colors.surface, textAlign: 'left' }]}
      />

      {mapPicker}
      {picker === 'governorate' && (
        <OptionPicker
          title={t('chooseGovernorate')}
          options={governorates.map((g) => ({ id: g.id, label: g.name[language] }))}
          selectedId={draft.governorateId}
          onSelect={(id) => {
            // A new governorate clears the region, which belonged to the old one.
            onChange({ ...draft, governorateId: id, regionId: id === draft.governorateId ? draft.regionId : null });
            setPicker(null);
          }}
          onClose={() => setPicker(null)}
        />
      )}
      {picker === 'region' && governorate && (
        <OptionPicker
          title={t('chooseRegion')}
          options={governorate.regions.map((r) => ({ id: r.id, label: r.name[language] }))}
          selectedId={draft.regionId}
          onSelect={(id) => {
            onChange({ ...draft, regionId: id });
            setPicker(null);
          }}
          onClose={() => setPicker(null)}
        />
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  missing: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 6,
    marginBottom: 10,
  },
  missingText: {
    flexShrink: 1,
    fontSize: 14,
    textAlign: 'center',
  },
  choices: {
    gap: 10,
  },
  choice: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    borderWidth: 1.5,
    borderRadius: 16,
    padding: 14,
  },
  choiceText: {
    flex: 1,
    gap: 2,
  },
  choiceTitleRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 4,
  },
  choiceTitle: {
    flexShrink: 1,
    fontSize: 15,
    fontWeight: '600',
  },
  choiceDetail: {
    fontSize: 13,
  },
  form: {
    gap: 8,
  },
  locationButton: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    borderWidth: 1.5,
    borderStyle: 'dashed',
    borderRadius: 14,
    padding: 14,
  },
  locationButtonText: {
    flex: 1,
    gap: 2,
  },
  locationButtonTitle: {
    fontSize: 15,
    fontWeight: '700',
  },
  locationButtonHint: {
    fontSize: 13,
  },
  or: {
    fontSize: 13,
    textAlign: 'center',
    marginTop: 6,
  },
  pinned: {
    gap: 12,
    borderRadius: 16,
    padding: 10,
  },
  pinnedRow: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 10,
    paddingHorizontal: 4,
    paddingBottom: 2,
  },
  pinnedName: {
    flex: 1,
    fontSize: 15,
    fontWeight: '600',
  },
  pinnedAction: {
    fontSize: 15,
    fontWeight: '700',
  },
  label: {
    fontSize: 14,
    fontWeight: '600',
    marginTop: 6,
  },
  select: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 8,
    borderRadius: 12,
    paddingHorizontal: 14,
    paddingVertical: 13,
  },
  selectText: {
    flex: 1,
    fontSize: 16,
  },
  disabled: {
    opacity: 0.5,
  },
  labelRow: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: 8,
  },
  labelChip: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 6,
    borderWidth: 1,
    borderRadius: 18,
    paddingHorizontal: 14,
    paddingVertical: 8,
  },
  labelChipText: {
    fontSize: 15,
    fontWeight: '600',
  },
  input: {
    borderRadius: 12,
    paddingHorizontal: 14,
    paddingVertical: 13,
    fontSize: 16,
  },
});