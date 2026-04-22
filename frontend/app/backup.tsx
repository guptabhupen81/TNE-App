import React, { useState, useEffect, useCallback } from 'react';
import { View, Text, TextInput, TouchableOpacity, StyleSheet, SafeAreaView, ScrollView, Alert, ActivityIndicator, Switch, Linking } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { useRouter } from 'expo-router';
import { useAuth } from '../context/AuthContext';
import AsyncStorage from '@react-native-async-storage/async-storage';

const C = { bg: '#FFFDF7', surface: '#FFF', primary: '#BDB2FF', secondary: '#F2C94C', accent: '#81F499', text: '#0A0A0A', muted: '#8A8A8A', border: '#E0E0E0', error: '#FF6B6B' };
const HOURS = [0, 2, 6, 8, 12, 18, 22];
const fmtHour = (h: number) => `${h === 0 ? 12 : h > 12 ? h - 12 : h}:00 ${h < 12 ? 'AM' : 'PM'}`;

interface Backup { backup_id: string; size_kb: number; task_count: number; expense_count: number; created_at: string; uploaded_to_drive: boolean; }

export default function BackupScreen() {
  const { apiFetch } = useAuth();
  const router = useRouter();
  const [backups, setBackups] = useState<Backup[]>([]);
  const [schedule, setSchedule] = useState({ enabled: false, hour: 2, has_password: false, last_auto_backup: null as string | null });
  const [driveConfigured, setDriveConfigured] = useState(false);
  const [driveConnected, setDriveConnected] = useState(false);
  // Password management - single password for all backups
  const [hasPassword, setHasPassword] = useState(false);
  const [showSetPassword, setShowSetPassword] = useState(false);
  const [pw1, setPw1] = useState('');
  const [pw2, setPw2] = useState('');
  const [showPw1, setShowPw1] = useState(false);
  const [showPw2, setShowPw2] = useState(false);
  const [savedPassword, setSavedPassword] = useState('');
  // Restore
  const [restorePassword, setRestorePassword] = useState('');
  const [showRestorePw, setShowRestorePw] = useState(false);
  const [selectedRestore, setSelectedRestore] = useState<string | null>(null);
  // Schedule
  const [schedHour, setSchedHour] = useState(2);
  const [schedEnabled, setSchedEnabled] = useState(false);
  // UI state
  const [loading, setLoading] = useState(true);
  const [backing, setBacking] = useState(false);
  const [restoring, setRestoring] = useState(false);

  const fetchAll = useCallback(async () => {
    try {
      const [bkRes, schRes, drRes] = await Promise.all([
        apiFetch('/backup/list'), apiFetch('/backup/schedule'), apiFetch('/drive/status'),
      ]);
      if (bkRes.ok) setBackups(await bkRes.json());
      if (schRes.ok) {
        const s = await schRes.json();
        setSchedule(s); setSchedEnabled(s.enabled); setSchedHour(s.hour);
        if (s.has_password) setHasPassword(true);
      }
      if (drRes.ok) {
        const d = await drRes.json();
        setDriveConfigured(d.configured); setDriveConnected(d.connected);
      }
      // Load saved password from local storage
      const pw = await AsyncStorage.getItem('backup_password');
      if (pw) { setSavedPassword(pw); setHasPassword(true); }
    } catch (e) {}
    finally { setLoading(false); }
  }, [apiFetch]);

  useEffect(() => { fetchAll(); }, [fetchAll]);
  useEffect(() => { apiFetch('/backup/auto', { method: 'POST' }).catch(() => {}); }, [apiFetch]);

  const savePassword = async () => {
    if (pw1.length < 4) { Alert.alert('Error', 'Password must be at least 4 characters'); return; }
    if (pw1 !== pw2) { Alert.alert('Error', 'Passwords do not match'); return; }
    await AsyncStorage.setItem('backup_password', pw1);
    setSavedPassword(pw1); setHasPassword(true); setShowSetPassword(false);
    setPw1(''); setPw2('');
    // Also save to server for auto-backup
    await apiFetch('/backup/schedule', { method: 'PUT', body: JSON.stringify({ enabled: schedEnabled, hour: schedHour, password: pw1 }) });
    Alert.alert('Saved', 'Encryption password set successfully');
  };

  const createBackup = async () => {
    if (!savedPassword) { setShowSetPassword(true); return; }
    setBacking(true);
    try {
      // Save preferences before backup
      const prefs = {
        task_sort: await AsyncStorage.getItem('task_sort') || 'asc',
        exp_sort: await AsyncStorage.getItem('exp_sort') || 'desc',
        task_assignedTo: await AsyncStorage.getItem('task_assignedTo') || 'self',
        exp_assignedTo: await AsyncStorage.getItem('exp_assignedTo') || 'self',
      };
      await apiFetch('/preferences', { method: 'PUT', body: JSON.stringify({ prefs }) });
      const res = await apiFetch('/backup/create', { method: 'POST', body: JSON.stringify({ password: savedPassword }) });
      if (res.ok) {
        const data = await res.json();
        Alert.alert('Backup Created', `${data.task_count} tasks, ${data.expense_count} expenses (${data.size_kb}KB)`);
        fetchAll();
      } else { const err = await res.json(); Alert.alert('Error', err.detail || 'Backup failed'); }
    } catch (e) { Alert.alert('Error', 'Backup failed'); }
    finally { setBacking(false); }
  };

  const restoreBackup = async () => {
    if (!selectedRestore || restorePassword.length < 4) { Alert.alert('Error', 'Enter your backup password'); return; }
    Alert.alert('Restore Backup', 'This will replace all your current data. Continue?', [
      { text: 'Cancel', style: 'cancel' },
      { text: 'Restore', style: 'destructive', onPress: async () => {
        setRestoring(true);
        try {
          const res = await apiFetch('/backup/restore', { method: 'POST', body: JSON.stringify({ password: restorePassword, backup_id: selectedRestore }) });
          if (res.ok) {
            const data = await res.json();
            // Restore preferences locally
            if (data.preferences_restored) {
              const prefsRes = await apiFetch('/preferences');
              if (prefsRes.ok) {
                const prefs = await prefsRes.json();
                if (prefs.task_sort) await AsyncStorage.setItem('task_sort', prefs.task_sort);
                if (prefs.exp_sort) await AsyncStorage.setItem('exp_sort', prefs.exp_sort);
                if (prefs.task_assignedTo) await AsyncStorage.setItem('task_assignedTo', prefs.task_assignedTo);
                if (prefs.exp_assignedTo) await AsyncStorage.setItem('exp_assignedTo', prefs.exp_assignedTo);
              }
            }
            Alert.alert('Restored', `${data.tasks_restored} tasks, ${data.expenses_restored} expenses restored. Settings restored.`);
            setRestorePassword(''); setSelectedRestore(null);
          } else { const err = await res.json(); Alert.alert('Error', err.detail || 'Restore failed'); }
        } catch (e) { Alert.alert('Error', 'Restore failed'); }
        finally { setRestoring(false); }
      }},
    ]);
  };

  const saveSchedule = async () => {
    if (schedEnabled && !savedPassword) { setShowSetPassword(true); return; }
    try {
      const body: any = { enabled: schedEnabled, hour: schedHour };
      if (savedPassword) body.password = savedPassword;
      await apiFetch('/backup/schedule', { method: 'PUT', body: JSON.stringify(body) });
      Alert.alert('Saved', schedEnabled ? `Daily backup at ${fmtHour(schedHour)}` : 'Auto backup disabled');
      fetchAll();
    } catch (e) {}
  };

  const connectDrive = async () => {
    if (!driveConfigured) {
      Alert.alert('Google Drive', 'Google Drive integration is being set up. You\'ll be able to connect your Google account soon.');
      return;
    }
    try {
      const res = await apiFetch('/drive/connect');
      if (res.ok) { const data = await res.json(); if (data.authorization_url) await Linking.openURL(data.authorization_url); }
    } catch (e) { Alert.alert('Error', 'Could not connect to Google Drive'); }
  };

  const fmtDate = (d: string) => { const dt = new Date(d); return `${dt.toLocaleDateString()} ${dt.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`; };

  if (loading) return <SafeAreaView style={st.safe}><View style={st.center}><ActivityIndicator size="large" color={C.primary} /></View></SafeAreaView>;

  return (
    <SafeAreaView style={st.safe}>
      <View style={st.header}>
        <TouchableOpacity testID="backup-back-btn" onPress={() => router.back()} style={st.backBtn}><Ionicons name="arrow-back" size={22} color={C.text} /></TouchableOpacity>
        <Text style={st.headerTitle}>Backup & Restore</Text>
        <View style={{ width: 38 }} />
      </View>
      <ScrollView contentContainerStyle={st.scroll}>
        {/* Google Drive */}
        <View style={st.section}>
          <View style={st.sectionHeader}><Ionicons name="logo-google" size={20} color={C.text} /><Text style={st.sectionTitle}>Google Drive</Text></View>
          {driveConnected ? (
            <View style={st.driveRow}><Ionicons name="checkmark-circle" size={18} color={C.accent} /><Text style={st.driveText}>Connected</Text></View>
          ) : (
            <TouchableOpacity testID="connect-drive-btn" style={st.driveBtn} onPress={connectDrive}>
              <Ionicons name="logo-google" size={18} color={C.text} />
              <Text style={st.driveBtnText}>Connect Google Account</Text>
            </TouchableOpacity>
          )}
          <Text style={st.hint}>Backups will auto-upload to your Google Drive when connected</Text>
        </View>

        {/* Encryption Password */}
        <View style={st.section}>
          <Text style={st.sectionTitle}>Encryption Password</Text>
          {hasPassword && !showSetPassword ? (
            <View>
              <View style={st.pwSetRow}><Ionicons name="lock-closed" size={16} color={C.accent} /><Text style={st.pwSetText}>Password is set</Text></View>
              <TouchableOpacity onPress={() => setShowSetPassword(true)}><Text style={st.changeLink}>Change password</Text></TouchableOpacity>
            </View>
          ) : (
            <View>
              <Text style={st.hint}>Set a password to encrypt all backups. Same password for manual and auto backup.</Text>
              <View style={st.pwRow}>
                <Ionicons name="lock-closed-outline" size={16} color={C.muted} />
                <TextInput testID="pw1-input" style={st.pwInput} placeholder="Enter password" placeholderTextColor={C.muted} value={pw1} onChangeText={setPw1} secureTextEntry={!showPw1} />
                <TouchableOpacity onPress={() => setShowPw1(!showPw1)}><Ionicons name={showPw1 ? 'eye-off' : 'eye'} size={18} color={C.muted} /></TouchableOpacity>
              </View>
              <View style={st.pwRow}>
                <Ionicons name="lock-closed-outline" size={16} color={C.muted} />
                <TextInput testID="pw2-input" style={st.pwInput} placeholder="Confirm password" placeholderTextColor={C.muted} value={pw2} onChangeText={setPw2} secureTextEntry={!showPw2} />
                <TouchableOpacity onPress={() => setShowPw2(!showPw2)}><Ionicons name={showPw2 ? 'eye-off' : 'eye'} size={18} color={C.muted} /></TouchableOpacity>
              </View>
              <TouchableOpacity testID="save-pw-btn" style={st.saveBtn} onPress={savePassword}><Text style={st.saveBtnText}>Save Password</Text></TouchableOpacity>
            </View>
          )}
        </View>

        {/* Manual Backup */}
        <View style={st.section}>
          <Text style={st.sectionTitle}>Back Up Now</Text>
          <Text style={st.hint}>Encrypted backup of all tasks, expenses, invitations & settings</Text>
          <TouchableOpacity testID="create-backup-btn" style={[st.actionBtn, (backing || !hasPassword) && st.btnOff]} onPress={createBackup} disabled={backing}>
            {backing ? <ActivityIndicator color="#FFF" size="small" /> : <><Ionicons name="cloud-upload-outline" size={18} color="#FFF" /><Text style={st.actionBtnText}>Back Up</Text></>}
          </TouchableOpacity>
          {!hasPassword && <Text style={st.warnText}>Set encryption password first</Text>}
        </View>

        {/* Schedule */}
        <View style={st.section}>
          <View style={st.schedRow}>
            <Text style={st.sectionTitle}>Daily Auto Backup</Text>
            <Switch testID="schedule-toggle" value={schedEnabled} onValueChange={setSchedEnabled} trackColor={{ false: '#DDD', true: C.primary }} thumbColor="#FFF" />
          </View>
          {schedEnabled && (
            <>
              <Text style={st.subLabel}>Backup at</Text>
              <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={st.hourRow}>
                {HOURS.map(h => (
                  <TouchableOpacity key={h} testID={`hour-${h}`} style={[st.hourChip, schedHour === h && st.hourChipOn]} onPress={() => setSchedHour(h)}>
                    <Text style={[st.hourText, schedHour === h && st.hourTextOn]}>{fmtHour(h)}</Text>
                  </TouchableOpacity>
                ))}
              </ScrollView>
              <TouchableOpacity testID="save-schedule-btn" style={st.saveBtn} onPress={saveSchedule}><Text style={st.saveBtnText}>Save Schedule</Text></TouchableOpacity>
              {schedule.last_auto_backup && <Text style={st.lastBackup}>Last auto backup: {fmtDate(schedule.last_auto_backup)}</Text>}
            </>
          )}
        </View>

        {/* Backup History & Restore */}
        <View style={st.section}>
          <Text style={st.sectionTitle}>Backup History</Text>
          {backups.length === 0 ? <Text style={st.hint}>No backups yet</Text> : backups.map(b => (
            <TouchableOpacity key={b.backup_id} testID={`backup-${b.backup_id}`} style={[st.bkpRow, selectedRestore === b.backup_id && st.bkpRowSel]} onPress={() => setSelectedRestore(selectedRestore === b.backup_id ? null : b.backup_id)}>
              <View style={st.bkpInfo}>
                <Text style={st.bkpDate}>{fmtDate(b.created_at)}</Text>
                <Text style={st.bkpMeta}>{b.task_count} tasks · {b.expense_count} expenses · {b.size_kb}KB</Text>
              </View>
              {b.uploaded_to_drive && <Ionicons name="cloud-done-outline" size={18} color={C.accent} />}
              <Ionicons name={selectedRestore === b.backup_id ? 'radio-button-on' : 'radio-button-off'} size={20} color={selectedRestore === b.backup_id ? C.primary : C.muted} />
            </TouchableOpacity>
          ))}
          {selectedRestore && (
            <View style={st.restoreBox}>
              <Text style={st.subLabel}>Enter backup password to restore</Text>
              <View style={st.pwRow}>
                <Ionicons name="lock-open-outline" size={16} color={C.muted} />
                <TextInput testID="restore-password" style={st.pwInput} placeholder="Backup password" placeholderTextColor={C.muted} value={restorePassword} onChangeText={setRestorePassword} secureTextEntry={!showRestorePw} />
                <TouchableOpacity onPress={() => setShowRestorePw(!showRestorePw)}><Ionicons name={showRestorePw ? 'eye-off' : 'eye'} size={18} color={C.muted} /></TouchableOpacity>
              </View>
              <TouchableOpacity testID="restore-btn" style={[st.restoreBtn, restoring && st.btnOff]} onPress={restoreBackup} disabled={restoring}>
                {restoring ? <ActivityIndicator color="#FFF" size="small" /> : <><Ionicons name="refresh-outline" size={18} color="#FFF" /><Text style={st.restoreBtnText}>Restore</Text></>}
              </TouchableOpacity>
            </View>
          )}
        </View>
        <Text style={st.footerNote}>Encrypted with AES-256. Remember your password — it cannot be recovered.</Text>
      </ScrollView>
    </SafeAreaView>
  );
}

const st = StyleSheet.create({
  safe: { flex: 1, backgroundColor: C.bg }, center: { flex: 1, justifyContent: 'center', alignItems: 'center' },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 16, paddingVertical: 12, borderBottomWidth: 1, borderBottomColor: C.border },
  backBtn: { padding: 8 }, headerTitle: { fontSize: 18, fontWeight: '700', color: C.text },
  scroll: { padding: 20, paddingBottom: 40 },
  section: { backgroundColor: C.surface, borderRadius: 14, padding: 16, marginBottom: 14, borderWidth: 1, borderColor: C.border },
  sectionHeader: { flexDirection: 'row', alignItems: 'center', gap: 8, marginBottom: 8 },
  sectionTitle: { fontSize: 15, fontWeight: '700', color: C.text },
  hint: { fontSize: 12, color: C.muted, marginBottom: 10 },
  driveRow: { flexDirection: 'row', alignItems: 'center', gap: 6, marginBottom: 6 },
  driveText: { fontSize: 13, fontWeight: '600', color: C.text },
  driveBtn: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8, backgroundColor: '#F0F0F0', borderRadius: 10, paddingVertical: 12, marginBottom: 8 },
  driveBtnText: { fontSize: 14, fontWeight: '600', color: C.text },
  pwSetRow: { flexDirection: 'row', alignItems: 'center', gap: 6, marginBottom: 6 },
  pwSetText: { fontSize: 13, fontWeight: '600', color: C.text },
  changeLink: { fontSize: 12, fontWeight: '600', color: C.primary },
  pwRow: { flexDirection: 'row', alignItems: 'center', gap: 8, backgroundColor: '#F5F5F5', borderRadius: 10, paddingHorizontal: 12, marginBottom: 8 },
  pwInput: { flex: 1, fontSize: 14, color: C.text, paddingVertical: 10, fontWeight: '500' },
  saveBtn: { backgroundColor: C.primary, borderRadius: 10, paddingVertical: 10, alignItems: 'center' },
  saveBtnText: { fontSize: 14, fontWeight: '700', color: C.text },
  actionBtn: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8, backgroundColor: C.text, borderRadius: 10, paddingVertical: 12 },
  actionBtnText: { fontSize: 14, fontWeight: '700', color: '#FFF' },
  btnOff: { opacity: 0.5 },
  warnText: { fontSize: 11, color: C.error, marginTop: 6, textAlign: 'center' },
  schedRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 8 },
  subLabel: { fontSize: 12, fontWeight: '600', color: C.muted, marginBottom: 8 },
  hourRow: { gap: 8, marginBottom: 12 },
  hourChip: { paddingHorizontal: 14, paddingVertical: 7, borderRadius: 16, backgroundColor: '#F0F0F0' },
  hourChipOn: { backgroundColor: C.primary },
  hourText: { fontSize: 12, fontWeight: '600', color: C.muted },
  hourTextOn: { color: C.text },
  lastBackup: { fontSize: 11, color: C.muted, marginTop: 8 },
  bkpRow: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingVertical: 10, borderBottomWidth: 1, borderBottomColor: C.border },
  bkpRowSel: { backgroundColor: '#F0EEFF', marginHorizontal: -8, paddingHorizontal: 8, borderRadius: 8 },
  bkpInfo: { flex: 1 }, bkpDate: { fontSize: 13, fontWeight: '600', color: C.text },
  bkpMeta: { fontSize: 11, color: C.muted, marginTop: 1 },
  restoreBox: { marginTop: 12, paddingTop: 12, borderTopWidth: 1, borderTopColor: C.border },
  restoreBtn: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8, backgroundColor: C.error, borderRadius: 10, paddingVertical: 12 },
  restoreBtnText: { fontSize: 14, fontWeight: '700', color: '#FFF' },
  footerNote: { fontSize: 11, color: C.muted, textAlign: 'center', marginTop: 8, lineHeight: 16 },
});
