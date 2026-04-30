import React, { useState, useEffect } from 'react';
import { View, Text, TouchableOpacity, StyleSheet, Modal, Dimensions } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import AsyncStorage from '@react-native-async-storage/async-storage';

const C = { primary: '#BDB2FF', text: '#0A0A0A', muted: '#8A8A8A', surface: '#FFF', accent: '#81F499' };
const { width } = Dimensions.get('window');

const STEPS = [
  { icon: 'checkbox-outline', title: 'Tasks', body: 'Create tasks, mark them complete, filter by who they\'re assigned to. Long-press a task to move or copy it to another group.' },
  { icon: 'cash-outline', title: 'Expenses', body: 'Log expenses with amount + purpose. Track pending vs updated.' },
  { icon: 'people-outline', title: 'Groups', body: 'Create groups from your invitees. Tasks/expenses assigned to a group are visible to all members.' },
  { icon: 'person-outline', title: 'Profile & Invite', body: 'Invite people by email, set short names, manage backups. While inviting you can also add the user to one or more groups.' },
  { icon: 'cloud-offline-outline', title: 'Works Offline', body: 'Create tasks/expenses even with no internet — they\'ll sync automatically when you\'re back online.' },
];

const KEY = 'tour_seen_v1';

export default function Tour({ visible, onClose }: { visible: boolean; onClose: () => void }) {
  const [step, setStep] = useState(0);
  useEffect(() => { if (visible) setStep(0); }, [visible]);

  const finish = async () => { await AsyncStorage.setItem(KEY, '1'); onClose(); };
  const next = () => { if (step < STEPS.length - 1) setStep(step + 1); else finish(); };

  const s = STEPS[step];
  return (
    <Modal visible={visible} transparent animationType="fade">
      <View style={st.overlay}>
        <View style={st.card}>
          <View style={st.iconCircle}><Ionicons name={s.icon as any} size={28} color={C.text} /></View>
          <Text style={st.title}>{s.title}</Text>
          <Text style={st.body}>{s.body}</Text>
          <View style={st.dots}>
            {STEPS.map((_, i) => <View key={i} style={[st.dot, i === step && st.dotOn]} />)}
          </View>
          <View style={st.row}>
            <TouchableOpacity testID="tour-skip" onPress={finish} style={st.skipBtn}>
              <Text style={st.skipTxt}>Skip</Text>
            </TouchableOpacity>
            <TouchableOpacity testID="tour-next" onPress={next} style={st.nextBtn}>
              <Text style={st.nextTxt}>{step === STEPS.length - 1 ? 'Got it' : 'Next'}</Text>
              <Ionicons name="arrow-forward" size={16} color="#FFF" />
            </TouchableOpacity>
          </View>
        </View>
      </View>
    </Modal>
  );
}

export async function shouldShowTour(): Promise<boolean> {
  try { const v = await AsyncStorage.getItem(KEY); return v !== '1'; } catch { return true; }
}

const st = StyleSheet.create({
  overlay: { flex: 1, backgroundColor: 'rgba(0,0,0,0.55)', alignItems: 'center', justifyContent: 'center', padding: 24 },
  card: { backgroundColor: C.surface, borderRadius: 18, padding: 24, alignItems: 'center', width: Math.min(width - 48, 360) },
  iconCircle: { width: 64, height: 64, borderRadius: 32, backgroundColor: C.primary, alignItems: 'center', justifyContent: 'center', marginBottom: 14 },
  title: { fontSize: 20, fontWeight: '800', color: C.text, marginBottom: 8 },
  body: { fontSize: 14, color: C.muted, textAlign: 'center', lineHeight: 20, marginBottom: 18 },
  dots: { flexDirection: 'row', gap: 6, marginBottom: 18 },
  dot: { width: 6, height: 6, borderRadius: 3, backgroundColor: '#DDD' },
  dotOn: { backgroundColor: C.text, width: 18 },
  row: { flexDirection: 'row', gap: 10, width: '100%' },
  skipBtn: { flex: 1, paddingVertical: 12, borderRadius: 10, borderWidth: 1, borderColor: '#DDD', alignItems: 'center' },
  skipTxt: { fontSize: 14, fontWeight: '700', color: C.muted },
  nextBtn: { flex: 2, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 6, paddingVertical: 12, borderRadius: 10, backgroundColor: C.text },
  nextTxt: { fontSize: 14, fontWeight: '700', color: '#FFF' },
});
