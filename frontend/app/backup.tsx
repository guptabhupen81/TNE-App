import React, { useState, useEffect, useCallback } from 'react';
import { View, Text, TextInput, TouchableOpacity, StyleSheet, SafeAreaView, ScrollView, Alert, ActivityIndicator, Switch } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { useRouter } from 'expo-router';
import { useAuth } from '../context/AuthContext';

const C = { bg: '#FFFDF7', surface: '#FFF', primary: '#BDB2FF', secondary: '#F2C94C', accent: '#81F499', text: '#0A0A0A', muted: '#8A8A8A', border: '#E0E0E0', error: '#FF6B6B' };
const HOURS = Array.from({ length: 24 }, (_, i) => i);
const fmtHour = (h: number) => `${h === 0 ? 12 : h > 12 ? h - 12 : h}:00 ${h < 12 ? 'AM' : 'PM'}`;

interface Backup { backup_id: string; size_kb: number; task_count: number; expense_count: number; created_at: string; uploaded_to_drive: boolean; }
interface DriveStatus { configured: boolean; connected: boolean; email?: string; }

export default function BackupScreen() {
  const { apiFetch } = useAuth();
  const router = useRouter();
  const [backups, setBackups] = useState<Backup[]>([]);
  const [schedule, setSchedule] = useState({ enabled: false, hour: 2, has_password: false, last_auto_backup: null as string | null });
  const [driveStatus, setDriveStatus] = useState<DriveStatus>({ configured: false, connected: false });
  const [password, setPassword] = useState('');
  const [restorePassword, setRestorePassword] = useState('');
  const [schedHour, setSchedHour] = useState(2);
  const [schedEnabled, setSchedEnabled] = useState(false);
  const [schedPassword, setSchedPassword] = useState('');
  const [showSchedPw, setShowSchedPw] = useState(false);
  const [loading, setLoading] = useState(true);
  const [backing, setBacking] = useState(false);
  const [restoring, setRestoring] = useState(false);
  const [selectedRestore, setSelectedRestore] = useState<string | null>(null);

  const fetchAll = useCallback(async () => {
    try {
      const [bkRes, schRes, drRes] = await Promise.all([
        apiFetch('/backup/list'), apiFetch('/backup/schedule'), apiFetch('/drive/status'),
      ]);
      if (bkRes.ok) setBackups(await bkRes.json());
      if (schRes.ok) {
        const s = await schRes.json();
        setSchedule(s); setSchedEnabled(s.enabled); setSchedHour(s.hour);
      }
      if (drRes.ok) setDriveStatus(await drRes.json());
    } catch (e) {}
    finally { setLoading(false); }
  }, [apiFetch]);

  useEffect(() => { fetchAll(); }, [fetchAll]);

  // Trigger auto-backup on screen mount
  useEffect(() => { apiFetch('/backup/auto', { method: 'POST' }).catch(() => {}); }, [apiFetch]);

  const createBackup = async () => {
    if (password.length < 4) { Alert.alert('Error', 'Password must be at least 4 characters'); return; }
    setBacking(true);
    try {
      const res = await apiFetch('/backup/create', { method: 'POST', body: JSON.stringify({ password }) });
      if (res.ok) {
        const data = await res.json();
        Alert.alert('Backup Created', `${data.task_count} tasks, ${data.expense_count} expenses backed up (${data.size_kb}KB)`);
        setPassword('');
        fetchAll();
      } else {
        const err = await res.json();
        Alert.alert('Error', err.detail || 'Backup failed');
      }
    } catch (e) { Alert.alert('Error', 'Backup failed'); }
    finally { setBacking(false); }
  };

  const restoreBackup = async () => {
    if (!selectedRestore) return;
    if (restorePassword.length < 4) { Alert.alert('Error', 'Enter your backup password'); return; }
    Alert.alert('Restore Backup', 'This will replace all your current tasks and expenses. Continue?', [
      { text: 'Cancel', style: 'cancel' },
      { text: 'Restore', style: 'destructive', onPress: async () => {
        setRestoring(true);
        try {
          const res = await apiFetch('/backup/restore', { method: 'POST', body: JSON.stringify({ password: restorePassword, backup_id: selectedRestore }) });
          if (res.ok) {
            const data = await res.json();
            Alert.alert('Restored', `${data.tasks_restored} tasks, ${data.expenses_restored} expenses restored`);
            setRestorePassword(''); setSelectedRestore(null);
          } else {
            const err = await res.json();
            Alert.alert('Error', err.detail || 'Restore failed');
          }
        } catch (e) { Alert.alert('Error', 'Restore failed'); }
        finally { setRestoring(false); }
      }},
    ]);
  };

  const saveSchedule = async () => {
    try {
      const body: any = { enabled: schedEnabled, hour: schedHour };
      if (schedPassword) body.password = schedPassword;
      const res = await apiFetch('/backup/schedule', { method: 'PUT', body: JSON.stringify(body) });
      if (res.ok) {
        Alert.alert('Saved', schedEnabled ? `Daily backup at ${fmtHour(schedHour)}` : 'Auto backup disabled');
        setShowSchedPw(false); setSchedPassword('');
        fetchAll();
      }
    } catch (e) {}
  };

  const connectDrive = async () => {
    try {
      const res = await apiFetch('/drive/connect');
      if (res.ok) {
        const data = await res.json();
        Alert.alert('Connect Google Drive', 'Open browser to connect your Google Drive?', [
          { text: 'Cancel' },
          { text: 'Connect', onPress: () => { /* In real mobile app: Linking.openURL(data.authorization_url) */ Alert.alert('Info', 'Google Drive OAuth will open in browser. Add GOOGLE_CLIENT_ID to backend .env to enable.'); } },
        ]);
      } else {
        const err = await res.json();
        Alert.alert('Info', err.detail || 'Google Drive not available');
      }
    } catch (e) { Alert.alert('Info', 'Google Drive connection not available yet'); }
  };

  const fmtDate = (d: string) => {
    const dt = new Date(d);
    return `${dt.toLocaleDateString()} ${dt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`;
  };

  if (loading) return <SafeAreaView style={st.safe}><View style={st.center}><ActivityIndicator size="large" color={C.primary} /></View></SafeAreaView>;

  return (
    <SafeAreaView style={st.safe}>
      <View style={st.header}>
        <TouchableOpacity testID="backup-back-btn" onPress={() => router.back()} style={st.backBtn}>
          <Ionicons name="arrow-back" size={22} color={C.text} />
        </TouchableOpacity>
        <Text style={st.headerTitle}>Backup</Text>
        <View style={{ width: 38 }} />
      </View>
      <ScrollView contentContainerStyle={st.scroll}>
        {/* Google Drive */}
        <View style={st.section}>
          <View style={st.sectionHeader}>
            <Ionicons name="logo-google" size={20} color={C.text} />
            <Text style={st.sectionTitle}>Google Drive</Text>
          </View>
          {driveStatus.connected ? (
            <View style={st.driveConnected}>
              <Ionicons name="checkmark-circle" size={18} color={C.accent} />
              <Text style={st.driveText}>Connected{driveStatus.email ? ` · ${driveStatus.email}` : ''}</Text>
            </View>
          ) : (
            <TouchableOpacity testID="connect-drive-btn" style={st.driveBtn} onPress={connectDrive}>
              <Text style={st.driveBtnText}>Connect Google Drive</Text>
            </TouchableOpacity>
          )}
          <Text style={st.hint}>Backups will upload to your Drive when connected</Text>
        </View>

        {/* Manual Backup */}
        <View style={st.section}>
          <Text style={st.sectionTitle}>Back Up Now</Text>
          <Text style={st.hint}>Create an encrypted backup of all your data</Text>
          <View style={st.pwRow}>
            <Ionicons name="lock-closed-outline" size={18} color={C.muted} />
            <TextInput testID="backup-password" style={st.pwInput} placeholder="Encryption password" placeholderTextColor={C.muted} value={password} onChangeText={setPassword} secureTextEntry />
          </View>
          <TouchableOpacity testID="create-backup-btn" style={[st.actionBtn, backing && st.btnOff]} onPress={createBackup} disabled={backing}>
            {backing ? <ActivityIndicator color="#FFF" size="small" /> : <><Ionicons name="cloud-upload-outline" size={18} color="#FFF" /><Text style={st.actionBtnText}>Back Up</Text></>}
          </TouchableOpacity>
        </View>

        {/* Schedule */}
        <View style={st.section}>
          <View style={st.schedRow}>
            <Text style={st.sectionTitle}>Daily Auto Backup</Text>
            <Switch testID="schedule-toggle" value={schedEnabled} onValueChange={v => { setSchedEnabled(v); if (v && !schedule.has_password) setShowSchedPw(true); }} trackColor={{ false: '#DDD', true: C.primary }} thumbColor="#FFF" />
          </View>
          {schedEnabled && (
            <>
              <Text style={st.subLabel}>Backup at</Text>
              <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={st.hourRow}>
                {HOURS.filter(h => [0, 2, 6, 8, 12, 18, 22].includes(h)).map(h => (
                  <TouchableOpacity key={h} testID={`hour-${h}`} style={[st.hourChip, schedHour === h && st.hourChipOn]} onPress={() => setSchedHour(h)}>
                    <Text style={[st.hourText, schedHour === h && st.hourTextOn]}>{fmtHour(h)}</Text>
                  </TouchableOpacity>
                ))}
              </ScrollView>
              {(showSchedPw || !schedule.has_password) && (
                <View style={st.pwRow}>
                  <Ionicons name="lock-closed-outline" size={18} color={C.muted} />
                  <TextInput testID="schedule-password" style={st.pwInput} placeholder="Set backup password" placeholderTextColor={C.muted} value={schedPassword} onChangeText={setSchedPassword} secureTextEntry />
                </View>
              )}
              {schedule.has_password && !showSchedPw && (
                <TouchableOpacity onPress={() => setShowSchedPw(true)}><Text style={st.changeLink}>Change password</Text></TouchableOpacity>
              )}
              <TouchableOpacity testID="save-schedule-btn" style={st.saveBtn} onPress={saveSchedule}>
                <Text style={st.saveBtnText}>Save Schedule</Text>
              </TouchableOpacity>
              {schedule.last_auto_backup && <Text style={st.lastBackup}>Last auto backup: {fmtDate(schedule.last_auto_backup)}</Text>}
            </>
          )}
        </View>

        {/* Backup History & Restore */}
        <View style={st.section}>
          <Text style={st.sectionTitle}>Backup History</Text>
          {backups.length === 0 ? (
            <Text style={st.hint}>No backups yet</Text>
          ) : (
            backups.map(b => (
              <TouchableOpacity key={b.backup_id} testID={`backup-${b.backup_id}`} style={[st.bkpRow, selectedRestore === b.backup_id && st.bkpRowSel]} onPress={() => setSelectedRestore(selectedRestore === b.backup_id ? null : b.backup_id)}>
                <View style={st.bkpInfo}>
                  <Text style={st.bkpDate}>{fmtDate(b.created_at)}</Text>
                  <Text style={st.bkpMeta}>{b.task_count} tasks · {b.expense_count} expenses · {b.size_kb}KB</Text>
                </View>
                {b.uploaded_to_drive && <Ionicons name="cloud-done-outline" size={18} color={C.accent} />}
                <Ionicons name={selectedRestore === b.backup_id ? 'radio-button-on' : 'radio-button-off'} size={20} color={selectedRestore === b.backup_id ? C.primary : C.muted} />
              </TouchableOpacity>
            ))
          )}
          {selectedRestore && (
            <View style={st.restoreBox}>
              <Text style={st.subLabel}>Enter backup password to restore</Text>
              <View style={st.pwRow}>
                <Ionicons name="lock-open-outline" size={18} color={C.muted} />
                <TextInput testID="restore-password" style={st.pwInput} placeholder="Backup password" placeholderTextColor={C.muted} value={restorePassword} onChangeText={setRestorePassword} secureTextEntry />
              </View>
              <TouchableOpacity testID="restore-btn" style={[st.restoreBtn, restoring && st.btnOff]} onPress={restoreBackup} disabled={restoring}>
                {restoring ? <ActivityIndicator color="#FFF" size="small" /> : <><Ionicons name="refresh-outline" size={18} color="#FFF" /><Text style={st.restoreBtnText}>Restore</Text></>}
              </TouchableOpacity>
            </View>
          )}
        </View>

        <Text style={st.footerNote}>Backups are encrypted with AES-256. Remember your password — it cannot be recovered.</Text>
      </ScrollView>
    </SafeAreaView>
  );
}

const st = StyleSheet.create({
  safe: { flex: 1, backgroundColor: C.bg }, center: { flex: 1, justifyContent: 'center', alignItems: 'center' },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 16, paddingVertical: 12, borderBottomWidth: 1, borderBottomColor: C.border },
  backBtn: { padding: 8 },
  headerTitle: { fontSize: 18, fontWeight: '700', color: C.text },
  scroll: { padding: 20, paddingBottom: 40 },
  section: { backgroundColor: C.surface, borderRadius: 14, padding: 16, marginBottom: 16, borderWidth: 1, borderColor: C.border },
  sectionHeader: { flexDirection: 'row', alignItems: 'center', gap: 8, marginBottom: 10 },
  sectionTitle: { fontSize: 15, fontWeight: '700', color: C.text },
  hint: { fontSize: 12, color: C.muted, marginBottom: 10 },
  driveConnected: { flexDirection: 'row', alignItems: 'center', gap: 6, marginBottom: 8 },
  driveText: { fontSize: 13, fontWeight: '600', color: C.text },
  driveBtn: { backgroundColor: '#F0F0F0', borderRadius: 10, paddingVertical: 10, alignItems: 'center', marginBottom: 8 },
  driveBtnText: { fontSize: 14, fontWeight: '600', color: C.text },
  pwRow: { flexDirection: 'row', alignItems: 'center', gap: 10, backgroundColor: '#F5F5F5', borderRadius: 10, paddingHorizontal: 12, marginBottom: 10 },
  pwInput: { flex: 1, fontSize: 14, color: C.text, paddingVertical: 10, fontWeight: '500' },
  actionBtn: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8, backgroundColor: C.text, borderRadius: 10, paddingVertical: 12 },
  actionBtnText: { fontSize: 14, fontWeight: '700', color: '#FFF' },
  btnOff: { opacity: 0.6 },
  schedRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 },
  subLabel: { fontSize: 12, fontWeight: '600', color: C.muted, marginBottom: 8 },
  hourRow: { gap: 8, marginBottom: 12 },
  hourChip: { paddingHorizontal: 14, paddingVertical: 7, borderRadius: 16, backgroundColor: '#F0F0F0' },
  hourChipOn: { backgroundColor: C.primary },
  hourText: { fontSize: 12, fontWeight: '600', color: C.muted },
  hourTextOn: { color: C.text },
  changeLink: { fontSize: 12, fontWeight: '600', color: C.primary, marginBottom: 10 },
  saveBtn: { backgroundColor: C.primary, borderRadius: 10, paddingVertical: 10, alignItems: 'center' },
  saveBtnText: { fontSize: 14, fontWeight: '700', color: C.text },
  lastBackup: { fontSize: 11, color: C.muted, marginTop: 8 },
  bkpRow: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingVertical: 10, borderBottomWidth: 1, borderBottomColor: C.border },
  bkpRowSel: { backgroundColor: '#F0EEFF', marginHorizontal: -8, paddingHorizontal: 8, borderRadius: 8 },
  bkpInfo: { flex: 1 },
  bkpDate: { fontSize: 13, fontWeight: '600', color: C.text },
  bkpMeta: { fontSize: 11, color: C.muted, marginTop: 1 },
  restoreBox: { marginTop: 12, paddingTop: 12, borderTopWidth: 1, borderTopColor: C.border },
  restoreBtn: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8, backgroundColor: C.error, borderRadius: 10, paddingVertical: 12 },
  restoreBtnText: { fontSize: 14, fontWeight: '700', color: '#FFF' },
  footerNote: { fontSize: 11, color: C.muted, textAlign: 'center', marginTop: 8, lineHeight: 16 },
});
