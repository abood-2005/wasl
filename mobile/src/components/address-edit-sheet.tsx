import Ionicons from '@expo/vector-icons/Ionicons';
import { useState } from 'react';
import { Modal, Platform, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import type { NewAddress } from '@/checkout/addresses-context';
import {
  AddressFields,
  AddressMissing,
  completeAddress,
  LabelPicker,
  type AddressDraft,
} from '@/components/address-form';
import type { Governorate } from '@/data/checkout-api';
import { useSettings } from '@/settings/settings-context';

type Props = {
  title: string;
  governorates: Governorate[];
  // The address being edited, or EMPTY_DRAFT for a new one.
  initial: AddressDraft;
  onSave: (address: NewAddress) => void;
  onClose: () => void;
};

// Slides up from Saved addresses to add or edit one address. Shown only while open.
export default function AddressEditSheet({ title, governorates, initial, onSave, onClose }: Props) {
  const { colors, isRTL, t } = useSettings();
  const insets = useSafeAreaInsets();
  const [draft, setDraft] = useState<AddressDraft>(initial);
  const address = completeAddress(draft);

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
          <Text style={[styles.title, { color: colors.text }]}>{title}</Text>
          <Pressable onPress={onClose} hitSlop={12} accessibilityLabel={t('close')}>
            <Ionicons name="close" size={26} color={colors.text} />
          </Pressable>
        </View>

        <ScrollView contentContainerStyle={styles.body} keyboardShouldPersistTaps="handled">
          <LabelPicker label={draft.label} onChange={(label) => setDraft({ ...draft, label })} />
          <AddressFields governorates={governorates} draft={draft} onChange={setDraft} />
        </ScrollView>

        <View style={styles.footer}>
          <AddressMissing draft={draft} />
          <Pressable
            onPress={() => address && onSave(address)}
            disabled={!address}
            style={[styles.button, { backgroundColor: address ? colors.tint : colors.surface }]}>
            <Text style={[styles.buttonText, !address && { color: colors.muted }]}>{t('saveAddressButton')}</Text>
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