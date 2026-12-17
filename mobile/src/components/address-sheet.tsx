import Ionicons from '@expo/vector-icons/Ionicons';
import { useState } from 'react';
import { Modal, Platform, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useAddresses, type NewAddress } from '@/checkout/addresses-context';
import {
  AddressChoices,
  AddressFields,
  AddressMissing,
  completeAddress,
  EMPTY_DRAFT,
  NEW_ADDRESS,
  type AddressDraft,
} from '@/components/address-form';
import type { Governorate } from '@/data/checkout-api';
import { useSettings } from '@/settings/settings-context';

type Props = {
  governorates: Governorate[];
  onSave: (address: NewAddress) => void;
  onClose: () => void;
};

// Slides up from an order to pick a different delivery address. Shown only while open.
export default function AddressSheet({ governorates, onSave, onClose }: Props) {
  const { colors, isRTL, t } = useSettings();
  const { addresses, addAddress } = useAddresses();
  const insets = useSafeAreaInsets();
  const [choice, setChoice] = useState(addresses[0]?.id ?? NEW_ADDRESS);
  const [draft, setDraft] = useState<AddressDraft>(EMPTY_DRAFT);

  const saved = addresses.find((a) => a.id === choice);
  const address = choice === NEW_ADDRESS ? completeAddress(draft) : (saved ?? null);

  function save() {
    if (!address) return;
    // A new address is also saved for next time.
    onSave(choice === NEW_ADDRESS ? addAddress(address) : address);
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
          <Text style={[styles.title, { color: colors.text }]}>{t('newDeliveryAddress')}</Text>
          <Pressable onPress={onClose} hitSlop={12} accessibilityLabel={t('close')}>
            <Ionicons name="close" size={26} color={colors.text} />
          </Pressable>
        </View>

        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          <AddressChoices addresses={addresses} governorates={governorates} choice={choice} onChoose={setChoice} />
          {choice === NEW_ADDRESS && <AddressFields governorates={governorates} draft={draft} onChange={setDraft} />}
        </ScrollView>

        <View style={styles.footer}>
          {choice === NEW_ADDRESS && <AddressMissing draft={draft} />}
          <Pressable
            onPress={save}
            disabled={!address}
            style={[styles.button, { backgroundColor: address ? colors.tint : colors.surface }]}>
            <Text style={[styles.buttonText, !address && { color: colors.muted }]}>{t('saveNewAddress')}</Text>
          </Pressable>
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
    padding: 16,
    borderBottomWidth: 1,
  },
  title: {
    fontSize: 18,
    fontWeight: '600',
  },
  body: {
    gap: 14,
    padding: 16,
  },
  footer: {
    paddingHorizontal: 16,
    paddingTop: 12,
  },
  button: {
    alignItems: 'center',
    justifyContent: 'center',
    height: 54,
    borderRadius: 27,
  },
  buttonText: {
    color: '#FFFFFF',
    fontSize: 17,
    fontWeight: '700',
  },
});