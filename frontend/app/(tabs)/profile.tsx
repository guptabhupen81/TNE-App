import React, { useState, useEffect, useCallback } from 'react';
import {
  View, Text, TextInput, TouchableOpacity, FlatList, StyleSheet,
  KeyboardAvoidingView, Platform, ActivityIndicator, SafeAreaView, ScrollView, Alert,
} from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { useAuth } from '../../context/AuthContext';

const C = {
  bg: '#FFFDF7', surface: '#FFF', primary: '#BDB2FF', secondary: '#F2C94C',
  accent: '#81F499', text: '#0A0A0A', muted: '#52525B', border: '#0A0A0A',
  error: '#FF6B6B',
};

export default function ProfileScreen() {
  const { user, apiFetch, logout, updateUser } = useAuth();
  const [shortName, setShortName] = useState(user?.short_name || '');
  const [savingName, setSavingName] = useState(false);
  const [inviteEmail, setInviteEmail] = useState('');
  const [accessType, setAccessType] = useState<'view' | 'full'>('full');
  const [scope, setScope] = useState<'both' | 'task' | 'expense'>('both');
  const [sending, setSending] = useState(false);
  const [invitations, setInvitations] = useState<{ received: any[]; sent: any[] }>({ received: [], sent: [] });
  const [connections, setConnections] = useState<any[]>([]);
  const [loadingData, setLoadingData] = useState(true);

  const fetchData = useCallback(async () => {
    setLoadingData(true);
    try {
      const [invRes, connRes] = await Promise.all([
        apiFetch('/invitations'),
        apiFetch('/connections'),
      ]);
      if (invRes.ok) setInvitations(await invRes.json());
      if (connRes.ok) setConnections(await connRes.json());
    } catch (e) { console.error(e); }
    finally { setLoadingData(false); }
  }, [apiFetch]);

  useEffect(() => { fetchData(); }, [fetchData]);

  const saveShortName = async () => {
    if (!shortName.trim()) return;
    setSavingName(true);
    try {
      const res = await apiFetch('/auth/profile', {
        method: 'PUT', body: JSON.stringify({ short_name: shortName.trim() }),
      });
      if (res.ok) {
        const updated = await res.json();
        updateUser(updated);
      }
    } catch (e) { console.error(e); }
    finally { setSavingName(false); }
  };

  const sendInvite = async () => {
    if (!inviteEmail.trim() || !inviteEmail.includes('@')) {
      Alert.alert('Error', 'Please enter a valid email');
      return;
    }
    setSending(true);
    try {
      const res = await apiFetch('/invitations', {
        method: 'POST',
        body: JSON.stringify({ to_email: inviteEmail.trim().toLowerCase(), access_type: accessType, scope }),
      });
      if (res.ok) {
        setInviteEmail('');
        Alert.alert('Success', 'Invitation sent!');
        fetchData();
      } else {
        const err = await res.json();
        Alert.alert('Error', err.detail || 'Failed to send invitation');
      }
    } catch (e) { console.error(e); }
    finally { setSending(false); }
  };

  const respondInvitation = async (invId: string, action: string) => {
    try {
      const res = await apiFetch(`/invitations/${invId}/respond`, {
        method: 'PUT', body: JSON.stringify({ action }),
      });
      if (res.ok) fetchData();
    } catch (e) { console.error(e); }
  };

  return (
    <SafeAreaView style={styles.safe}>
      <KeyboardAvoidingView style={styles.flex} behavior={Platform.OS === 'ios' ? 'padding' : 'height'}>
        <ScrollView contentContainerStyle={styles.scroll} keyboardShouldPersistTaps="handled">
          {/* User Info */}
          <View style={styles.header}>
            <View style={styles.avatar}>
              <Text style={styles.avatarText}>{(user?.short_name || user?.name || '?')[0].toUpperCase()}</Text>
            </View>
            <Text style={styles.userName}>{user?.short_name || user?.name}</Text>
            <Text style={styles.userEmail}>{user?.email}</Text>
          </View>

          {/* Short Name */}
          <View style={styles.section}>
            <Text style={styles.sectionTitle}>Short Name</Text>
            <View style={styles.nameRow}>
              <TextInput
                testID="short-name-input"
                style={styles.nameInput}
                placeholder="Your short name"
                placeholderTextColor={C.muted}
                value={shortName}
                onChangeText={setShortName}
              />
              <TouchableOpacity
                testID="save-name-button"
                style={styles.saveBtn}
                onPress={saveShortName}
                disabled={savingName}
              >
                {savingName ? (
                  <ActivityIndicator size="small" color={C.text} />
                ) : (
                  <Ionicons name="checkmark" size={20} color={C.text} />
                )}
              </TouchableOpacity>
            </View>
          </View>

          {/* Invite User */}
          <View style={styles.section}>
            <Text style={styles.sectionTitle}>Invite User</Text>
            <TextInput
              testID="invite-email-input"
              style={styles.inviteInput}
              placeholder="user@email.com"
              placeholderTextColor={C.muted}
              value={inviteEmail}
              onChangeText={setInviteEmail}
              keyboardType="email-address"
              autoCapitalize="none"
            />
            <View style={styles.optionRow}>
              <Text style={styles.optionLabel}>Access:</Text>
              {(['view', 'full'] as const).map(t => (
                <TouchableOpacity
                  key={t}
                  testID={`access-${t}`}
                  style={[styles.optionBtn, accessType === t && styles.optionBtnActive]}
                  onPress={() => setAccessType(t)}
                >
                  <Text style={[styles.optionBtnText, accessType === t && styles.optionBtnTextActive]}>
                    {t === 'view' ? 'View' : 'Full'}
                  </Text>
                </TouchableOpacity>
              ))}
            </View>
            <View style={styles.optionRow}>
              <Text style={styles.optionLabel}>Scope:</Text>
              {(['task', 'expense', 'both'] as const).map(s => (
                <TouchableOpacity
                  key={s}
                  testID={`scope-${s}`}
                  style={[styles.optionBtn, scope === s && styles.optionBtnActiveGreen]}
                  onPress={() => setScope(s)}
                >
                  <Text style={[styles.optionBtnText, scope === s && styles.optionBtnTextActive]}>
                    {s === 'both' ? 'Both' : s === 'task' ? 'Tasks' : 'Expenses'}
                  </Text>
                </TouchableOpacity>
              ))}
            </View>
            <TouchableOpacity
              testID="send-invite-button"
              style={[styles.inviteBtn, sending && styles.btnDisabled]}
              onPress={sendInvite}
              disabled={sending}
            >
              {sending ? (
                <ActivityIndicator size="small" color={C.text} />
              ) : (
                <Text style={styles.inviteBtnText}>Send Invitation</Text>
              )}
            </TouchableOpacity>
          </View>

          {/* Pending Invitations */}
          {invitations.received.length > 0 && (
            <View style={styles.section}>
              <Text style={styles.sectionTitle}>Received Invitations</Text>
              {invitations.received.map(inv => (
                <View key={inv.invitation_id} style={styles.invCard}>
                  <View style={styles.invInfo}>
                    <Text style={styles.invFrom}>{inv.from_user_name || inv.from_user_email}</Text>
                    <Text style={styles.invDetail}>
                      {inv.access_type} access · {inv.scope === 'both' ? 'Tasks & Expenses' : inv.scope}
                    </Text>
                  </View>
                  <View style={styles.invActions}>
                    <TouchableOpacity
                      testID={`accept-inv-${inv.invitation_id}`}
                      style={styles.acceptBtn}
                      onPress={() => respondInvitation(inv.invitation_id, 'accept')}
                    >
                      <Ionicons name="checkmark" size={18} color={C.text} />
                    </TouchableOpacity>
                    <TouchableOpacity
                      testID={`reject-inv-${inv.invitation_id}`}
                      style={styles.rejectBtn}
                      onPress={() => respondInvitation(inv.invitation_id, 'reject')}
                    >
                      <Ionicons name="close" size={18} color={C.text} />
                    </TouchableOpacity>
                  </View>
                </View>
              ))}
            </View>
          )}

          {/* Connections */}
          {connections.length > 0 && (
            <View style={styles.section}>
              <Text style={styles.sectionTitle}>Connections</Text>
              {connections.map((conn, i) => (
                <View key={i} style={styles.connCard}>
                  <View style={styles.connAvatar}>
                    <Text style={styles.connAvatarText}>{(conn.name || '?')[0].toUpperCase()}</Text>
                  </View>
                  <View style={styles.connInfo}>
                    <Text style={styles.connName}>{conn.name || conn.email}</Text>
                    <Text style={styles.connDetail}>
                      {conn.access_type} · {conn.scope === 'both' ? 'Tasks & Expenses' : conn.scope}
                    </Text>
                  </View>
                </View>
              ))}
            </View>
          )}

          {/* Sent Invitations */}
          {invitations.sent.length > 0 && (
            <View style={styles.section}>
              <Text style={styles.sectionTitle}>Sent Invitations</Text>
              {invitations.sent.map(inv => (
                <View key={inv.invitation_id} style={styles.sentCard}>
                  <Text style={styles.sentEmail}>{inv.to_email}</Text>
                  <View style={[styles.statusBadge,
                    inv.status === 'accepted' ? styles.statusAccepted :
                    inv.status === 'rejected' ? styles.statusRejected : styles.statusPending
                  ]}>
                    <Text style={styles.statusText}>{inv.status}</Text>
                  </View>
                </View>
              ))}
            </View>
          )}

          {/* Logout */}
          <TouchableOpacity testID="logout-button" style={styles.logoutBtn} onPress={logout}>
            <Ionicons name="log-out-outline" size={20} color={C.error} />
            <Text style={styles.logoutText}>Logout</Text>
          </TouchableOpacity>
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: C.bg },
  flex: { flex: 1 },
  scroll: { padding: 20, paddingBottom: 40 },
  header: { alignItems: 'center', paddingVertical: 24 },
  avatar: {
    width: 72, height: 72, borderRadius: 36, backgroundColor: C.primary, borderWidth: 2,
    borderColor: C.border, alignItems: 'center', justifyContent: 'center',
    shadowColor: C.border, shadowOffset: { width: 3, height: 3 }, shadowOpacity: 1, shadowRadius: 0, elevation: 4,
  },
  avatarText: { fontSize: 28, fontWeight: '900', color: C.text },
  userName: { fontSize: 22, fontWeight: '900', color: C.text, marginTop: 12 },
  userEmail: { fontSize: 14, color: C.muted, fontWeight: '500', marginTop: 2 },
  section: {
    backgroundColor: C.surface, borderWidth: 2, borderColor: C.border, borderRadius: 14, padding: 18,
    marginBottom: 16,
    shadowColor: C.border, shadowOffset: { width: 3, height: 3 }, shadowOpacity: 1, shadowRadius: 0, elevation: 3,
  },
  sectionTitle: { fontSize: 16, fontWeight: '800', color: C.text, marginBottom: 12 },
  nameRow: { flexDirection: 'row', gap: 8 },
  nameInput: {
    flex: 1, fontSize: 15, color: C.text, backgroundColor: C.bg, borderWidth: 2, borderColor: C.border,
    borderRadius: 10, paddingHorizontal: 14, paddingVertical: 10, fontWeight: '500',
  },
  saveBtn: {
    width: 44, height: 44, borderRadius: 10, backgroundColor: C.accent, borderWidth: 2,
    borderColor: C.border, alignItems: 'center', justifyContent: 'center',
  },
  inviteInput: {
    fontSize: 15, color: C.text, backgroundColor: C.bg, borderWidth: 2, borderColor: C.border,
    borderRadius: 10, paddingHorizontal: 14, paddingVertical: 10, fontWeight: '500', marginBottom: 12,
  },
  optionRow: { flexDirection: 'row', alignItems: 'center', gap: 8, marginBottom: 10 },
  optionLabel: { fontSize: 13, fontWeight: '700', color: C.muted, width: 55 },
  optionBtn: {
    paddingHorizontal: 14, paddingVertical: 7, borderRadius: 8, borderWidth: 2,
    borderColor: C.border, backgroundColor: C.bg,
  },
  optionBtnActive: { backgroundColor: C.primary },
  optionBtnActiveGreen: { backgroundColor: C.accent },
  optionBtnText: { fontSize: 13, fontWeight: '700', color: C.muted },
  optionBtnTextActive: { color: C.text },
  inviteBtn: {
    backgroundColor: C.secondary, borderWidth: 2, borderColor: C.border, borderRadius: 10,
    paddingVertical: 12, alignItems: 'center', marginTop: 4,
    shadowColor: C.border, shadowOffset: { width: 3, height: 3 }, shadowOpacity: 1, shadowRadius: 0, elevation: 3,
  },
  btnDisabled: { opacity: 0.7 },
  inviteBtnText: { fontSize: 15, fontWeight: '800', color: C.text },
  invCard: {
    flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between',
    backgroundColor: C.bg, borderWidth: 2, borderColor: C.border, borderRadius: 10,
    padding: 12, marginBottom: 8,
  },
  invInfo: { flex: 1 },
  invFrom: { fontSize: 14, fontWeight: '700', color: C.text },
  invDetail: { fontSize: 12, color: C.muted, marginTop: 2 },
  invActions: { flexDirection: 'row', gap: 8 },
  acceptBtn: {
    width: 36, height: 36, borderRadius: 8, backgroundColor: C.accent, borderWidth: 2,
    borderColor: C.border, alignItems: 'center', justifyContent: 'center',
  },
  rejectBtn: {
    width: 36, height: 36, borderRadius: 8, backgroundColor: C.error, borderWidth: 2,
    borderColor: C.border, alignItems: 'center', justifyContent: 'center',
  },
  connCard: {
    flexDirection: 'row', alignItems: 'center', gap: 12,
    backgroundColor: C.bg, borderWidth: 2, borderColor: C.border, borderRadius: 10,
    padding: 12, marginBottom: 8,
  },
  connAvatar: {
    width: 40, height: 40, borderRadius: 20, backgroundColor: C.primary,
    alignItems: 'center', justifyContent: 'center', borderWidth: 1.5, borderColor: C.border,
  },
  connAvatarText: { fontSize: 16, fontWeight: '800', color: C.text },
  connInfo: { flex: 1 },
  connName: { fontSize: 14, fontWeight: '700', color: C.text },
  connDetail: { fontSize: 12, color: C.muted, marginTop: 1, textTransform: 'capitalize' },
  sentCard: {
    flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between',
    backgroundColor: C.bg, borderWidth: 2, borderColor: C.border, borderRadius: 10,
    padding: 12, marginBottom: 8,
  },
  sentEmail: { fontSize: 14, fontWeight: '600', color: C.text, flex: 1 },
  statusBadge: { paddingHorizontal: 10, paddingVertical: 4, borderRadius: 6, borderWidth: 1.5, borderColor: C.border },
  statusPending: { backgroundColor: C.secondary },
  statusAccepted: { backgroundColor: C.accent },
  statusRejected: { backgroundColor: C.error },
  statusText: { fontSize: 11, fontWeight: '700', color: C.text, textTransform: 'capitalize' },
  logoutBtn: {
    flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8,
    paddingVertical: 14, borderRadius: 12, borderWidth: 2, borderColor: C.error, marginTop: 8,
  },
  logoutText: { fontSize: 15, fontWeight: '700', color: C.error },
});
