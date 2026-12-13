import Ionicons from '@expo/vector-icons/Ionicons';
import { useEffect, useRef, useState } from 'react';
import { FlatList, Pressable, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useAddresses, type Address } from '@/checkout/addresses-context';
import AddressEditSheet from '@/components/address-edit-sheet';
import { addressTitle, draftFrom, EMPTY_DRAFT, labelIcon, labelText } from '@/components/address-form';
import AddressMapSheet from '@/components/address-map-sheet';
import EmptyState from '@/components/empty-state';
import HoldToConfirm from '@/components/hold-to-confirm';
import UndoNotice from '@/components/undo-notice';
import { fetchCheckoutInfo, type Governorate } from '@/data/checkout-api';
import { useSettings } from '@/settings/settings-context';
import { useGlassTop } from '@/utils/glass-header';

// Profile → Saved addresses: see, add, edit and delete the addresses used at checkout.
export default function AddressesScreen() {
  const { colors, language, t } = useSettings();
  const { addresses, addAddress, updateAddress, removeAddress } = useAddresses();
  const insets = useSafeAreaInsets();
  const top = useGlassTop();
  const [governorates, setGovernorates] = useState<Governorate[]>([]);
  // The address being edited, 'new' while adding one, or null when the sheet is closed.
  const [editing, setEditing] = useState<Address | 'new' | null>(null);
  // The address shown on the map, or null.
  const [viewing, setViewing] = useState<Address | null>(null);
  // The address held to delete: it shows "Address deleted · Undo" for a few seconds and is
  // only removed when that runs out (or when the page is left).
  const [deleting, setDeleting] = useState<string | null>(null);
  const pending = useRef({ id: deleting, remove: removeAddress });
  useEffect(() => {
    pending.current = { id: deleting, remove: removeAddress };
  }, [deleting, removeAddress]);
  useEffect(
    () => () => {
      if (pending.current.id) pending.current.remove(pending.current.id);
    },
    [],
  );

  useEffect(() => {
    let current = true;
    // If this fails, the addresses just show without their governorate and region names.
    fetchCheckoutInfo()
      .then((info) => {
        if (current) setGovernorates(info.governorates);
      })
      .catch(() => {});
    return () => {
      current = false;
    };
  }, []);

  // Deleting another address while one is waiting removes the waiting one first.
  function startDelete(address: Address) {
    if (deleting) removeAddress(deleting);
    setDeleting(address.id);
  }

  return (
    <View style={[styles.screen, { backgroundColor: colors.background }]}>
      <FlatList
        data={addresses}
        keyExtractor={(address) => address.id}
        contentContainerStyle={[styles.list, { paddingTop: 16 + top }]}
        scrollIndicatorInsets={{ top }}
        renderItem={({ item }) =>
          deleting === item.id ? (
            <UndoNotice
              message={t('addressDeleted')}
              onUndo={() => setDeleting(null)}
              onExpire={() => {
                removeAddress(item.id);
                setDeleting(null);
              }}
            />
          ) : (
          <View style={[styles.card, { backgroundColor: colors.card, borderColor: colors.border }]}>
            <Pressable
              onPress={() => setViewing(item)}
              accessibilityRole="button"
              accessibilityHint={t('seeOnMap')}
              style={styles.cardTop}>
              <Ionicons name={labelIcon(item.label)} size={22} color={colors.tint} />
              <View style={styles.cardText}>
                <Text style={[styles.place, { color: colors.text, textAlign: 'left' }]}>
                  {labelText(item.label, t) ?? addressTitle(item, governorates, language, t('pinnedLocation'))}
                </Text>
                {item.label && (
                  <Text style={[styles.detail, { color: colors.text, textAlign: 'left' }]}>
                    {addressTitle(item, governorates, language, t('pinnedLocation'))}
                  </Text>
                )}
                {item.street !== '' && (
                  <Text style={[styles.detail, { color: colors.muted, textAlign: 'left' }]}>{item.street}</Text>
                )}
                {item.landmark !== '' && (
                  <Text style={[styles.detail, { color: colors.muted, textAlign: 'left' }]}>{item.landmark}</Text>
                )}
              </View>
              <Ionicons name="map-outline" size={20} color={colors.muted} />
            </Pressable>
            <View style={styles.actions}>
              <Pressable
                onPress={() => setEditing(item)}
                disabled={governorates.length === 0}
                style={[styles.action, { borderColor: colors.border }]}>
                <Ionicons name="create-outline" size={18} color={colors.text} />
                <Text style={[styles.actionText, { color: colors.text }]}>{t('edit')}</Text>
              </Pressable>
              <HoldToConfirm
                label={t('holdToDelete')}
                onConfirm={() => startDelete(item)}
                style={styles.holdAction}
              />
            </View>
          </View>
          )
        }
        ListEmptyComponent={<EmptyState icon="location-outline" title={t('noAddresses')} hint={t('noAddressesHint')} />}
      />

      <View style={[styles.footer, { borderColor: colors.border, paddingBottom: insets.bottom + 12 }]}>
        <Pressable
          onPress={() => setEditing('new')}
          disabled={governorates.length === 0}
          style={[styles.button, { backgroundColor: colors.tint }]}>
          <Ionicons name="add" size={22} color="#FFFFFF" />
          <Text style={styles.buttonText}>{t('addAddress')}</Text>
        </Pressable>
      </View>

      {viewing && (
        <AddressMapSheet
          address={viewing}
          governorates={governorates}
          onEdit={() => {
            setViewing(null);
            setEditing(viewing);
          }}
          onClose={() => setViewing(null)}
        />
      )}

      {editing && (
        <AddressEditSheet
          title={editing === 'new' ? t('addAddress') : t('editAddress')}
          governorates={governorates}
          initial={editing === 'new' ? EMPTY_DRAFT : draftFrom(editing)}
          onSave={(address) => {
            if (editing === 'new') {
              addAddress(address);
            } else {
              updateAddress(editing.id, address);
            }
            setEditing(null);
          }}
          onClose={() => setEditing(null)}
        />
      )}
    </View>
  );
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
  },
  list: {
    gap: 12,
    padding: 16,
  },
  card: {
    gap: 14,
    borderRadius: 22,
    borderWidth: StyleSheet.hairlineWidth,
    padding: 16,
  },
  cardTop: {
    flexDirection: 'row',
    alignItems: 'flex-start',
    gap: 12,
  },
  cardText: {
    flex: 1,
    gap: 2,
  },
  place: {
    fontSize: 16,
    fontWeight: '700',
  },
  detail: {
    fontSize: 14,
  },
  actions: {
    flexDirection: 'row',
    gap: 10,
  },
  action: {
    flex: 1,
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 6,
    height: 42,
    borderWidth: 1,
    borderRadius: 21,
  },
  actionText: {
    fontSize: 15,
    fontWeight: '600',
  },
  holdAction: {
    flex: 1,
    borderRadius: 21,
  },
  footer: {
    borderTopWidth: StyleSheet.hairlineWidth,
    paddingHorizontal: 16,
    paddingTop: 12,
  },
  button: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'center',
    gap: 8,
    height: 54,
    borderRadius: 27,
  },
  buttonText: {
    color: '#FFFFFF',
    fontSize: 17,
    fontWeight: '700',
  },
});