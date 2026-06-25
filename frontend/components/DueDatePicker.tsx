import React, { useState } from 'react';
import { View, Text, TouchableOpacity, StyleSheet, Modal, Platform } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import DateTimePicker from '@react-native-community/datetimepicker';

const C = { primary: '#BDB2FF', text: '#0A0A0A', muted: '#8A8A8A', surface: '#FFF', border: '#E0E0E0', accent: '#81F499' };
const MO = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
const DOW_LETTER = ['S','M','T','W','T','F','S']; // Sun..Sat — first letter

const toISO = (d: Date): string => `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;

/**
 * Parse 'YYYY-MM-DD' as a LOCAL date at midnight (not UTC),
 * so device timezone doesn't shift the day.
 */
const parseLocal = (iso: string): Date => {
  const [y, m, d] = iso.split('-').map(Number);
  return new Date(y, (m || 1) - 1, d || 1, 0, 0, 0, 0);
};

const isSameDate = (a: Date, b: Date) => a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();

export interface Option { id: string; label: string; iso: string | null; kind: 'today' | 'tom' | 'date' | 'later'; }

/**
 * Build the chip list (Option C, 4 future weekdays):
 *  - Today
 *  - Tom
 *  - Next 4 weekdays after tomorrow (skip Sat/Sun), labelled "<day>S/M/T/W/T/F" e.g. "27S"
 *  - Calendar icon (Later)
 */
export function buildOptions(): Option[] {
  const today = new Date(); today.setHours(0,0,0,0);
  const tomorrow = new Date(today); tomorrow.setDate(today.getDate() + 1);
  const opts: Option[] = [
    { id: 'today', label: 'Today', iso: toISO(today), kind: 'today' },
    { id: 'tom', label: 'Tom', iso: toISO(tomorrow), kind: 'tom' },
  ];
  let added = 0;
  const cursor = new Date(tomorrow);
  while (added < 4) {
    cursor.setDate(cursor.getDate() + 1);
    const day = cursor.getDay();
    if (day === 0 || day === 6) continue; // skip Sun/Sat
    opts.push({
      id: toISO(cursor),
      label: `${cursor.getDate()}${DOW_LETTER[day]}`,
      iso: toISO(cursor),
      kind: 'date',
    });
    added += 1;
  }
  opts.push({ id: 'later', label: '', iso: null, kind: 'later' });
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
  const isCustom = !!value && !selectedOpt;

  const handlePress = (opt: Option) => {
    if (opt.kind === 'later') { setShowCal(true); return; }
    onChange(opt.iso);
  };

  const onDate = (_event: any, date?: Date) => {
    setShowCal(false);
    if (date) onChange(toISO(date));
  };

  const fmtChip = (iso: string) => {
    const d = parseLocal(iso);
    const day = d.getDay();
    return `${d.getDate()}${DOW_LETTER[day]}`;
  };

  return (
    <View style={st.wrap}>
      {opts.map(o => {
        const on = (o.iso !== null && value === o.iso) || (o.kind === 'later' && isCustom);
        let label: React.ReactNode;
        if (o.kind === 'later') {
          // Calendar icon, label shows the picked date if it's a custom one
          label = isCustom && value ? (
            <Text style={[st.chipText, on && st.chipTextOn]}>{fmtChip(value)}</Text>
          ) : (
            <Ionicons name="calendar-outline" size={14} color={on ? C.text : C.muted} />
          );
        } else {
          label = <Text style={[st.chipText, on && st.chipTextOn]} numberOfLines={1}>{o.label}</Text>;
        }
        return (
          <TouchableOpacity
            key={o.id}
            testID={`due-${o.id}`}
            style={[st.chip, on && st.chipOn]}
            onPress={() => handlePress(o)}
            activeOpacity={0.7}
          >
            {label}
          </TouchableOpacity>
        );
      })}
      {value ? (
        <TouchableOpacity testID="due-clear" style={st.clearBtn} onPress={() => onChange(null)} activeOpacity={0.7}>
          <Ionicons name="close" size={12} color="#FF6B6B" />
        </TouchableOpacity>
      ) : null}

      {showCal && Platform.OS !== 'web' && (
        <DateTimePicker
          testID="cal-picker"
          value={value ? parseLocal(value) : new Date()}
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

/**
 * Render label for a task row (timezone-safe):
 *  - past → 'Overdue'
 *  - today → 'Today'
 *  - tomorrow → 'Tomorrow'
 *  - other → 'DD-Mmm'
 */
export function dueDateLabel(iso?: string | null): string {
  if (!iso) return '';
  const d = parseLocal(iso);
  if (Number.isNaN(d.getTime())) return '';
  const today = new Date(); today.setHours(0,0,0,0);
  const tomorrow = new Date(today); tomorrow.setDate(today.getDate() + 1);
  if (isSameDate(d, today)) return 'Today';
  if (isSameDate(d, tomorrow)) return 'Tomorrow';
  if (d < today) return 'Overdue';
  return `${String(d.getDate()).padStart(2,'0')}-${MO[d.getMonth()]}`;
}

/** True if due_date is strictly before today (local). */
export function isOverdue(iso?: string | null): boolean {
  if (!iso) return false;
  const d = parseLocal(iso);
  if (Number.isNaN(d.getTime())) return false;
  const today = new Date(); today.setHours(0,0,0,0);
  return d < today;
}

const st = StyleSheet.create({
  wrap: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingHorizontal: 12,
    paddingVertical: 8,
    gap: 4,
  },
  chip: {
    paddingHorizontal: 8,
    paddingVertical: 6,
    borderRadius: 14,
    backgroundColor: '#F0F0F0',
    minWidth: 32,
    alignItems: 'center',
    justifyContent: 'center',
  },
  chipOn: { backgroundColor: C.primary },
  chipText: { fontSize: 11, fontWeight: '700', color: C.muted },
  chipTextOn: { color: C.text },
  clearBtn: { width: 22, height: 22, borderRadius: 11, backgroundColor: '#FFE0E0', alignItems: 'center', justifyContent: 'center', marginLeft: 2 },
  modal: { flex: 1, backgroundColor: 'rgba(0,0,0,0.4)', alignItems: 'center', justifyContent: 'center', padding: 24 },
  modalSheet: { width: '100%', maxWidth: 360, backgroundColor: C.surface, borderRadius: 14, padding: 20 },
  modalTitle: { fontSize: 16, fontWeight: '800', color: C.text, marginBottom: 12 },
  closeBtn: { backgroundColor: C.text, borderRadius: 8, paddingVertical: 10, alignItems: 'center', marginTop: 12 },
  closeBtnText: { color: '#FFF', fontWeight: '700', fontSize: 14 },
});
