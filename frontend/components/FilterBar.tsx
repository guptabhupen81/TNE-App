import React, { useEffect, useState, useCallback } from 'react';
import { View, Text, TouchableOpacity, StyleSheet, Modal, ScrollView } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import AsyncStorage from '@react-native-async-storage/async-storage';

const C = { primary: '#BDB2FF', text: '#0A0A0A', muted: '#8A8A8A', surface: '#FFF', border: '#E0E0E0', error: '#FF6B6B' };

export interface FilterItem {
  id: string;
  label: string;
  c: string; // color dot
}

interface Props {
  storageKey: string;          // e.g. 'task_filter_mru'
  items: FilterItem[];          // full list (excluding 'all')
  value: string;                // current filter id ('all' = none)
  onChange: (id: string) => void;
  maxVisible?: number;          // chips shown inline (fits ~2 lines on mobile)
}

const MAX_DEFAULT = 6;

export default function FilterBar({ storageKey, items, value, onChange, maxVisible = MAX_DEFAULT }: Props) {
  const [mru, setMru] = useState<string[]>([]);
  const [picker, setPicker] = useState(false);

  // Load MRU on mount
  useEffect(() => {
    (async () => {
      try {
        const raw = await AsyncStorage.getItem(storageKey);
        if (raw) setMru(JSON.parse(raw));
      } catch { /* ignore */ }
    })();
  }, [storageKey]);

  const pushMru = useCallback(async (id: string) => {
    if (!id || id === 'all') return;
    const next = [id, ...mru.filter(x => x !== id)].slice(0, 30);
    setMru(next);
    try { await AsyncStorage.setItem(storageKey, JSON.stringify(next)); } catch { /* ignore */ }
  }, [mru, storageKey]);

  const handleSelect = (id: string) => {
    if (id === value) onChange('all');           // tap again to clear
    else { onChange(id); pushMru(id); }
    setPicker(false);
  };

  // Build visible chips: MRU-ordered, then leftovers, capped to maxVisible.
  // Always include current value (if set) at the front so user sees it selected.
  const idsInItems = new Set(items.map(i => i.id));
  const mruInItems = mru.filter(id => idsInItems.has(id));
  const ordered: string[] = [];
  if (value && value !== 'all' && idsInItems.has(value)) ordered.push(value);
  for (const id of mruInItems) if (!ordered.includes(id)) ordered.push(id);
  for (const it of items) if (!ordered.includes(it.id)) ordered.push(it.id);
  const visibleIds = ordered.slice(0, maxVisible);
  const visibleItems = visibleIds.map(id => items.find(i => i.id === id)!).filter(Boolean);

  // Alphabetical for popup
  const allSorted = [...items].sort((a, b) => a.label.localeCompare(b.label));

  const hasFilter = value && value !== 'all';

  return (
    <View style={st.wrap}>
      <View style={st.chipsWrap}>
        {visibleItems.map(it => {
          const active = value === it.id;
          return (
            <TouchableOpacity
              key={it.id}
              testID={`filter-chip-${it.id}`}
              style={[st.chip, active && st.chipOn]}
              onPress={() => handleSelect(it.id)}
              activeOpacity={0.7}
            >
              <View style={[st.dot, { backgroundColor: it.c }]} />
              <Text style={[st.chipText, active && st.chipTextOn]} numberOfLines={1}>{it.label}</Text>
            </TouchableOpacity>
          );
        })}
      </View>
      <View style={st.iconCol}>
        <TouchableOpacity testID="filter-funnel" style={st.iconBtn} onPress={() => setPicker(true)} activeOpacity={0.7}>
          <Ionicons name="funnel-outline" size={18} color={C.text} />
        </TouchableOpacity>
        {hasFilter ? (
          <TouchableOpacity testID="filter-clear" style={st.iconBtn} onPress={() => onChange('all')} activeOpacity={0.7}>
            <View>
              <Ionicons name="funnel-outline" size={18} color={C.muted} />
              <Ionicons name="close" size={12} color={C.error} style={st.crossIcon} />
            </View>
          </TouchableOpacity>
        ) : null}
      </View>

      <Modal visible={picker} transparent animationType="slide" onRequestClose={() => setPicker(false)}>
        <TouchableOpacity activeOpacity={1} style={st.overlay} onPress={() => setPicker(false)}>
          <TouchableOpacity activeOpacity={1} style={st.sheet} onPress={() => {}}>
            <View style={st.handle} />
            <View style={st.sheetHead}>
              <Text style={st.sheetTitle}>Filter</Text>
              <TouchableOpacity testID="filter-popup-close" onPress={() => setPicker(false)} style={st.sheetClose}>
                <Ionicons name="close" size={20} color={C.text} />
              </TouchableOpacity>
            </View>
            <ScrollView style={st.scroll} keyboardShouldPersistTaps="handled">
              <TouchableOpacity
                testID="filter-popup-all"
                style={[st.row, value === 'all' && st.rowOn]}
                onPress={() => { onChange('all'); setPicker(false); }}
              >
                <Ionicons name="apps-outline" size={16} color={C.text} />
                <Text style={st.rowText}>All</Text>
                {value === 'all' && <Ionicons name="checkmark" size={16} color={C.muted} />}
              </TouchableOpacity>
              {allSorted.map(it => {
                const active = value === it.id;
                return (
                  <TouchableOpacity
                    key={it.id}
                    testID={`filter-popup-${it.id}`}
                    style={[st.row, active && st.rowOn]}
                    onPress={() => handleSelect(it.id)}
                  >
                    <View style={[st.dot, { backgroundColor: it.c }]} />
                    <Text style={st.rowText} numberOfLines={1}>{it.label}</Text>
                    {active && <Ionicons name="checkmark" size={16} color={C.muted} />}
                  </TouchableOpacity>
                );
              })}
            </ScrollView>
          </TouchableOpacity>
        </TouchableOpacity>
      </Modal>
    </View>
  );
}

const st = StyleSheet.create({
  wrap: { flexDirection: 'row', alignItems: 'flex-start', paddingHorizontal: 16, paddingTop: 4, paddingBottom: 8, gap: 8 },
  chipsWrap: { flex: 1, flexDirection: 'row', flexWrap: 'wrap', gap: 6 },
  chip: { flexDirection: 'row', alignItems: 'center', gap: 5, paddingHorizontal: 10, paddingVertical: 5, borderRadius: 14, backgroundColor: '#F0F0F0', maxWidth: 130 },
  chipOn: { backgroundColor: C.primary },
  chipText: { fontSize: 11, fontWeight: '600', color: C.muted },
  chipTextOn: { color: C.text },
  dot: { width: 8, height: 8, borderRadius: 4 },
  iconCol: { flexDirection: 'row', gap: 2 },
  iconBtn: { padding: 6, borderRadius: 8 },
  crossIcon: { position: 'absolute', right: -4, top: -4, backgroundColor: C.surface, borderRadius: 8 },
  overlay: { flex: 1, justifyContent: 'flex-end', backgroundColor: 'rgba(0,0,0,0.4)' },
  sheet: { backgroundColor: C.surface, borderTopLeftRadius: 20, borderTopRightRadius: 20, padding: 20, paddingBottom: 28, maxHeight: '75%' },
  handle: { width: 36, height: 4, borderRadius: 2, backgroundColor: '#DDD', alignSelf: 'center', marginBottom: 8 },
  sheetHead: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 4 },
  sheetTitle: { fontSize: 17, fontWeight: '800', color: C.text },
  sheetClose: { padding: 4 },
  scroll: { maxHeight: 420 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 12, paddingVertical: 12, borderBottomWidth: 1, borderBottomColor: C.border },
  rowOn: { backgroundColor: '#F5F0FF', marginHorizontal: -8, paddingHorizontal: 8, borderRadius: 8 },
  rowText: { flex: 1, fontSize: 14, fontWeight: '600', color: C.text },
});
