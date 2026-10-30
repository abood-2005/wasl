import Ionicons from '@expo/vector-icons/Ionicons';
import { FlatList, Modal, Platform, Pressable, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';

import { useSettings } from '@/settings/settings-context';

export type Option = {
  id: string;
  label: string;
};

type Props = {
  title: string;
  options: Option[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  onClose: () => void;
};

// A list that slides up to choose one thing, such as a governorate. Shown only while open.
export default function OptionPicker({ title, options, selectedId, onSelect, onClose }: Props) {
  const { colors, isRTL, t } = useSettings();
  const insets = useSafeAreaInsets();
  const textAlign = isRTL ? 'right' : 'left';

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
          },
        ]}>
        <View style={[styles.header, { borderColor: colors.border }]}>
          <Text style={[styles.title, { color: colors.text }]}>{title}</Text>
          <Pressable onPress={onClose} hitSlop={12} accessibilityLabel={t('close')}>
            <Ionicons name="close" size={26} color={colors.text} />
          </Pressable>
        </View>

        <FlatList
          data={options}
          keyExtractor={(option) => option.id}
          contentContainerStyle={{ paddingBottom: insets.bottom + 16 }}
          renderItem={({ item }) => {
            const selected = item.id === selectedId;
            return (
              <Pressable
                onPress={() => onSelect(item.id)}
                accessibilityState={{ selected }}
                style={[styles.row, { borderColor: colors.border }]}>
                <Text style={[styles.label, { color: colors.text, textAlign }, selected && styles.selected]}>
                  {item.label}
                </Text>
                {selected && <Ionicons name="checkmark" size={22} color={colors.tint} />}
              </Pressable>
            );
          }}
        />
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
  row: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: 12,
    paddingHorizontal: 20,
    paddingVertical: 16,
    borderBottomWidth: StyleSheet.hairlineWidth,
  },
  label: {
    flex: 1,
    fontSize: 16,
  },
  selected: {
    fontWeight: '700',
  },
});