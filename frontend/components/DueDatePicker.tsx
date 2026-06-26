import React, { useState } from 'react';
import { View, Text, TouchableOpacity, StyleSheet, Modal, Platform } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import DateTimePicker from '@react-native-community/datetimepicker';

const C = { primary: '#BDB2FF', text: '#0A0A0A', muted: '#8A8A8A', surface: '#FFF', border: '#E0E0E0', accent: '#81F499' };
const MO = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
const DOW_LETTER = ['S','M','T','W','T','F','S']; // Sun..Sat — first letter

const toISO = (d: Date): string => `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`;

/**
 * Parse an ISO string into a LOCAL Date at midnight of its calendar day.
 * Supports both 'YYYY-MM-DD' (treated as local midnight) and full ISO with time
 * (parsed as UTC by JS, then converted to the device's local Y/M/D).
 */
const parseLocal = (iso: string): Date => {
  if (iso.length === 10) {
    const [y, m, d] = iso.split('-').map(Number);
    return new Date(y, (m || 1) - 1, d || 1, 0, 0, 0, 0);
  }
  // Full ISO with time \u2014 use JS Date parsing then strip to local Y/M/D midnight.
  const dt = new Date(iso);
  if (Number.isNaN(dt.getTime())) return new Date(NaN);
  return new Date(dt.getFullYear(), dt.getMonth(), dt.getDate(), 0, 0, 0, 0);
};

const isSameDate = (a: Date, b: Date) => a.getFullYear() === b.getFullYear() && a.getMonth() === b.getMonth() && a.getDate() === b.getDate();

export interface Option { id: string; label: string; iso: string | null; kind: 'date' | 'later'; }

/**
 * Build the chip list: 8 consecutive days starting from today (today .. today+7).
 * Each chip is labelled "<day-of-month><DOW-letter>" e.g. "25W".
 * A final calendar chip lets the user pick a custom future date.
 */
export function buildOptions(): Option[] {
  const today = new Date(); today.setHours(0,0,0,0);
  const opts: Option[] = [];
  for (let i = 0; i < 8; i += 1) {
    const d = new Date(today);
    d.setDate(today.getDate() + i);
    opts.push({
      id: toISO(d),
      label: `${d.getDate()}${DOW_LETTER[d.getDay()]}`,
      iso: toISO(d),
      kind: 'date',
    });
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
 * Render label for a task row (timezone-safe). Always returns 'DD-Mmm'.
 * No special 'Today'/'Tomorrow'/'Overdue' wording — the colour conveys urgency.
 * Accepts both pure 'YYYY-MM-DD' and full ISO with time.
 */
export function dueDateLabel(iso?: string | null): string {
  if (!iso) return '';
  const d = parseLocal(iso);
  if (Number.isNaN(d.getTime())) return '';
  return `${String(d.getDate()).padStart(2,'0')}-${MO[d.getMonth()]}`;
}

/**
 * Pick a colour for a due-date text on a task row (timezone-safe):
 *  - past (< today)       → Red
 *  - today or today+1     → Blue
 *  - today+2 or later     → Black
 * Accepts both pure 'YYYY-MM-DD' and full ISO with time.
 */
export function dueDateColor(iso?: string | null): string {
  const BLACK = '#0A0A0A';
  const BLUE = '#2563EB';
  const RED = '#DC2626';
  if (!iso) return BLACK;
  const d = parseLocal(iso);
  if (Number.isNaN(d.getTime())) return BLACK;
  const today = new Date(); today.setHours(0,0,0,0);
  const tomorrow = new Date(today); tomorrow.setDate(today.getDate() + 1);
  if (d < today) return RED;
  if (isSameDate(d, today) || isSameDate(d, tomorrow)) return BLUE;
  return BLACK;
}

/** True if due_date is strictly before today (local). Kept for callers that still need a boolean. */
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
