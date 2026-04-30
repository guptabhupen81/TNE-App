import React, { useState, useEffect, useCallback } from 'react';
import { View, Text, TextInput, TouchableOpacity, StyleSheet, KeyboardAvoidingView, Platform, ActivityIndicator, SafeAreaView, ScrollView, Alert, AppState } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { useAuth } from '../../context/AuthContext';
import { useRouter } from 'expo-router';

const C = { bg: '#FFFDF7', surface: '#FFF', primary: '#BDB2FF', secondary: '#F2C94C', accent: '#81F499', text: '#0A0A0A', muted: '#8A8A8A', border: '#E0E0E0', error: '#FF6B6B' };

export default function ProfileScreen() {
  const { user, apiFetch, logout, updateUser } = useAuth();
  const router = useRouter();
  const [shortName, setShortName] = useState(user?.short_name || '');
  const [savingName, setSavingName] = useState(false);
  const [inviteEmail, setInviteEmail] = useState('');
  const [accessType, setAccessType] = useState<'view'|'full'>('full');
  const [scope, setScope] = useState<'both'|'task'|'expense'>('both');
  const [inviteGroupIds, setInviteGroupIds] = useState<string[]>([]);
  const [activeGroups, setActiveGroups] = useState<{group_id:string;name:string;scope:string}[]>([]);
  const [sending, setSending] = useState(false);
  const [invitations, setInvitations] = useState<{received:any[];sent:any[]}>({received:[],sent:[]});
  const [connections, setConnections] = useState<any[]>([]);
  const [initialLoading, setInitialLoading] = useState(true);

  const fetchData = useCallback(async () => {
    try {
      const [invRes, connRes, grpRes] = await Promise.all([apiFetch('/invitations'), apiFetch('/connections'), apiFetch('/groups/active')]);
      if (invRes.ok) setInvitations(await invRes.json());
      if (connRes.ok) setConnections(await connRes.json());
      if (grpRes.ok) {
        const gs = await grpRes.json();
        setActiveGroups(gs.filter((g: any) => g.is_owner));
      }
    } catch (e) {}
    finally { setInitialLoading(false); }
  }, [apiFetch]);

  useEffect(() => { fetchData(); }, [fetchData]);

  // Auto-refresh every 15s when foreground
  useEffect(() => {
    let iv = setInterval(fetchData, 15000);
    const sub = AppState.addEventListener('change', s => { clearInterval(iv); if (s === 'active') { fetchData(); iv = setInterval(fetchData, 15000); } });
    return () => { clearInterval(iv); sub.remove(); };
  }, [fetchData]);

  const saveShortName = async () => {
    if (!shortName.trim()) return; setSavingName(true);
    try { const res = await apiFetch('/auth/profile', { method: 'PUT', body: JSON.stringify({ short_name: shortName.trim() }) }); if (res.ok) updateUser(await res.json()); } catch (e) {}
    finally { setSavingName(false); }
  };

  const sendInvite = async () => {
    if (!inviteEmail.trim() || !inviteEmail.includes('@')) { Alert.alert('Error', 'Please enter a valid email'); return; }
    setSending(true);
    try {
      const res = await apiFetch('/invitations', { method: 'POST', body: JSON.stringify({ to_email: inviteEmail.trim().toLowerCase(), access_type: accessType, scope, group_ids: inviteGroupIds }) });
      if (res.ok) { setInviteEmail(''); setInviteGroupIds([]); Alert.alert('Success', 'Invitation sent!'); fetchData(); }
      else { const err = await res.json(); Alert.alert('Error', err.detail || 'Failed'); }
    } catch (e) {} finally { setSending(false); }
  };

  const respond = async (id: string, action: string) => {
    try { const res = await apiFetch(`/invitations/${id}/respond`, { method: 'PUT', body: JSON.stringify({ action }) }); if (res.ok) fetchData(); } catch (e) {}
  };

  if (initialLoading) return <SafeAreaView style={s.safe}><View style={s.center}><ActivityIndicator size="large" color={C.primary} /></View></SafeAreaView>;

  return (
    <SafeAreaView style={s.safe}>
      <KeyboardAvoidingView style={s.flex} behavior={Platform.OS === 'ios' ? 'padding' : 'height'}>
        <ScrollView contentContainerStyle={s.scroll} keyboardShouldPersistTaps="handled">
          <View style={s.header}>
            <View style={s.avatar}><Text style={s.avatarText}>{(user?.short_name || user?.name || '?')[0].toUpperCase()}</Text></View>
            <Text style={s.userName}>{user?.short_name || user?.name}</Text>
            <Text style={s.userEmail}>{user?.email}</Text>
          </View>

          <Text style={s.sectionTitle}>Short Name</Text>
          <View style={s.nameRow}>
            <TextInput testID="short-name-input" style={s.nameInput} placeholder="Your short name" placeholderTextColor={C.muted} value={shortName} onChangeText={setShortName} />
            <TouchableOpacity testID="save-name-button" style={s.saveBtn} onPress={saveShortName} disabled={savingName}>
              {savingName ? <ActivityIndicator size="small" color="#FFF" /> : <Ionicons name="checkmark" size={18} color="#FFF" />}
            </TouchableOpacity>
          </View>

          <Text style={[s.sectionTitle, { marginTop: 24 }]}>Invite User</Text>
          <TextInput testID="invite-email-input" style={s.textInput} placeholder="user@email.com" placeholderTextColor={C.muted} value={inviteEmail} onChangeText={setInviteEmail} keyboardType="email-address" autoCapitalize="none" />
          <View style={s.optRow}>
            <Text style={s.optLabel}>Access</Text>
            {(['view','full'] as const).map(t => (
              <TouchableOpacity key={t} testID={`access-${t}`} style={[s.optBtn, accessType === t && s.optBtnOn]} onPress={() => setAccessType(t)}>
                <Text style={[s.optBtnText, accessType === t && s.optBtnTextOn]}>{t === 'view' ? 'View' : 'Full'}</Text>
              </TouchableOpacity>
            ))}
          </View>
          <View style={s.optRow}>
            <Text style={s.optLabel}>Scope</Text>
            {(['task','expense','both'] as const).map(v => (
              <TouchableOpacity key={v} testID={`scope-${v}`} style={[s.optBtn, scope === v && s.optBtnOnG]} onPress={() => setScope(v)}>
                <Text style={[s.optBtnText, scope === v && s.optBtnTextOn]}>{v === 'both' ? 'Both' : v === 'task' ? 'Tasks' : 'Expenses'}</Text>
              </TouchableOpacity>
            ))}
          </View>
          {activeGroups.length > 0 && (
            <View style={s.groupPickWrap}>
              <Text style={s.optLabel}>Add to groups (optional)</Text>
              <View style={s.groupChipsRow}>
                {activeGroups.map(g => {
                  const on = inviteGroupIds.includes(g.group_id);
                  return (
                    <TouchableOpacity
                      key={g.group_id}
                      testID={`invite-group-${g.group_id}`}
                      style={[s.groupChip, on && s.groupChipOn]}
                      onPress={() => setInviteGroupIds(prev => on ? prev.filter(x => x !== g.group_id) : [...prev, g.group_id])}
                    >
                      <Ionicons name={on ? 'checkmark-circle' : 'add-circle-outline'} size={14} color={on ? C.text : C.muted} />
                      <Text style={[s.groupChipText, on && s.groupChipTextOn]}>{g.name}</Text>
                    </TouchableOpacity>
                  );
                })}
              </View>
            </View>
          )}
          <TouchableOpacity testID="send-invite-button" style={[s.inviteBtn, sending && s.btnOff]} onPress={sendInvite} disabled={sending}>
            {sending ? <ActivityIndicator size="small" color="#FFF" /> : <Text style={s.inviteBtnText}>Send Invitation</Text>}
          </TouchableOpacity>

          {invitations.received.length > 0 && (
            <>
              <Text style={[s.sectionTitle, { marginTop: 24 }]}>Received Invitations</Text>
              {invitations.received.map(inv => (
                <View key={inv.invitation_id} style={s.invRow}>
                  <View style={s.flex}>
                    <Text style={s.invName}>{inv.from_user_name || inv.from_user_email}</Text>
                    <Text style={s.invDetail}>{inv.access_type} · {inv.scope === 'both' ? 'Tasks & Expenses' : inv.scope}</Text>
                  </View>
                  <TouchableOpacity testID={`accept-inv-${inv.invitation_id}`} style={s.accBtn} onPress={() => respond(inv.invitation_id, 'accept')}><Ionicons name="checkmark" size={16} color="#FFF" /></TouchableOpacity>
                  <TouchableOpacity testID={`reject-inv-${inv.invitation_id}`} style={s.rejBtn} onPress={() => respond(inv.invitation_id, 'reject')}><Ionicons name="close" size={16} color="#FFF" /></TouchableOpacity>
                </View>
              ))}
            </>
          )}

          {connections.length > 0 && (
            <>
              <Text style={[s.sectionTitle, { marginTop: 24 }]}>Connections</Text>
              {connections.map((c, i) => (
                <View key={i} style={s.connRow}>
                  <View style={s.connAvatar}><Text style={s.connAvatarText}>{(c.name || '?')[0].toUpperCase()}</Text></View>
                  <View style={s.flex}>
                    <Text style={s.connName}>{c.name || c.email}</Text>
                    <Text style={s.connDetail}>{c.access_type} · {c.scope === 'both' ? 'Tasks & Expenses' : c.scope}</Text>
                  </View>
                </View>
              ))}
            </>
          )}

          {invitations.sent.length > 0 && (
            <>
              <Text style={[s.sectionTitle, { marginTop: 24 }]}>Sent Invitations</Text>
              {invitations.sent.map(inv => (
                <View key={inv.invitation_id} style={s.sentRow}>
                  <Text style={s.sentEmail}>{inv.to_email}</Text>
                  <View style={[s.badge, inv.status === 'accepted' ? s.badgeGreen : inv.status === 'rejected' ? s.badgeRed : s.badgeYellow]}>
                    <Text style={s.badgeText}>{inv.status}</Text>
                  </View>
                </View>
              ))}
            </>
          )}

          <TouchableOpacity testID="backup-button" style={s.backupBtn} onPress={() => router.push('/backup')}>
            <Ionicons name="cloud-upload-outline" size={18} color={C.text} /><Text style={s.backupBtnText}>Backup & Restore</Text>
            <View style={s.flex} /><Ionicons name="chevron-forward" size={18} color={C.muted} />
          </TouchableOpacity>

          <TouchableOpacity testID="logout-button" style={s.logoutBtn} onPress={logout}>
            <Ionicons name="log-out-outline" size={18} color={C.error} /><Text style={s.logoutText}>Logout</Text>
          </TouchableOpacity>
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  safe: { flex: 1, backgroundColor: C.bg }, flex: { flex: 1 }, center: { flex: 1, justifyContent: 'center', alignItems: 'center' },
  scroll: { padding: 20, paddingBottom: 40 },
  header: { alignItems: 'center', paddingVertical: 20 },
  avatar: { width: 60, height: 60, borderRadius: 30, backgroundColor: C.primary, alignItems: 'center', justifyContent: 'center', marginBottom: 10 },
  avatarText: { fontSize: 24, fontWeight: '800', color: C.text },
  userName: { fontSize: 20, fontWeight: '800', color: C.text },
  userEmail: { fontSize: 13, color: C.muted, fontWeight: '500', marginTop: 2 },
  sectionTitle: { fontSize: 14, fontWeight: '700', color: C.text, marginBottom: 8 },
  nameRow: { flexDirection: 'row', gap: 8 },
  nameInput: { flex: 1, fontSize: 14, color: C.text, backgroundColor: '#F5F5F5', borderRadius: 10, paddingHorizontal: 14, paddingVertical: 10, fontWeight: '500' },
  saveBtn: { width: 40, height: 40, borderRadius: 10, backgroundColor: C.text, alignItems: 'center', justifyContent: 'center' },
  textInput: { fontSize: 14, color: C.text, backgroundColor: '#F5F5F5', borderRadius: 10, paddingHorizontal: 14, paddingVertical: 10, fontWeight: '500', marginBottom: 10 },
  optRow: { flexDirection: 'row', alignItems: 'center', gap: 8, marginBottom: 8 },
  optLabel: { fontSize: 12, fontWeight: '600', color: C.muted, width: 50 },
  optBtn: { paddingHorizontal: 12, paddingVertical: 6, borderRadius: 8, backgroundColor: '#F0F0F0' },
  optBtnOn: { backgroundColor: C.primary },
  optBtnOnG: { backgroundColor: C.accent },
  optBtnText: { fontSize: 12, fontWeight: '600', color: C.muted },
  optBtnTextOn: { color: C.text },
  inviteBtn: { backgroundColor: C.text, borderRadius: 10, paddingVertical: 12, alignItems: 'center', marginTop: 4 },
  btnOff: { opacity: 0.6 },
  inviteBtnText: { fontSize: 14, fontWeight: '700', color: '#FFF' },
  groupPickWrap: { marginTop: 12, marginBottom: 4 },
  groupChipsRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 6, marginTop: 6 },
  groupChip: { flexDirection: 'row', alignItems: 'center', gap: 4, paddingHorizontal: 10, paddingVertical: 6, borderRadius: 14, backgroundColor: '#F0F0F0' },
  groupChipOn: { backgroundColor: '#FFB5E8' },
  groupChipText: { fontSize: 11, fontWeight: '600', color: C.muted },
  groupChipTextOn: { color: C.text },
  invRow: { flexDirection: 'row', alignItems: 'center', gap: 8, paddingVertical: 10, borderBottomWidth: 1, borderBottomColor: C.border },
  invName: { fontSize: 14, fontWeight: '600', color: C.text },
  invDetail: { fontSize: 12, color: C.muted, marginTop: 1, textTransform: 'capitalize' },
  accBtn: { width: 32, height: 32, borderRadius: 8, backgroundColor: C.accent, alignItems: 'center', justifyContent: 'center' },
  rejBtn: { width: 32, height: 32, borderRadius: 8, backgroundColor: C.error, alignItems: 'center', justifyContent: 'center' },
  connRow: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingVertical: 10, borderBottomWidth: 1, borderBottomColor: C.border },
  connAvatar: { width: 36, height: 36, borderRadius: 18, backgroundColor: C.primary, alignItems: 'center', justifyContent: 'center' },
  connAvatarText: { fontSize: 14, fontWeight: '700', color: C.text },
  connName: { fontSize: 14, fontWeight: '600', color: C.text },
  connDetail: { fontSize: 12, color: C.muted, marginTop: 1, textTransform: 'capitalize' },
  sentRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingVertical: 10, borderBottomWidth: 1, borderBottomColor: C.border },
  sentEmail: { fontSize: 14, fontWeight: '500', color: C.text, flex: 1 },
  badge: { paddingHorizontal: 10, paddingVertical: 3, borderRadius: 6 },
  badgeYellow: { backgroundColor: C.secondary },
  badgeGreen: { backgroundColor: C.accent },
  badgeRed: { backgroundColor: C.error },
  badgeText: { fontSize: 11, fontWeight: '700', color: C.text, textTransform: 'capitalize' },
  logoutBtn: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 6, paddingVertical: 14, borderRadius: 10, borderWidth: 1, borderColor: C.error, marginTop: 12 },
  backupBtn: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingVertical: 14, paddingHorizontal: 16, borderRadius: 10, backgroundColor: '#F5F5F5', marginTop: 24 },
  backupBtnText: { fontSize: 14, fontWeight: '600', color: C.text },
  logoutText: { fontSize: 14, fontWeight: '600', color: C.error },
});
