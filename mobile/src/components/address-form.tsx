import Ionicons from '@expo/vector-icons/Ionicons';
import { useState } from 'react';
import { Pressable, StyleSheet, Text, TextInput, View } from 'react-native';

import type { Address, NewAddress } from '@/checkout/addresses-context';
import OptionPicker from '@/components/option-picker';
import { placeNames, type Governorate } from '@/data/checkout-api';
import { useSettings } from '@/settings/settings-context';

// The address parts used by Checkout and by "Change address" on an order.

// What `AddressChoices` returns when the customer picks "New address" instead of a saved one.
export const NEW_ADDRESS = 'new';

export type AddressDraft = {
  governorateId: string | null;
  regionId: string | null;
  street: string;
  landmark: string;
};

export const EMPTY_DRAFT: AddressDraft = { governorateId: null, regionId: null, street: '', landmark: '' };

// The finished address, or null while something is still missing.
export function completeAddress(draft: AddressDraft): NewAddress | null {
  const street = draft.street.trim();
  const landmark = draft.landmark.trim();
  if (!draft.governorateId || !draft.regionId || street.length < 3 || landmark.length < 2) return null;
  return { governorateId: draft.governorateId, regionId: draft.regionId, street, landmark };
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
              <Text style={[styles.choiceTitle, { color: colors.text, textAlign: 'left' }]}>
                {address
                  ? placeNames(governorates, address.governorateId, address.regionId, language)
                  : t('newAddress')}
              </Text>
              {address && (
                <>
                  <Text style={[styles.choiceDetail, { color: colors.muted, textAlign: 'left' }]}>{address.street}</Text>
                  <Text style={[styles.choiceDetail, { color: colors.muted, textAlign: 'left' }]}>
                    {address.landmark}
                  </Text>
                </>
              )}
            </View>
          </Pressable>
        );
      })}
    </View>
  );
}

// Governorate, then a region in it, street details and the nearest landmark.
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
  const [picker, setPicker] = useState<'governorate' | 'region' | null>(null);
  const governorate = governorates.find((g) => g.id === draft.governorateId) ?? null;
  const region = governorate?.regions.find((r) => r.id === draft.regionId) ?? null;

  return (
    <View style={styles.form}>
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
  choiceTitle: {
    fontSize: 15,
    fontWeight: '600',
  },
  choiceDetail: {
    fontSize: 13,
  },
  form: {
    gap: 8,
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
  input: {
    borderRadius: 12,
    paddingHorizontal: 14,
    paddingVertical: 13,
    fontSize: 16,
  },
});