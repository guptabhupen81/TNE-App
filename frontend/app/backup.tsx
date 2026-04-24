import React, { useState, useEffect, useCallback } from 'react';
import {
  View, Text, TextInput, TouchableOpacity, StyleSheet, SafeAreaView, ScrollView,
  Alert, ActivityIndicator, KeyboardAvoidingView, Platform, Switch, AppState,
} from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { useRouter } from 'expo-router';
import * as FileSystem from 'expo-file-system/legacy';
import * as Sharing from 'expo-sharing';
import * as DocumentPicker from 'expo-document-picker';
import { useAuth } from '../context/AuthContext';
import AsyncStorage from '@react-native-async-storage/async-storage';

const C = { bg: '#FFFDF7', surface: '#FFF', primary: '#BDB2FF', secondary: '#F2C94C', accent: '#81F499', text: '#0A0A0A', muted: '#8A8A8A', border: '#E0E0E0', error: '#FF6B6B' };

const BACKUP_DIR = (FileSystem.documentDirectory || '') + 'backups/';

interface LocalBackup { name: string; uri: string; size: number; modTime: number; }

const ensureDir = async () => {
  const info = await FileSystem.getInfoAsync(BACKUP_DIR);
  if (!info.exists) await FileSystem.makeDirectoryAsync(BACKUP_DIR, { intermediates: true });
};

const fmtDate = (ts: number) => {
  const d = new Date(ts * 1000);
  return `${d.toLocaleDateString()} ${d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}`;
};

const fmtSize = (b: number) => b < 1024 ? `${b}B` : `${(b / 1024).toFixed(1)}KB`;

const stamp = () => {
  const d = new Date();
  const pad = (n: number) => String(n).padStart(2, '0');
  return `TNE_${d.getFullYear()}${pad(d.getMonth()+1)}${pad(d.getDate())}_${pad(d.getHours())}${pad(d.getMinutes())}${pad(d.getSeconds())}`;
};

const HOURS = [0, 2, 6, 8, 12, 18, 22];
const fmtHour = (h: number) => `${h === 0 ? 12 : h > 12 ? h - 12 : h}:00 ${h < 12 ? 'AM' : 'PM'}`;

export default function BackupScreen() {
  const { apiFetch } = useAuth();
  const router = useRouter();
  const [backups, setBackups] = useState<LocalBackup[]>([]);
  const [loading, setLoading] = useState(true);
  const [hasPassword, setHasPassword] = useState(false);
  const [showSetPassword, setShowSetPassword] = useState(false);
  const [pw1, setPw1] = useState(''); const [pw2, setPw2] = useState('');
  const [showPw1, setShowPw1] = useState(false); const [showPw2, setShowPw2] = useState(false);
  const [savedPassword, setSavedPassword] = useState('');
  // Restore
  const [restorePassword, setRestorePassword] = useState('');
  const [showRestorePw, setShowRestorePw] = useState(false);
  const [selectedRestore, setSelectedRestore] = useState<LocalBackup | null>(null);
  const [importedBlob, setImportedBlob] = useState<{ name: string; blob: string } | null>(null);
  // UI
  const [backing, setBacking] = useState(false);
  const [restoring, setRestoring] = useState(false);
  // Schedule (local auto backup)
  const [schedEnabled, setSchedEnabled] = useState(false);
  const [schedHour, setSchedHour] = useState(2);
  const [lastAuto, setLastAuto] = useState<number | null>(null);

  const listBackups = useCallback(async () => {
    try {
      await ensureDir();
      const files = await FileSystem.readDirectoryAsync(BACKUP_DIR);
      const items: LocalBackup[] = [];
      for (const f of files) {
        if (!f.endsWith('.dab')) continue;
        const uri = BACKUP_DIR + f;
        const info = await FileSystem.getInfoAsync(uri);
        if (info.exists) {
          items.push({ name: f, uri, size: (info as any).size || 0, modTime: (info as any).modificationTime || 0 });
        }
      }
      items.sort((a, b) => b.modTime - a.modTime);
      setBackups(items);
    } catch (e) { console.error('list backups', e); }
  }, []);

  const fetchAll = useCallback(async () => {
    try {
      await listBackups();
      const pw = await AsyncStorage.getItem('backup_password');
      if (pw) { setSavedPassword(pw); setHasPassword(true); }
      const se = await AsyncStorage.getItem('backup_sched_enabled');
      if (se === '1') setSchedEnabled(true);
      const sh = await AsyncStorage.getItem('backup_sched_hour');
      if (sh) { const n = parseInt(sh, 10); if (!Number.isNaN(n)) setSchedHour(n); }
      const la = await AsyncStorage.getItem('backup_last_auto');
      if (la) { const n = parseInt(la, 10); if (!Number.isNaN(n)) setLastAuto(n); }
    } catch { /* ignore */ }
    finally { setLoading(false); }
  }, [listBackups]);

  useEffect(() => { fetchAll(); }, [fetchAll]);

  // Local auto-backup: run if enabled, password set, and >20h since last
  const runAutoBackupIfDue = useCallback(async () => {
    try {
      if (!schedEnabled || !savedPassword) return;
      const now = Date.now();
      if (lastAuto && now - lastAuto < 20 * 60 * 60 * 1000) return;
      await autoBackup();
    } catch { /* ignore */ }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [schedEnabled, savedPassword, lastAuto]);

  useEffect(() => { runAutoBackupIfDue(); }, [runAutoBackupIfDue]);
  useEffect(() => {
    const sub = AppState.addEventListener('change', s => { if (s === 'active') runAutoBackupIfDue(); });
    return () => sub.remove();
  }, [runAutoBackupIfDue]);

  const autoBackup = async () => {
    if (!savedPassword) return;
    try {
      const res = await apiFetch('/backup/create', { method: 'POST', body: JSON.stringify({ password: savedPassword }) });
      if (!res.ok) return;
      const data = await res.json();
      await ensureDir();
      const name = `${stamp()}.dab`;
      await FileSystem.writeAsStringAsync(BACKUP_DIR + name, data.blob, { encoding: FileSystem.EncodingType.UTF8 });
      await pruneOld(10);
      const now = Date.now();
      await AsyncStorage.setItem('backup_last_auto', String(now));
      setLastAuto(now);
      await listBackups();
    } catch { /* ignore */ }
  };

  const toggleSchedule = async (v: boolean) => {
    if (v && !savedPassword) { Alert.alert('Password needed', 'Set an encryption password first'); return; }
    setSchedEnabled(v);
    await AsyncStorage.setItem('backup_sched_enabled', v ? '1' : '0');
  };

  const changeHour = async (h: number) => {
    setSchedHour(h);
    await AsyncStorage.setItem('backup_sched_hour', String(h));
  };

  const savePassword = async () => {
    if (pw1.length < 4) { Alert.alert('Error', 'Password must be at least 4 characters'); return; }
    if (pw1 !== pw2) { Alert.alert('Error', 'Passwords do not match'); return; }
    await AsyncStorage.setItem('backup_password', pw1);
    setSavedPassword(pw1); setHasPassword(true); setShowSetPassword(false);
    setPw1(''); setPw2('');
    Alert.alert('Saved', 'Encryption password set');
  };

  const createBackup = async () => {
    if (!savedPassword) { setShowSetPassword(true); return; }
    setBacking(true);
    try {
      const prefs = {
        task_sort: (await AsyncStorage.getItem('task_sort')) || 'asc',
        exp_sort: (await AsyncStorage.getItem('exp_sort')) || 'desc',
        task_assignedTo: (await AsyncStorage.getItem('task_assignedTo')) || 'self',
        exp_assignedTo: (await AsyncStorage.getItem('exp_assignedTo')) || 'self',
      };
      await apiFetch('/preferences', { method: 'PUT', body: JSON.stringify({ prefs }) });
      const res = await apiFetch('/backup/create', { method: 'POST', body: JSON.stringify({ password: savedPassword }) });
      if (!res.ok) { const err = await res.json(); Alert.alert('Error', err.detail || 'Backup failed'); return; }
      const data = await res.json();
      // Save encrypted blob to local AppData
      await ensureDir();
      const name = `${stamp()}.dab`;
      const uri = BACKUP_DIR + name;
      await FileSystem.writeAsStringAsync(uri, data.blob, { encoding: FileSystem.EncodingType.UTF8 });
      // Prune to last 10
      await pruneOld(10);
      await listBackups();
      Alert.alert('Backup Saved', `${data.task_count} tasks, ${data.expense_count} expenses\n${name}`);
    } catch (e) { Alert.alert('Error', 'Backup failed'); }
    finally { setBacking(false); }
  };

  const pruneOld = async (keep: number) => {
    const files = await FileSystem.readDirectoryAsync(BACKUP_DIR);
    const dab = files.filter(f => f.endsWith('.dab'));
    const infos: { name: string; mt: number }[] = [];
    for (const f of dab) {
      const info = await FileSystem.getInfoAsync(BACKUP_DIR + f);
      if (info.exists) infos.push({ name: f, mt: (info as any).modificationTime || 0 });
    }
    infos.sort((a, b) => b.mt - a.mt);
    const toDelete = infos.slice(keep);
    for (const f of toDelete) {
      try { await FileSystem.deleteAsync(BACKUP_DIR + f.name, { idempotent: true }); } catch { /* ignore */ }
    }
  };

  const downloadBackup = async (b: LocalBackup) => {
    try {
      const available = await Sharing.isAvailableAsync();
      if (!available) { Alert.alert('Unavailable', 'Sharing is not available on this device'); return; }
      await Sharing.shareAsync(b.uri, {
        dialogTitle: 'Save backup to Downloads',
        mimeType: 'application/octet-stream',
        UTI: 'public.data',
      });
    } catch (e: any) { Alert.alert('Error', e?.message || 'Could not share'); }
  };

  const deleteBackup = async (b: LocalBackup) => {
    Alert.alert('Delete Backup', `Delete ${b.name}?`, [
      { text: 'Cancel', style: 'cancel' },
      { text: 'Delete', style: 'destructive', onPress: async () => {
        try { await FileSystem.deleteAsync(b.uri, { idempotent: true }); listBackups(); } catch { /* ignore */ }
      }},
    ]);
  };

  const pickFromDevice = async () => {
    try {
      const res = await DocumentPicker.getDocumentAsync({ type: '*/*', copyToCacheDirectory: true });
      if (res.canceled) return;
      const asset = res.assets?.[0];
      if (!asset) return;
      const content = await FileSystem.readAsStringAsync(asset.uri, { encoding: FileSystem.EncodingType.UTF8 });
      setImportedBlob({ name: asset.name, blob: content.trim() });
      setSelectedRestore(null);
    } catch (e: any) {
      Alert.alert('Error', e?.message || 'Could not read file. Please pick a valid .dab backup.');
    }
  };

  const restoreBackup = async () => {
    if (restorePassword.length < 4) { Alert.alert('Error', 'Enter your backup password'); return; }
    let blob: string | null = null;
    let label = '';
    if (selectedRestore) {
      try { blob = await FileSystem.readAsStringAsync(selectedRestore.uri, { encoding: FileSystem.EncodingType.UTF8 }); label = selectedRestore.name; }
      catch { Alert.alert('Error', 'Cannot read backup file'); return; }
    } else if (importedBlob) {
      blob = importedBlob.blob; label = importedBlob.name;
    }
    if (!blob) { Alert.alert('Error', 'Select a backup first'); return; }

    Alert.alert('Restore Backup', `Replace all current data with "${label}"?`, [
      { text: 'Cancel', style: 'cancel' },
      { text: 'Restore', style: 'destructive', onPress: async () => {
        setRestoring(true);
        try {
          const res = await apiFetch('/backup/restore', { method: 'POST', body: JSON.stringify({ password: restorePassword, blob }) });
          if (!res.ok) { const err = await res.json(); Alert.alert('Error', err.detail || 'Restore failed'); return; }
          const data = await res.json();
          // Restore preferences locally from server
          try {
            const prefsRes = await apiFetch('/preferences');
            if (prefsRes.ok) {
              const prefs = await prefsRes.json();
              if (prefs.task_sort) await AsyncStorage.setItem('task_sort', prefs.task_sort);
              if (prefs.exp_sort) await AsyncStorage.setItem('exp_sort', prefs.exp_sort);
              if (prefs.task_assignedTo) await AsyncStorage.setItem('task_assignedTo', prefs.task_assignedTo);
              if (prefs.exp_assignedTo) await AsyncStorage.setItem('exp_assignedTo', prefs.exp_assignedTo);
            }
          } catch { /* ignore */ }
          Alert.alert('Restored', `${data.tasks_restored} tasks, ${data.expenses_restored} expenses, ${data.groups_restored || 0} groups restored.`);
          setRestorePassword(''); setSelectedRestore(null); setImportedBlob(null);
        } catch { Alert.alert('Error', 'Restore failed'); }
        finally { setRestoring(false); }
      }},
    ]);
  };

  if (loading) return <SafeAreaView style={st.safe}><View style={st.center}><ActivityIndicator size="large" color={C.primary} /></View></SafeAreaView>;

  return (
    <SafeAreaView style={st.safe}>
      <View style={st.header}>
        <TouchableOpacity testID="backup-back-btn" onPress={() => router.back()} style={st.backBtn}><Ionicons name="arrow-back" size={22} color={C.text} /></TouchableOpacity>
        <Text style={st.headerTitle}>Backup & Restore</Text>
        <View style={{ width: 38 }} />
      </View>
      <KeyboardAvoidingView style={st.flex} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={st.scroll} keyboardShouldPersistTaps="handled">

          {/* Storage Info */}
          <View style={st.infoBox}>
            <Ionicons name="folder-outline" size={18} color={C.text} />
            <Text style={st.infoText}>Backups saved to app storage. Use Download to save a copy to your Downloads folder.</Text>
          </View>

          {/* Encryption Password */}
          <View style={st.section}>
            <Text style={st.sectionTitle}>Encryption Password</Text>
            {hasPassword && !showSetPassword ? (
              <View>
                <View style={st.pwSetRow}><Ionicons name="lock-closed" size={16} color={C.accent} /><Text style={st.pwSetText}>Password is set</Text></View>
                <TouchableOpacity testID="change-pw-btn" onPress={() => setShowSetPassword(true)}><Text style={st.changeLink}>Change password</Text></TouchableOpacity>
              </View>
            ) : (
              <View>
                <Text style={st.hint}>Set a password to encrypt backups (AES-256).</Text>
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
            <Text style={st.hint}>Encrypted backup of tasks, expenses, groups, invitations & settings.</Text>
            <TouchableOpacity testID="create-backup-btn" style={[st.actionBtn, (backing || !hasPassword) && st.btnOff]} onPress={createBackup} disabled={backing || !hasPassword}>
              {backing ? <ActivityIndicator color="#FFF" size="small" /> : <><Ionicons name="save-outline" size={18} color="#FFF" /><Text style={st.actionBtnText}>Back Up</Text></>}
            </TouchableOpacity>
            {!hasPassword && <Text style={st.warnText}>Set encryption password first</Text>}
          </View>

          {/* Auto Backup Schedule (local) */}
          <View style={st.section}>
            <View style={st.rowBetween}>
              <Text style={st.sectionTitle}>Daily Auto Backup</Text>
              <Switch testID="schedule-toggle" value={schedEnabled} onValueChange={toggleSchedule} trackColor={{ false: '#DDD', true: C.primary }} thumbColor="#FFF" />
            </View>
            <Text style={st.hint}>Automatically creates a local backup when you open the app after the set time, once per day.</Text>
            {schedEnabled && (
              <>
                <Text style={st.subLabel}>Preferred time</Text>
                <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={st.hourRow}>
                  {HOURS.map(h => (
                    <TouchableOpacity key={h} testID={`hour-${h}`} style={[st.hourChip, schedHour === h && st.hourChipOn]} onPress={() => changeHour(h)}>
                      <Text style={[st.hourText, schedHour === h && st.hourTextOn]}>{fmtHour(h)}</Text>
                    </TouchableOpacity>
                  ))}
                </ScrollView>
                {lastAuto && <Text style={st.lastBackup}>Last auto backup: {fmtDate(Math.floor(lastAuto / 1000))}</Text>}
              </>
            )}
          </View>

          {/* Backup History */}
          <View style={st.section}>
            <Text style={st.sectionTitle}>Local Backups ({backups.length})</Text>
            {backups.length === 0 ? <Text style={st.hint}>No backups yet. Tap &quot;Back Up&quot; to create one.</Text> : backups.map(b => (
              <View key={b.name} style={[st.bkpRow, selectedRestore?.name === b.name && st.bkpRowSel]}>
                <TouchableOpacity testID={`backup-${b.name}`} style={st.bkpLeft} onPress={() => { setSelectedRestore(selectedRestore?.name === b.name ? null : b); setImportedBlob(null); }}>
                  <Ionicons name={selectedRestore?.name === b.name ? 'radio-button-on' : 'radio-button-off'} size={18} color={selectedRestore?.name === b.name ? C.primary : C.muted} />
                  <View style={st.bkpInfo}>
                    <Text style={st.bkpDate}>{b.name}</Text>
                    <Text style={st.bkpMeta}>{fmtDate(b.modTime)} · {fmtSize(b.size)}</Text>
                  </View>
                </TouchableOpacity>
                <TouchableOpacity testID={`download-${b.name}`} onPress={() => downloadBackup(b)} style={st.iconBtn}><Ionicons name="download-outline" size={18} color={C.text} /></TouchableOpacity>
                <TouchableOpacity testID={`delete-${b.name}`} onPress={() => deleteBackup(b)} style={st.iconBtn}><Ionicons name="trash-outline" size={18} color={C.error} /></TouchableOpacity>
              </View>
            ))}
          </View>

          {/* Restore Section (always visible) */}
          <View style={st.section}>
            <Text style={st.sectionTitle}>Restore Backup</Text>
            <Text style={st.hint}>Pick a backup from the list above, or browse a downloaded file from your device.</Text>

            {/* Current selection card */}
            <View style={st.selBox}>
              <Ionicons name={selectedRestore ? 'folder-outline' : importedBlob ? 'document-attach-outline' : 'alert-circle-outline'} size={18} color={selectedRestore || importedBlob ? C.text : C.muted} />
              <View style={st.flex1}>
                <Text style={[st.selLabel, !(selectedRestore || importedBlob) && st.selLabelEmpty]} numberOfLines={1}>
                  {selectedRestore ? selectedRestore.name : importedBlob ? importedBlob.name : 'No backup selected'}
                </Text>
                <Text style={st.selHint}>
                  {selectedRestore ? 'From app storage' : importedBlob ? 'From device' : 'Select from list or browse device'}
                </Text>
              </View>
              {(selectedRestore || importedBlob) && (
                <TouchableOpacity testID="clear-selection" onPress={() => { setSelectedRestore(null); setImportedBlob(null); }}>
                  <Ionicons name="close-circle" size={20} color={C.muted} />
                </TouchableOpacity>
              )}
            </View>

            <TouchableOpacity testID="browse-device-btn" onPress={pickFromDevice} style={st.browseBtnFull}>
              <Ionicons name="folder-open-outline" size={16} color={C.text} />
              <Text style={st.browseBtnFullText}>Browse downloaded files…</Text>
            </TouchableOpacity>

            <Text style={[st.subLabel, { marginTop: 14 }]}>Password to decrypt</Text>
            <View style={st.pwRow}>
              <Ionicons name="lock-open-outline" size={16} color={C.muted} />
              <TextInput testID="restore-password" style={st.pwInput} placeholder="Backup password" placeholderTextColor={C.muted} value={restorePassword} onChangeText={setRestorePassword} secureTextEntry={!showRestorePw} />
              <TouchableOpacity onPress={() => setShowRestorePw(!showRestorePw)}><Ionicons name={showRestorePw ? 'eye-off' : 'eye'} size={18} color={C.muted} /></TouchableOpacity>
            </View>
            <TouchableOpacity
              testID="restore-btn"
              style={[st.restoreBtn, (restoring || (!selectedRestore && !importedBlob)) && st.btnOff]}
              onPress={restoreBackup}
              disabled={restoring || (!selectedRestore && !importedBlob)}
            >
              {restoring ? <ActivityIndicator color="#FFF" size="small" /> : <><Ionicons name="refresh-outline" size={18} color="#FFF" /><Text style={st.restoreBtnText}>Restore</Text></>}
            </TouchableOpacity>
          </View>

          <Text style={st.footerNote}>Encrypted with AES-256. Remember your password — it cannot be recovered.</Text>
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const st = StyleSheet.create({
  safe: { flex: 1, backgroundColor: C.bg }, flex: { flex: 1 },
  center: { flex: 1, justifyContent: 'center', alignItems: 'center' },
  header: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: 16, paddingVertical: 12, borderBottomWidth: 1, borderBottomColor: C.border },
  backBtn: { padding: 8 }, headerTitle: { fontSize: 18, fontWeight: '700', color: C.text },
  scroll: { padding: 20, paddingBottom: 40 },
  infoBox: { flexDirection: 'row', alignItems: 'flex-start', gap: 8, padding: 12, backgroundColor: '#F0EEFF', borderRadius: 10, marginBottom: 14 },
  infoText: { fontSize: 12, color: C.text, fontWeight: '500', flex: 1, lineHeight: 17 },
  section: { backgroundColor: C.surface, borderRadius: 14, padding: 16, marginBottom: 14, borderWidth: 1, borderColor: C.border },
  sectionTitle: { fontSize: 15, fontWeight: '700', color: C.text, marginBottom: 8 },
  hint: { fontSize: 12, color: C.muted, marginBottom: 10 },
  rowBetween: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 4 },
  browseBtn: { flexDirection: 'row', alignItems: 'center', gap: 4, paddingHorizontal: 10, paddingVertical: 6, borderRadius: 8, backgroundColor: '#F0F0F0' },
  browseText: { fontSize: 11, fontWeight: '700', color: C.text },
  browseBtnFull: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 6, paddingVertical: 11, borderRadius: 10, backgroundColor: '#F0F0F0', marginTop: 8 },
  browseBtnFullText: { fontSize: 13, fontWeight: '700', color: C.text },
  selBox: { flexDirection: 'row', alignItems: 'center', gap: 10, padding: 12, backgroundColor: '#F5F5F5', borderRadius: 10, marginBottom: 4 },
  selLabel: { fontSize: 13, fontWeight: '700', color: C.text },
  selLabelEmpty: { fontWeight: '500', color: C.muted },
  selHint: { fontSize: 11, color: C.muted, marginTop: 1 },
  hourRow: { gap: 8, marginTop: 8, marginBottom: 8 },
  hourChip: { paddingHorizontal: 14, paddingVertical: 7, borderRadius: 16, backgroundColor: '#F0F0F0' },
  hourChipOn: { backgroundColor: C.primary },
  hourText: { fontSize: 12, fontWeight: '600', color: C.muted },
  hourTextOn: { color: C.text },
  lastBackup: { fontSize: 11, color: C.muted, marginTop: 6 },
  importedBox: { flexDirection: 'row', alignItems: 'center', gap: 8, padding: 10, backgroundColor: '#E8FFF0', borderRadius: 8, marginBottom: 8 },
  importedText: { flex: 1, fontSize: 12, fontWeight: '600', color: C.text },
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
  subLabel: { fontSize: 12, fontWeight: '600', color: C.muted, marginBottom: 8 },
  bkpRow: { flexDirection: 'row', alignItems: 'center', paddingVertical: 8, borderBottomWidth: 1, borderBottomColor: C.border },
  bkpRowSel: { backgroundColor: '#F0EEFF', marginHorizontal: -8, paddingHorizontal: 8, borderRadius: 8 },
  bkpLeft: { flex: 1, flexDirection: 'row', alignItems: 'center', gap: 10 },
  bkpInfo: { flex: 1 },
  bkpDate: { fontSize: 13, fontWeight: '600', color: C.text },
  bkpMeta: { fontSize: 11, color: C.muted, marginTop: 1 },
  iconBtn: { padding: 8 },
  restoreBox: { marginTop: 12, paddingTop: 12, borderTopWidth: 1, borderTopColor: C.border },
  restoreBtn: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8, backgroundColor: C.error, borderRadius: 10, paddingVertical: 12 },
  restoreBtnText: { fontSize: 14, fontWeight: '700', color: '#FFF' },
  footerNote: { fontSize: 11, color: C.muted, textAlign: 'center', marginTop: 8, lineHeight: 16 },
});
