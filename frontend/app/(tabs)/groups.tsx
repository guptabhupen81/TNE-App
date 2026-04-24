import React, { useState, useEffect, useCallback } from 'react';
import {
  View, Text, TextInput, TouchableOpacity, StyleSheet, SafeAreaView, ScrollView,
  KeyboardAvoidingView, Platform, ActivityIndicator, Modal, Alert, AppState,
} from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { useAuth } from '../../context/AuthContext';
import { confirm } from '../../utils/confirm';

const C = { bg: '#FFFDF7', surface: '#FFF', primary: '#BDB2FF', secondary: '#F2C94C', accent: '#81F499', text: '#0A0A0A', muted: '#8A8A8A', border: '#E0E0E0', error: '#FF6B6B' };

interface Conn { user_id: string; name: string; email: string; scope: string; }
interface Member { user_id: string; name: string; email: string; accepted: boolean; joined_at: string | null; invited_at: string; }
interface Group {
  group_id: string; name: string; owner_id: string; owner_name: string;
  access_type: 'full' | 'view'; scope: 'tasks' | 'expenses' | 'both';
  members: Member[]; status: 'active' | 'inactive'; created_at: string;
}
type Access = 'full' | 'view'; type Scope = 'tasks' | 'expenses' | 'both';

export default function GroupsScreen() {
  const { user, apiFetch } = useAuth();
  const [loading, setLoading] = useState(true);
  const [owned, setOwned] = useState<Group[]>([]);
  const [joined, setJoined] = useState<Group[]>([]);
  const [pending, setPending] = useState<Group[]>([]);
  const [connections, setConnections] = useState<Conn[]>([]);

  // Create group modal
  const [showCreate, setShowCreate] = useState(false);
  const [newName, setNewName] = useState('');
  const [newAccess, setNewAccess] = useState<Access>('full');
  const [newScope, setNewScope] = useState<Scope>('both');
  const [newMembers, setNewMembers] = useState<Set<string>>(new Set());
  const [creating, setCreating] = useState(false);

  // Manage group modal (detail view)
  const [detailGroup, setDetailGroup] = useState<Group | null>(null);
  const [addingMember, setAddingMember] = useState(false);

  const fetchAll = useCallback(async () => {
    try {
      const [gRes, cRes] = await Promise.all([apiFetch('/groups'), apiFetch('/connections')]);
      if (gRes.ok) {
        const data = await gRes.json();
        setOwned(data.owned || []);
        setJoined(data.joined || []);
        setPending(data.pending || []);
      }
      if (cRes.ok) setConnections(await cRes.json());
    } catch { /* ignore */ }
    finally { setLoading(false); }
  }, [apiFetch]);

  useEffect(() => { fetchAll(); }, [fetchAll]);
  useEffect(() => {
    let iv = setInterval(fetchAll, 20000);
    const sub = AppState.addEventListener('change', s => { clearInterval(iv); if (s === 'active') { fetchAll(); iv = setInterval(fetchAll, 20000); } });
    return () => { clearInterval(iv); sub.remove(); };
  }, [fetchAll]);

  const resetCreate = () => { setNewName(''); setNewAccess('full'); setNewScope('both'); setNewMembers(new Set()); };

  const toggleMember = (uid: string) => setNewMembers(prev => { const n = new Set(prev); n.has(uid) ? n.delete(uid) : n.add(uid); return n; });

  const createGroup = async () => {
    if (!newName.trim()) { Alert.alert('Error', 'Group name required'); return; }
    setCreating(true);
    try {
      const res = await apiFetch('/groups', { method: 'POST', body: JSON.stringify({ name: newName.trim(), access_type: newAccess, scope: newScope, member_user_ids: Array.from(newMembers) }) });
      if (res.ok) {
        Alert.alert('Created', 'Group created. Members will receive invites.');
        setShowCreate(false); resetCreate(); fetchAll();
      } else { const e = await res.json(); Alert.alert('Error', e.detail || 'Failed'); }
    } catch { Alert.alert('Error', 'Failed'); }
    finally { setCreating(false); }
  };

  const accept = async (gid: string) => {
    const r = await apiFetch(`/groups/${gid}/accept`, { method: 'PUT' });
    if (r.ok) fetchAll();
  };
  const reject = async (gid: string) => {
    const r = await apiFetch(`/groups/${gid}/reject`, { method: 'PUT' });
    if (r.ok) fetchAll();
  };
  const leave = async (gid: string) => {
    confirm('Leave Group', 'You will lose access to tasks/expenses of this group.', [
      { text: 'Cancel', style: 'cancel' },
      { text: 'Leave', style: 'destructive', onPress: async () => {
        const r = await apiFetch(`/groups/${gid}/leave`, { method: 'PUT' });
        if (r.ok) { setDetailGroup(null); fetchAll(); }
      } },
    ]);
  };
  const discontinue = async (gid: string) => {
    confirm('Discontinue Group', 'Group will stop appearing in Assignee and Filters. Existing items stay visible to members.', [
      { text: 'Cancel', style: 'cancel' },
      { text: 'Discontinue', style: 'destructive', onPress: async () => {
        const r = await apiFetch(`/groups/${gid}/discontinue`, { method: 'PUT' });
        if (r.ok) { setDetailGroup(null); fetchAll(); }
      } },
    ]);
  };
  const removeMember = async (gid: string, uid: string) => {
    const r = await apiFetch(`/groups/${gid}/members/remove`, { method: 'PUT', body: JSON.stringify({ user_id: uid }) });
    if (r.ok) { const g = await r.json(); setDetailGroup(g); fetchAll(); }
  };
  const addMember = async (uid: string) => {
    if (!detailGroup) return;
    setAddingMember(true);
    try {
      const r = await apiFetch(`/groups/${detailGroup.group_id}/members/add`, { method: 'PUT', body: JSON.stringify({ user_id: uid }) });
      if (r.ok) { const g = await r.json(); setDetailGroup(g); fetchAll(); }
      else { const e = await r.json(); Alert.alert('Error', e.detail || 'Failed'); }
    } finally { setAddingMember(false); }
  };

  const scopeLabel = (s: string) => s === 'tasks' ? 'Tasks' : s === 'expenses' ? 'Expenses' : 'Tasks & Expenses';
  const accessLabel = (a: string) => a === 'full' ? 'Full Access' : 'View Only';
  const isOwner = (g: Group) => g.owner_id === user?.user_id;

  const GroupRow = ({ g, showStatus }: { g: Group; showStatus?: boolean }) => {
    const inactive = g.status === 'inactive';
    return (
      <TouchableOpacity testID={`group-${g.group_id}`} style={[st.groupRow, inactive && st.groupRowInactive]} onPress={() => setDetailGroup(g)} activeOpacity={0.7}>
        <View style={[st.groupIcon, { backgroundColor: isOwner(g) ? C.primary : C.accent }]}>
          <Ionicons name={isOwner(g) ? 'ribbon' : 'people'} size={16} color={C.text} />
        </View>
        <View style={st.groupInfo}>
          <View style={st.groupNameRow}>
            <Text style={[st.groupName, inactive && st.groupNameInactive]} numberOfLines={1}>{g.name}</Text>
            {inactive && <View style={st.inactiveBadge}><Text style={st.inactiveBadgeText}>Inactive</Text></View>}
          </View>
          <Text style={st.groupMeta}>{accessLabel(g.access_type)} · {scopeLabel(g.scope)} · {g.members.length} member{g.members.length !== 1 ? 's' : ''}</Text>
        </View>
        <Ionicons name="chevron-forward" size={18} color={C.muted} />
      </TouchableOpacity>
    );
  };

  if (loading) return <SafeAreaView style={st.safe}><View style={st.center}><ActivityIndicator size="large" color={C.primary} /></View></SafeAreaView>;

  const activeOwned = owned.filter(g => g.status === 'active');
  const inactiveOwned = owned.filter(g => g.status === 'inactive');
  const inactiveJoined = joined.filter(g => g.status === 'inactive');
  const activeJoined = joined.filter(g => g.status === 'active');

  return (
    <SafeAreaView style={st.safe}>
      <View style={st.header}>
        <Text style={st.title}>Groups</Text>
        <TouchableOpacity testID="create-group-btn" style={st.createBtn} onPress={() => setShowCreate(true)}>
          <Ionicons name="add" size={18} color="#FFF" /><Text style={st.createBtnText}>New</Text>
        </TouchableOpacity>
      </View>
      <ScrollView contentContainerStyle={st.scroll}>
        {/* Pending invites */}
        {pending.length > 0 && (
          <View style={st.section}>
            <Text style={st.sectionTitle}>Pending Invites ({pending.length})</Text>
            {pending.map(g => (
              <View key={g.group_id} style={st.pendingRow}>
                <View style={st.flex1}>
                  <Text style={st.pendingName}>{g.name}</Text>
                  <Text style={st.pendingMeta}>From {g.owner_name} · {accessLabel(g.access_type)} · {scopeLabel(g.scope)}</Text>
                </View>
                <TouchableOpacity testID={`accept-group-${g.group_id}`} style={st.accBtn} onPress={() => accept(g.group_id)}><Ionicons name="checkmark" size={16} color="#FFF" /></TouchableOpacity>
                <TouchableOpacity testID={`reject-group-${g.group_id}`} style={st.rejBtn} onPress={() => reject(g.group_id)}><Ionicons name="close" size={16} color="#FFF" /></TouchableOpacity>
              </View>
            ))}
          </View>
        )}

        {/* Owned active */}
        <Text style={st.sectionTitle}>My Groups</Text>
        {activeOwned.length === 0 ? <Text style={st.emptyHint}>You haven&apos;t created any groups yet.</Text> :
          activeOwned.map(g => <GroupRow key={g.group_id} g={g} />)}

        {/* Joined active */}
        {activeJoined.length > 0 && (
          <>
            <Text style={[st.sectionTitle, { marginTop: 20 }]}>Joined Groups</Text>
            {activeJoined.map(g => <GroupRow key={g.group_id} g={g} />)}
          </>
        )}

        {/* Inactive */}
        {(inactiveOwned.length > 0 || inactiveJoined.length > 0) && (
          <>
            <Text style={[st.sectionTitle, { marginTop: 20 }]}>Inactive Groups</Text>
            {inactiveOwned.map(g => <GroupRow key={g.group_id} g={g} />)}
            {inactiveJoined.map(g => <GroupRow key={g.group_id} g={g} />)}
          </>
        )}
      </ScrollView>

      {/* Create Group Modal */}
      <Modal visible={showCreate} transparent animationType="slide" onRequestClose={() => setShowCreate(false)}>
        <KeyboardAvoidingView style={st.modalOverlay} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
          <View style={st.modalSheet}>
            <View style={st.modalHandle} />
            <Text style={st.modalTitle}>Create Group</Text>
            <ScrollView style={st.modalScroll} keyboardShouldPersistTaps="handled">
              <Text style={st.label}>Name</Text>
              <TextInput testID="group-name-input" style={st.textInput} placeholder="e.g., Family, Office" placeholderTextColor={C.muted} value={newName} onChangeText={setNewName} autoFocus />

              <Text style={st.label}>Access</Text>
              <View style={st.optRow}>
                {(['full','view'] as Access[]).map(a => (
                  <TouchableOpacity key={a} testID={`group-access-${a}`} style={[st.optBtn, newAccess === a && st.optBtnOn]} onPress={() => setNewAccess(a)}>
                    <Text style={[st.optText, newAccess === a && st.optTextOn]}>{a === 'full' ? 'Full' : 'View'}</Text>
                  </TouchableOpacity>
                ))}
              </View>

              <Text style={st.label}>Scope</Text>
              <View style={st.optRow}>
                {(['tasks','expenses','both'] as Scope[]).map(s => (
                  <TouchableOpacity key={s} testID={`group-scope-${s}`} style={[st.optBtn, newScope === s && st.optBtnOnG]} onPress={() => setNewScope(s)}>
                    <Text style={[st.optText, newScope === s && st.optTextOn]}>{s === 'both' ? 'Both' : s === 'tasks' ? 'Tasks' : 'Expenses'}</Text>
                  </TouchableOpacity>
                ))}
              </View>

              <Text style={st.label}>Members (from Invitees)</Text>
              {connections.length === 0 ? (
                <Text style={st.emptyHint}>No invitees yet. Invite someone from Profile first.</Text>
              ) : connections.map(c => (
                <TouchableOpacity key={c.user_id} testID={`member-pick-${c.user_id}`} style={[st.pickRow, newMembers.has(c.user_id) && st.pickRowOn]} onPress={() => toggleMember(c.user_id)}>
                  <View style={[st.pickCheck, newMembers.has(c.user_id) && st.pickCheckOn]}>
                    {newMembers.has(c.user_id) && <Ionicons name="checkmark" size={12} color="#FFF" />}
                  </View>
                  <View style={st.flex1}>
                    <Text style={st.pickName}>{c.name || c.email}</Text>
                    <Text style={st.pickEmail}>{c.email}</Text>
                  </View>
                </TouchableOpacity>
              ))}
            </ScrollView>
            <View style={st.modalActions}>
              <TouchableOpacity testID="create-cancel" style={st.cancelBtn} onPress={() => { setShowCreate(false); resetCreate(); }}>
                <Text style={st.cancelBtnText}>Cancel</Text>
              </TouchableOpacity>
              <TouchableOpacity testID="create-confirm" style={[st.confirmBtn, creating && st.btnOff]} onPress={createGroup} disabled={creating}>
                {creating ? <ActivityIndicator size="small" color="#FFF" /> : <Text style={st.confirmBtnText}>Create</Text>}
              </TouchableOpacity>
            </View>
          </View>
        </KeyboardAvoidingView>
      </Modal>

      {/* Detail Modal */}
      <Modal visible={detailGroup !== null} transparent animationType="slide" onRequestClose={() => setDetailGroup(null)}>
        {detailGroup && (() => {
          const g = detailGroup;
          const iAmOwner = isOwner(g);
          const inactive = g.status === 'inactive';
          const notMembers = connections.filter(c => !g.members.some(m => m.user_id === c.user_id));
          return (
            <View style={st.modalOverlay}>
              <View style={st.modalSheet}>
                <View style={st.modalHandle} />
                <View style={st.detailHeader}>
                  <View style={st.flex1}>
                    <Text style={st.modalTitle}>{g.name}</Text>
                    <Text style={st.detailSub}>{iAmOwner ? 'Owner' : `By ${g.owner_name}`} · {accessLabel(g.access_type)} · {scopeLabel(g.scope)}{inactive ? ' · INACTIVE' : ''}</Text>
                  </View>
                  <TouchableOpacity testID="detail-close" onPress={() => setDetailGroup(null)} style={st.closeBtn}><Ionicons name="close" size={22} color={C.text} /></TouchableOpacity>
                </View>
                <ScrollView style={st.modalScroll}>
                  <Text style={st.label}>Members ({g.members.length})</Text>
                  {g.members.length === 0 ? <Text style={st.emptyHint}>No members yet.</Text> : g.members.map(m => (
                    <View key={m.user_id} style={st.memberRow}>
                      <View style={st.memberAvatar}><Text style={st.memberAvatarText}>{(m.name || m.email || '?')[0].toUpperCase()}</Text></View>
                      <View style={st.flex1}>
                        <Text style={st.memberName}>{m.name || m.email}</Text>
                        <Text style={st.memberStatus}>{m.accepted ? 'Accepted' : 'Pending'}</Text>
                      </View>
                      {iAmOwner && !inactive && (
                        <TouchableOpacity testID={`remove-member-${m.user_id}`} onPress={() => removeMember(g.group_id, m.user_id)} style={st.removeBtn}>
                          <Ionicons name="trash-outline" size={16} color={C.error} />
                        </TouchableOpacity>
                      )}
                    </View>
                  ))}

                  {iAmOwner && !inactive && notMembers.length > 0 && (
                    <>
                      <Text style={[st.label, { marginTop: 16 }]}>Add Members</Text>
                      {notMembers.map(c => (
                        <TouchableOpacity key={c.user_id} testID={`add-member-${c.user_id}`} style={st.addRow} onPress={() => addMember(c.user_id)} disabled={addingMember}>
                          <Ionicons name="person-add-outline" size={16} color={C.text} />
                          <Text style={st.addText}>{c.name || c.email}</Text>
                        </TouchableOpacity>
                      ))}
                    </>
                  )}
                </ScrollView>
                <View style={st.detailActions}>
                  {iAmOwner && !inactive && (
                    <TouchableOpacity testID="discontinue-btn" style={st.dangerBtn} onPress={() => discontinue(g.group_id)}>
                      <Ionicons name="close-circle-outline" size={16} color="#FFF" />
                      <Text style={st.dangerBtnText}>Discontinue Group</Text>
                    </TouchableOpacity>
                  )}
                  {!iAmOwner && !inactive && (
                    <TouchableOpacity testID="leave-btn" style={st.dangerBtn} onPress={() => leave(g.group_id)}>
                      <Ionicons name="exit-outline" size={16} color="#FFF" />
                      <Text style={st.dangerBtnText}>Leave Group</Text>
                    </TouchableOpacity>
                  )}
                </View>
              </View>
            </View>
          );
        })()}
      </Modal>
    </SafeAreaView>
  );
}

const st = StyleSheet.create({
  safe: { flex: 1, backgroundColor: C.bg },
  center: { flex: 1, justifyContent: 'center', alignItems: 'center' },
  flex1: { flex: 1 },
  header: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', paddingHorizontal: 20, paddingTop: 14, paddingBottom: 6 },
  title: { fontSize: 24, fontWeight: '800', color: C.text },
  createBtn: { flexDirection: 'row', alignItems: 'center', gap: 4, backgroundColor: C.text, paddingHorizontal: 12, paddingVertical: 7, borderRadius: 8 },
  createBtnText: { fontSize: 12, fontWeight: '700', color: '#FFF' },
  scroll: { padding: 20, paddingBottom: 40 },
  section: { marginBottom: 16 },
  sectionTitle: { fontSize: 14, fontWeight: '700', color: C.text, marginBottom: 8 },
  emptyHint: { fontSize: 12, color: C.muted, marginBottom: 10, paddingVertical: 4 },
  pendingRow: { flexDirection: 'row', alignItems: 'center', gap: 8, paddingVertical: 10, borderBottomWidth: 1, borderBottomColor: C.border },
  pendingName: { fontSize: 14, fontWeight: '700', color: C.text },
  pendingMeta: { fontSize: 11, color: C.muted, marginTop: 2 },
  accBtn: { width: 32, height: 32, borderRadius: 8, backgroundColor: C.accent, alignItems: 'center', justifyContent: 'center' },
  rejBtn: { width: 32, height: 32, borderRadius: 8, backgroundColor: C.error, alignItems: 'center', justifyContent: 'center' },
  groupRow: { flexDirection: 'row', alignItems: 'center', gap: 12, paddingVertical: 12, paddingHorizontal: 12, borderRadius: 12, backgroundColor: C.surface, marginBottom: 8, borderWidth: 1, borderColor: C.border },
  groupRowInactive: { opacity: 0.6 },
  groupIcon: { width: 36, height: 36, borderRadius: 8, alignItems: 'center', justifyContent: 'center' },
  groupInfo: { flex: 1 },
  groupNameRow: { flexDirection: 'row', alignItems: 'center', gap: 6 },
  groupName: { fontSize: 14, fontWeight: '700', color: C.text, flex: 1 },
  groupNameInactive: { textDecorationLine: 'line-through' },
  inactiveBadge: { backgroundColor: '#E0E0E0', paddingHorizontal: 6, paddingVertical: 1, borderRadius: 4 },
  inactiveBadgeText: { fontSize: 9, fontWeight: '700', color: C.muted, textTransform: 'uppercase' },
  groupMeta: { fontSize: 11, color: C.muted, marginTop: 2 },
  modalOverlay: { flex: 1, justifyContent: 'flex-end', backgroundColor: 'rgba(0,0,0,0.4)' },
  modalSheet: { backgroundColor: C.surface, borderTopLeftRadius: 20, borderTopRightRadius: 20, padding: 20, paddingBottom: 24, maxHeight: '90%' },
  modalHandle: { width: 36, height: 4, borderRadius: 2, backgroundColor: '#DDD', alignSelf: 'center', marginBottom: 12 },
  modalTitle: { fontSize: 18, fontWeight: '800', color: C.text, marginBottom: 6 },
  modalScroll: { maxHeight: 420 },
  label: { fontSize: 12, fontWeight: '700', color: C.muted, marginTop: 12, marginBottom: 6 },
  textInput: { fontSize: 14, color: C.text, backgroundColor: '#F5F5F5', borderRadius: 10, paddingHorizontal: 14, paddingVertical: 10, fontWeight: '500' },
  optRow: { flexDirection: 'row', gap: 8 },
  optBtn: { paddingHorizontal: 14, paddingVertical: 8, borderRadius: 8, backgroundColor: '#F0F0F0' },
  optBtnOn: { backgroundColor: C.primary },
  optBtnOnG: { backgroundColor: C.accent },
  optText: { fontSize: 12, fontWeight: '600', color: C.muted },
  optTextOn: { color: C.text },
  pickRow: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingVertical: 10, borderBottomWidth: 1, borderBottomColor: C.border },
  pickRowOn: { backgroundColor: '#F0EEFF' },
  pickCheck: { width: 20, height: 20, borderRadius: 4, borderWidth: 1.5, borderColor: '#CCC', alignItems: 'center', justifyContent: 'center' },
  pickCheckOn: { backgroundColor: C.primary, borderColor: C.primary },
  pickName: { fontSize: 14, fontWeight: '600', color: C.text },
  pickEmail: { fontSize: 11, color: C.muted, marginTop: 1 },
  modalActions: { flexDirection: 'row', gap: 8, marginTop: 12 },
  cancelBtn: { flex: 1, paddingVertical: 12, borderRadius: 10, borderWidth: 1, borderColor: C.border, alignItems: 'center' },
  cancelBtnText: { fontSize: 14, fontWeight: '700', color: C.text },
  confirmBtn: { flex: 1, paddingVertical: 12, borderRadius: 10, backgroundColor: C.text, alignItems: 'center' },
  confirmBtnText: { fontSize: 14, fontWeight: '700', color: '#FFF' },
  btnOff: { opacity: 0.5 },
  detailHeader: { flexDirection: 'row', alignItems: 'flex-start', gap: 8, marginBottom: 4 },
  detailSub: { fontSize: 12, color: C.muted, marginTop: 2 },
  closeBtn: { padding: 4 },
  memberRow: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingVertical: 10, borderBottomWidth: 1, borderBottomColor: C.border },
  memberAvatar: { width: 32, height: 32, borderRadius: 16, backgroundColor: C.primary, alignItems: 'center', justifyContent: 'center' },
  memberAvatarText: { fontSize: 12, fontWeight: '700', color: C.text },
  memberName: { fontSize: 14, fontWeight: '600', color: C.text },
  memberStatus: { fontSize: 11, color: C.muted, marginTop: 1 },
  removeBtn: { padding: 6 },
  addRow: { flexDirection: 'row', alignItems: 'center', gap: 10, paddingVertical: 10, paddingHorizontal: 8, backgroundColor: '#F5F5F5', borderRadius: 8, marginBottom: 6 },
  addText: { fontSize: 13, fontWeight: '600', color: C.text },
  detailActions: { marginTop: 12 },
  dangerBtn: { flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 6, paddingVertical: 12, borderRadius: 10, backgroundColor: C.error },
  dangerBtnText: { fontSize: 14, fontWeight: '700', color: '#FFF' },
});
