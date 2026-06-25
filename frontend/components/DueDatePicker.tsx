import React, { useState } from 'react';
import { View, Text, TouchableOpacity, StyleSheet, ScrollView, Modal, Platform } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import DateTimePicker from '@react-native-community/datetimepicker';

const C = { primary: '#BDB2FF', text: '#0A0A0A', muted: '#8A8A8A', surface: '#FFF', border: '#E0E0E0', accent: '#81F499' };
const MO = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
const DOW = ['Sun','Mon','Tue','Wed','Thu','Fri','Sat'];

const toISO = (d: Date): string => `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;

const fmtChip = (d: Date) => `${String(d.getDate()).padStart(2,'0')}-${MO[d.getMonth()]}`;

const isSameDate = (a: Date, b: Date) => a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();

export interface Option { id: string; label: string; iso: string | null; }

/**
 * Build the chip list:
 *  - Today
 *  - Tomorrow
 *  - Next 6 weekdays after tomorrow (skip Sat/Sun)
 *  - Later (calendar)
 */
export function buildOptions(): Option[] {
  const today = new Date(); today.setHours(0,0,0,0);
  const tomorrow = new Date(today); tomorrow.setDate(today.getDate() + 1);
  const opts: Option[] = [
    { id: 'today', label: 'Today', iso: toISO(today) },
    { id: 'tomorrow', label: 'Tomorrow', iso: toISO(tomorrow) },
  ];
  let added = 0;
  const cursor = new Date(tomorrow);
  while (added < 6) {
    cursor.setDate(cursor.getDate() + 1);
    const day = cursor.getDay();
    if (day === 0 || day === 6) continue; // skip Sun/Sat
    opts.push({ id: toISO(cursor), label: `${DOW[day]} (${fmtChip(cursor)})`, iso: toISO(cursor) });
    added += 1;
  }
  opts.push({ id: 'later', label: 'Later…', iso: null });
  return opts;
}

interface Props {
  value: string | null;            // ISO 'YYYY-MM-DD' or null
  onChange: (iso: string | null) => void;
}

export default function DueDatePicker({ value, onChange }: Props) {
  const [showCal, setShowCal] = useState(false);
  const opts = buildOptions();

  const selectedOpt = opts.find(o => o.iso === value);
  const isCustom = value && !selectedOpt;

  const handlePress = (opt: Option) => {
    if (opt.id === 'later') { setShowCal(true); return; }
    onChange(opt.iso);
  };

  const onDate = (_event: any, date?: Date) => {
    setShowCal(false);
    if (date) onChange(toISO(date));
  };

  // Always render the chip strip; insert a "custom" chip if value is not in the list
  return (
    <View>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={st.row}>
        {opts.map(o => {
          const on = (value === o.iso) || (o.id === 'later' && isCustom);
          const label = (o.id === 'later' && isCustom && value) ? `📅 ${fmtChip(new Date(value))}` : o.label;
          return (
            <TouchableOpacity
              key={o.id}
              testID={`due-${o.id}`}
              style={[st.chip, on && st.chipOn]}
              onPress={() => handlePress(o)}
              activeOpacity={0.7}
            >
              <Text style={[st.chipText, on && st.chipTextOn]} numberOfLines={1}>{label}</Text>
            </TouchableOpacity>
          );
        })}
        {value ? (
          <TouchableOpacity testID="due-clear" style={st.clearBtn} onPress={() => onChange(null)} activeOpacity={0.7}>
            <Ionicons name="close" size={14} color={C.muted} />
          </TouchableOpacity>
        ) : null}
      </ScrollView>

      {showCal && Platform.OS !== 'web' && (
        <DateTimePicker
          testID="cal-picker"
          value={value ? new Date(value) : new Date()}
          mode="date"
          display={Platform.OS === 'ios' ? 'inline' : 'default'}
          minimumDate={new Date()}
          onChange={onDate}
        />
      )}
      {showCal && Platform.OS === 'web' && (
        <Modal visible transparent animationType="fade" onRequestClose={() => setShowCal(false)}>
          <View style={st.modal}>
            <View style={st.modalSheet}>
              <Text style={st.modalTitle}>Pick a date</Text>
              {/* @ts-ignore - native input on web */}
              <input
                type="date"
                min={toISO(new Date())}
                value={value || ''}
                onChange={(e: any) => { if (e.target.value) onChange(e.target.value); }}
                style={{ fontSize: 16, padding: 10, border: '1px solid #DDD', borderRadius: 8, width: '100%' }}
              />
              <TouchableOpacity onPress={() => setShowCal(false)} style={st.closeBtn}>
                <Text style={st.closeBtnText}>Done</Text>
              </TouchableOpacity>
            </View>
          </View>
        </Modal>
      )}
    </View>
  );
}

export function dueDateLabel(iso?: string | null): string {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  const today = new Date(); today.setHours(0,0,0,0);
  const day0 = new Date(d); day0.setHours(0,0,0,0);
  const tomorrow = new Date(today); tomorrow.setDate(today.getDate() + 1);
  if (isSameDate(day0, today)) return 'Today';
  if (isSameDate(day0, tomorrow)) return 'Tomorrow';
  return fmtChip(d);
}

const st = StyleSheet.create({
  row: { flexDirection: 'row', gap: 6, paddingHorizontal: 12, paddingVertical: 8, alignItems: 'center' },
  chip: { paddingHorizontal: 12, paddingVertical: 7, borderRadius: 16, backgroundColor: '#F0F0F0' },
  chipOn: { backgroundColor: C.primary },
  chipText: { fontSize: 11, fontWeight: '700', color: C.muted },
  chipTextOn: { color: C.text },
  clearBtn: { width: 26, height: 26, borderRadius: 13, backgroundColor: '#FFE0E0', alignItems: 'center', justifyContent: 'center' },
  modal: { flex: 1, backgroundColor: 'rgba(0,0,0,0.4)', alignItems: 'center', justifyContent: 'center', padding: 24 },
  modalSheet: { width: '100%', maxWidth: 360, backgroundColor: C.surface, borderRadius: 14, padding: 20 },
  modalTitle: { fontSize: 16, fontWeight: '800', color: C.text, marginBottom: 12 },
  closeBtn: { backgroundColor: C.text, borderRadius: 8, paddingVertical: 10, alignItems: 'center', marginTop: 12 },
  closeBtnText: { color: '#FFF', fontWeight: '700', fontSize: 14 },
});
