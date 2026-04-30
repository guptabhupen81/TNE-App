import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  View, Text, TextInput, TouchableOpacity, FlatList, StyleSheet,
  KeyboardAvoidingView, Platform, ActivityIndicator, SafeAreaView, Modal,
  AppState,
} from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { Ionicons } from '@expo/vector-icons';
import { useAuth } from '../../context/AuthContext';
import { Gesture, GestureDetector } from 'react-native-gesture-handler';
import { useOnline } from '../../utils/useOnline';
import { cacheGet, cacheSet } from '../../utils/cache';
import { enqueue, drainQueue, queueLength } from '../../utils/offlineQueue';
import ItemActionsSheet from '../../components/ItemActionsSheet';

const C = { bg: '#FFFDF7', surface: '#FFF', primary: '#BDB2FF', secondary: '#F2C94C', accent: '#81F499', text: '#0A0A0A', muted: '#8A8A8A', border: '#E0E0E0' };
const AC = { self: '#BDB2FF', other: '#81F499', group: '#FFB5E8' };
const MO = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
const fmtD = (d: string) => { const t = new Date(d); return `${String(t.getDate()).padStart(2,'0')}-${MO[t.getMonth()]}`; };
const gc = (a: string) => a === 'self' ? AC.self : a.startsWith('group:') ? AC.group : AC.other;

interface Expense { expense_id: string; amount: number; purpose: string; text: string; status: string; created_by: string; created_by_name: string; assigned_to: string; assigned_to_name: string; created_at: string; updated_at: string | null; }
interface Conn { user_id: string; name: string; email: string; scope: string; }
interface Group { group_id: string; name: string; scope: string; access_type: string; is_owner: boolean; }
type Tab = 'pending' | 'updated';

export default function ExpensesScreen() {
  const { user, apiFetch } = useAuth();
  const [cache, setCache] = useState<Record<string, Expense[] | null>>({ pending: null, updated: null });
  const [tab, setTab] = useState<Tab>('pending');
  const [sortOrder, setSortOrder] = useState<'desc'|'asc'>('desc');

  useEffect(() => { AsyncStorage.getItem('exp_sort').then(v => { if (v === 'asc' || v === 'desc') setSortOrder(v); }); }, []);
  const changeSortOrder = () => { const next = sortOrder === 'asc' ? 'desc' : 'asc'; setSortOrder(next); AsyncStorage.setItem('exp_sort', next); };

  const [searchQuery, setSearchQuery] = useState('');
  const [filterBy, setFilterBy] = useState('all');
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [inputText, setInputText] = useState('');
  const [assignedTo, setAssignedTo] = useState('self');
  const [connections, setConnections] = useState<Conn[]>([]);
  const [groups, setGroups] = useState<Group[]>([]);
  const [showAssign, setShowAssign] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [actionsItem, setActionsItem] = useState<Expense | null>(null);
  const fetchRef = useRef<() => void>(() => {});
  const tabRef = useRef<Tab>('pending');

  useEffect(() => { AsyncStorage.getItem('exp_assignedTo').then(v => { if (v) setAssignedTo(v); }); }, []);
  const setAndPersistAssign = (v: string) => { setAssignedTo(v); AsyncStorage.setItem('exp_assignedTo', v); };

  const fetchForTab = useCallback(async (t: Tab, opts?: { refresh?: boolean }) => {
    if (opts?.refresh) setRefreshing(true);
    const ckey = `expenses_${t}`;
    try {
      let params = searchQuery ? `search=${encodeURIComponent(searchQuery)}` : `status=${t}&sort=${sortOrder}`;
      if (filterBy && filterBy !== 'all') params += `&filter=${encodeURIComponent(filterBy)}`;
      const res = await apiFetch(`/expenses?${params}`);
      if (res.ok) {
        const data = await res.json();
        setCache(prev => ({ ...prev, [t]: data }));
        if (!searchQuery && (!filterBy || filterBy === 'all')) await cacheSet(ckey, data);
      } else { throw new Error('non-ok'); }
    } catch {
      const cached = await cacheGet<Expense[]>(ckey);
      setCache(prev => ({ ...prev, [t]: prev[t] ?? cached ?? [] }));
    }
    finally { setRefreshing(false); }
  }, [sortOrder, searchQuery, filterBy, apiFetch]);

  const fetchBoth = useCallback(async () => { await Promise.all([fetchForTab('pending'), fetchForTab('updated')]); }, [fetchForTab]);

  const drainAndRefresh = useCallback(async () => {
    if (!online) return;
    const len = await queueLength();
    if (len === 0) { setPendingSync(0); return; }
    const r = await drainQueue(apiFetch);
    setPendingSync(await queueLength());
    if (r.synced > 0) fetchBoth();
  }, [online, apiFetch, fetchBoth]);

  useEffect(() => { drainAndRefresh(); }, [drainAndRefresh]);
  useEffect(() => { queueLength().then(setPendingSync); }, [cache.pending, cache.updated]);

  const fetchConnections = useCallback(async () => {
    try {
      const [cRes, gRes] = await Promise.all([apiFetch('/connections'), apiFetch('/groups/active')]);
      if (cRes.ok) setConnections((await cRes.json()).filter((c: Conn) => c.scope === 'expense' || c.scope === 'both'));
      if (gRes.ok) setGroups((await gRes.json()).filter((g: Group) => g.scope === 'expenses' || g.scope === 'both'));
    } catch { /* ignore */ }
  }, [apiFetch]);

  useEffect(() => { fetchRef.current = fetchBoth; }, [fetchBoth]);
  useEffect(() => { fetchBoth(); }, [fetchBoth]);
  useEffect(() => { fetchConnections(); }, [fetchConnections]);
  useEffect(() => { tabRef.current = tab; }, [tab]);

  useEffect(() => {
    let iv = setInterval(() => fetchRef.current(), 15000);
    const sub = AppState.addEventListener('change', s => { clearInterval(iv); if (s === 'active') iv = setInterval(() => fetchRef.current(), 15000); });
    return () => { clearInterval(iv); sub.remove(); };
  }, []);

  const switchTab = useCallback((t: Tab) => { if (t !== tabRef.current) { setTab(t); setSelectedIds(new Set()); } }, []);

  const swipeGesture = Gesture.Pan()
    .activeOffsetX([-30, 30])
    .failOffsetY([-15, 15])
    .onEnd((e) => {
      if (e.translationX < -80 && Math.abs(e.translationX) > Math.abs(e.translationY)) switchTab('updated');
      else if (e.translationX > 80 && Math.abs(e.translationX) > Math.abs(e.translationY)) switchTab('pending');
    })
    .runOnJS(true);

  const createExpense = async () => {
    const t = inputText.trim(); if (!t) return;
    // Parse amount/purpose locally for optimistic display (server does the real parsing)
    const m = t.match(/^([\d.,]+)\s*(.*)$/);
    const amount = m ? parseFloat(m[1].replace(/,/g, '')) || 0 : 0;
    const purpose = m ? m[2] : t;
    const tmpId = `tmp_${Date.now()}_${Math.random().toString(36).slice(2,5)}`;
    const optimistic: Expense = {
      expense_id: tmpId, amount, purpose, text: t, status: 'pending',
      created_by: user?.user_id || '', created_by_name: user?.short_name || user?.name || '',
      assigned_to: assignedTo, assigned_to_name: getLabel(),
      created_at: new Date().toISOString(), updated_at: null, _pending: true,
    };
    setCache(prev => ({ ...prev, pending: [optimistic, ...(prev.pending || [])] }));
    setInputText('');
    if (online) {
      try {
        const res = await apiFetch('/expenses', { method: 'POST', body: JSON.stringify({ text: t, assigned_to: assignedTo }) });
        if (res.ok) { fetchBoth(); return; }
        const err = await res.json(); alert(err.detail || 'Failed'); return;
      } catch { /* fall through */ }
    }
    await enqueue({ kind: 'expense_create', endpoint: '/expenses', method: 'POST', body: { text: t, assigned_to: assignedTo }, optimisticId: tmpId });
    setPendingSync(await queueLength());
  };

  const markUpdated = async () => {
    if (selectedIds.size === 0) return;
    const ids = Array.from(selectedIds);
    setCache(prev => ({ ...prev, pending: (prev.pending || []).filter(e => !ids.includes(e.expense_id)) }));
    setSelectedIds(new Set());
    if (online) {
      try { const res = await apiFetch('/expenses/toggle', { method: 'PUT', body: JSON.stringify({ expense_ids: ids }) }); if (res.ok) { fetchBoth(); return; } } catch { /* fall through */ }
    }
    for (const id of ids) {
      if (id.startsWith('tmp_')) continue;
      await enqueue({ kind: 'expense_toggle', endpoint: '/expenses/toggle', method: 'PUT', body: { expense_ids: [id] } });
    }
    setPendingSync(await queueLength());
  };

  const toggleSelected = (id: string) => setSelectedIds(prev => { const n = new Set(prev); n.has(id) ? n.delete(id) : n.add(id); return n; });
  const getLabel = () => {
    if (assignedTo === 'self') return 'Self';
    if (assignedTo.startsWith('group:')) return groups.find(g => `group:${g.group_id}` === assignedTo)?.name || 'Group';
    return connections.find(c => c.user_id === assignedTo)?.name || 'Self';
  };
  const toggleFilter = (id: string) => setFilterBy(prev => prev === id ? 'all' : id);

  const expenses = cache[tab];
  const isLoading = expenses === null;
  const filterItems = [
    { id: 'self', label: 'Self', c: AC.self },
    ...connections.map(c => ({ id: c.user_id, label: c.name || c.email, c: AC.other })),
    ...groups.map(g => ({ id: `group:${g.group_id}`, label: g.name, c: AC.group })),
  ];

  const handleAction = async (op: 'move' | 'copy', target: string) => {
    if (!actionsItem) return;
    const id = actionsItem.expense_id;
    setActionsItem(null);
    try {
      const path = op === 'move' ? `/expenses/${id}/move` : `/expenses/${id}/copy`;
      const method = op === 'move' ? 'PUT' : 'POST';
      const r = await apiFetch(path, { method, body: JSON.stringify({ assigned_to: target }) });
      if (r.ok) fetchBoth();
      else { const e = await r.json(); alert(e.detail || 'Failed'); }
    } catch { alert('Failed'); }
  };

  const renderExpense = ({ item }: { item: Expense }) => {
    const sel = selectedIds.has(item.expense_id);
    const date = tab === 'updated' && item.updated_at ? fmtD(item.updated_at) : fmtD(item.created_at);
    const isOwner = item.created_by === user?.user_id;
    return (
      <TouchableOpacity
        testID={`expense-item-${item.expense_id}`}
        style={[st.row, sel && st.rowSel]}
        onPress={() => tab === 'pending' && toggleSelected(item.expense_id)}
        onLongPress={() => { if (isOwner && !item.expense_id.startsWith('tmp_')) setActionsItem(item); }}
        delayLongPress={400}
        activeOpacity={0.6}
      >
        {tab === 'pending' ? (
          <View testID={`expense-checkbox-${item.expense_id}`} style={[st.chk, sel && st.chkOn]}>{sel && <Ionicons name="checkmark" size={12} color="#FFF" />}</View>
        ) : (
          <View style={[st.chk, st.chkDone]}><Ionicons name="checkmark" size={12} color="#FFF" /></View>
        )}
        <View style={[st.dot, { backgroundColor: gc(item.assigned_to) }]} />
        <Text style={st.purposeText} numberOfLines={2}>{item.purpose}</Text>
        <Text style={st.amountText}>{item.amount}</Text>
        {item._pending ? <Ionicons name="cloud-upload-outline" size={14} color={C.muted} style={{ marginRight: 4 }} /> : null}
        <Text style={st.rowDate}>{date}</Text>
      </TouchableOpacity>
    );
  };

  return (
    <SafeAreaView style={st.safe}>
      <KeyboardAvoidingView style={st.flex} behavior={Platform.OS === 'ios' ? 'padding' : 'height'}>
        {(!online || pendingSync > 0) && (
          <View testID="offline-banner-exp" style={[st.banner, !online ? st.bannerOff : st.bannerSync]}>
            <Ionicons name={online ? 'cloud-upload-outline' : 'cloud-offline-outline'} size={14} color={C.text} />
            <Text style={st.bannerText}>{online ? `${pendingSync} pending sync…` : `Offline${pendingSync > 0 ? ` · ${pendingSync} pending` : ''}`}</Text>
          </View>
        )}
        <View style={st.header}>
          <Text style={st.title}>Expenses</Text>
          <TouchableOpacity testID="expense-sort-button" onPress={changeSortOrder} style={st.sortBtn}>
            <Ionicons name={sortOrder === 'asc' ? 'arrow-up' : 'arrow-down'} size={16} color={C.text} />
            <Text style={st.sortText}>{sortOrder === 'asc' ? 'Oldest' : 'Newest'}</Text>
          </TouchableOpacity>
        </View>
        <View style={st.searchWrap}>
          <Ionicons name="search" size={16} color={C.muted} />
          <TextInput testID="expense-search-input" style={st.searchInput} placeholder="Search expenses..." placeholderTextColor={C.muted} value={searchQuery} onChangeText={setSearchQuery} />
          {searchQuery ? <TouchableOpacity testID="expense-search-clear" onPress={() => setSearchQuery('')}><Ionicons name="close-circle" size={18} color={C.muted} /></TouchableOpacity> : null}
        </View>
        <View style={st.legend}>
          {filterItems.map(f => (
            <TouchableOpacity key={f.id} testID={`expense-filter-${f.id}`} style={[st.legendItem, filterBy === f.id && st.legendItemOn]} onPress={() => toggleFilter(f.id)}>
              <View style={[st.legendDot, { backgroundColor: f.c }]} />
              <Text style={[st.legendLabel, filterBy === f.id && st.legendLabelOn]}>{f.label}</Text>
            </TouchableOpacity>
          ))}
          {filterBy !== 'all' && (
            <TouchableOpacity testID="expense-filter-clear" onPress={() => setFilterBy('all')} style={st.clearFilter}>
              <Ionicons name="close" size={14} color={C.muted} />
            </TouchableOpacity>
          )}
        </View>
        <View style={st.tabRow}>
          {(['pending','updated'] as Tab[]).map(t => {
            const count = t === 'pending' && cache.pending ? cache.pending.length : 0;
            return (
              <TouchableOpacity key={t} testID={`expense-tab-${t}`} style={[st.tabBtn, tab === t && (t === 'pending' ? st.tabOn : st.tabOnG)]} onPress={() => switchTab(t)}>
                <Text style={[st.tabText, tab === t && st.tabTextOn]}>{t === 'pending' ? `Pending${count > 0 ? ` (${count})` : ''}` : 'Updated'}</Text>
              </TouchableOpacity>
            );
          })}
        </View>
        {isLoading ? (
          <View style={st.center}><ActivityIndicator size="small" color={C.accent} /><Text style={st.loadingText}>Loading...</Text></View>
        ) : (
          <GestureDetector gesture={swipeGesture}>
            <View style={st.flex}>
              <FlatList testID="expense-list" data={expenses} keyExtractor={i => i.expense_id} renderItem={renderExpense} contentContainerStyle={st.listContent} refreshing={refreshing} onRefresh={() => fetchForTab(tab, { refresh: true })} ItemSeparatorComponent={() => <View style={st.sep} />}
                ListEmptyComponent={<View style={st.emptyWrap}><Ionicons name="receipt-outline" size={40} color={C.muted} /><Text style={st.emptyText}>{searchQuery ? 'No matches' : tab === 'pending' ? 'No pending expenses' : 'No updated expenses'}</Text></View>}
              />
            </View>
          </GestureDetector>
        )}
        {selectedIds.size > 0 && (
          <TouchableOpacity testID="mark-updated-button" style={st.actionBtn} onPress={markUpdated} activeOpacity={0.8}>
            <Ionicons name="checkmark-done" size={18} color="#FFF" /><Text style={st.actionBtnText}>Mark Updated ({selectedIds.size})</Text>
          </TouchableOpacity>
        )}
        {tab === 'pending' && (
          <View style={st.inputBar}>
            <TouchableOpacity testID="expense-assign-button" style={st.assignBtn} onPress={() => setShowAssign(true)}>
              <View style={[st.assignDot, { backgroundColor: gc(assignedTo) }]} />
              <Text style={st.assignLabel} numberOfLines={1}>{getLabel()}</Text>
              <Ionicons name="chevron-down" size={12} color={C.muted} />
            </TouchableOpacity>
            <TextInput testID="expense-input" style={st.expInput} placeholder="250 food" placeholderTextColor={C.muted} value={inputText} onChangeText={setInputText} onSubmitEditing={createExpense} returnKeyType="send" />
            <TouchableOpacity testID="expense-send-button" style={st.sendBtn} onPress={createExpense}><Ionicons name="arrow-up" size={18} color="#FFF" /></TouchableOpacity>
          </View>
        )}
        <Modal visible={showAssign} transparent animationType="slide">
          <TouchableOpacity style={st.modalOverlay} onPress={() => setShowAssign(false)} activeOpacity={1}>
            <View style={st.modalSheet}><View style={st.modalHandle} /><Text style={st.modalTitle}>Expense For</Text>
              {[
                {id:'self',label:'Self'},
                ...connections.map(c=>({id:c.user_id,label:c.name||c.email})),
                ...groups.map(g=>({id:`group:${g.group_id}`,label:`${g.name} (group)`})),
              ].map(o=>(
                <TouchableOpacity key={o.id} testID={`expense-assign-option-${o.id}`} style={[st.modalOpt, assignedTo===o.id && st.modalOptOn]} onPress={()=>{setAndPersistAssign(o.id);setShowAssign(false);}}>
                  <View style={st.modalOptLeft}><View style={[st.legendDot,{backgroundColor:gc(o.id)}]} /><Text style={st.modalOptText}>{o.label}</Text></View>
                  {assignedTo===o.id && <Ionicons name="checkmark" size={18} color={C.text} />}
                </TouchableOpacity>
              ))}
            </View>
          </TouchableOpacity>
        </Modal>
        <ItemActionsSheet
          visible={actionsItem !== null}
          onClose={() => setActionsItem(null)}
          mode="select"
          groups={groups}
          currentAssignedTo={actionsItem?.assigned_to}
          onAction={handleAction}
          kind="expense"
        />
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const st = StyleSheet.create({
  safe:{flex:1,backgroundColor:C.bg}, flex:{flex:1},
  banner: { flexDirection: 'row', alignItems: 'center', gap: 6, paddingHorizontal: 14, paddingVertical: 6 },
  bannerOff: { backgroundColor: '#FFE0E0' },
  bannerSync: { backgroundColor: '#FFF8DB' },
  bannerText: { fontSize: 11, fontWeight: '700', color: C.text },
  header:{flexDirection:'row',justifyContent:'space-between',alignItems:'center',paddingHorizontal:20,paddingTop:14,paddingBottom:6},
  title:{fontSize:24,fontWeight:'800',color:C.text},
  sortBtn:{flexDirection:'row',alignItems:'center',gap:4,paddingHorizontal:10,paddingVertical:6,borderRadius:8,backgroundColor:'#F0F0F0'},
  sortText:{fontSize:12,fontWeight:'600',color:C.text},
  searchWrap:{flexDirection:'row',alignItems:'center',marginHorizontal:20,marginBottom:6,backgroundColor:'#F5F5F5',borderRadius:10,paddingHorizontal:12,gap:8},
  searchInput:{flex:1,fontSize:14,color:C.text,paddingVertical:9,fontWeight:'500'},
  legend:{flexDirection:'row',paddingHorizontal:20,marginBottom:8,gap:12,flexWrap:'wrap',alignItems:'center'},
  legendItem:{flexDirection:'row',alignItems:'center',gap:5,paddingVertical:3,paddingHorizontal:6,borderRadius:12},
  legendItemOn:{backgroundColor:'#E8FFF0'},
  legendDot:{width:10,height:10,borderRadius:5},
  legendLabel:{fontSize:11,fontWeight:'600',color:C.muted},
  legendLabelOn:{color:C.text,fontWeight:'700'},
  clearFilter:{padding:2},
  tabRow:{flexDirection:'row',marginHorizontal:20,marginBottom:8,backgroundColor:'#F0F0F0',borderRadius:10,padding:3},
  tabBtn:{flex:1,paddingVertical:8,borderRadius:8,alignItems:'center'},
  tabOn:{backgroundColor:C.primary},
  tabOnG:{backgroundColor:C.accent},
  tabText:{fontSize:13,fontWeight:'700',color:C.muted},
  tabTextOn:{color:C.text},
  center:{flex:1,justifyContent:'center',alignItems:'center',gap:8},
  loadingText:{fontSize:13,color:C.muted,fontWeight:'500'},
  listContent:{paddingHorizontal:20,paddingBottom:12},
  row:{flexDirection:'row',alignItems:'center',paddingVertical:12,gap:10},
  rowSel:{backgroundColor:'#E8FFF0',marginHorizontal:-8,paddingHorizontal:8,borderRadius:8},
  chk:{width:18,height:18,borderRadius:4,borderWidth:1.5,borderColor:'#CCC',alignItems:'center',justifyContent:'center'},
  chkOn:{backgroundColor:C.accent,borderColor:C.accent},
  chkDone:{backgroundColor:C.accent,borderColor:C.accent},
  dot:{width:8,height:8,borderRadius:4},
  purposeText:{flex:1,fontSize:14,fontWeight:'500',color:C.text},
  amountText:{fontSize:13,fontWeight:'400',color:C.text,textAlign:'right',minWidth:50},
  rowDate:{fontSize:12,fontWeight:'500',color:C.muted},
  sep:{height:1,backgroundColor:C.border},
  emptyWrap:{alignItems:'center',paddingTop:60,gap:10},
  emptyText:{fontSize:14,color:C.muted,fontWeight:'500'},
  actionBtn:{flexDirection:'row',alignItems:'center',justifyContent:'center',gap:6,marginHorizontal:20,marginBottom:6,paddingVertical:12,backgroundColor:C.text,borderRadius:10},
  actionBtnText:{fontSize:14,fontWeight:'700',color:'#FFF'},
  inputBar:{flexDirection:'row',alignItems:'center',paddingHorizontal:16,paddingVertical:10,borderTopWidth:1,borderTopColor:C.border,backgroundColor:C.surface,gap:8},
  assignBtn:{flexDirection:'row',alignItems:'center',gap:5,paddingHorizontal:10,paddingVertical:7,borderRadius:8,backgroundColor:'#F5F5F5'},
  assignDot:{width:8,height:8,borderRadius:4},
  assignLabel:{fontSize:12,fontWeight:'600',color:C.text,maxWidth:60},
  expInput:{flex:1,fontSize:14,color:C.text,backgroundColor:'#F5F5F5',borderRadius:10,paddingHorizontal:12,paddingVertical:9,fontWeight:'500'},
  sendBtn:{width:36,height:36,borderRadius:18,backgroundColor:C.text,alignItems:'center',justifyContent:'center'},
  modalOverlay:{flex:1,justifyContent:'flex-end',backgroundColor:'rgba(0,0,0,0.3)'},
  modalSheet:{backgroundColor:C.surface,borderTopLeftRadius:20,borderTopRightRadius:20,padding:20,paddingBottom:36},
  modalHandle:{width:36,height:4,borderRadius:2,backgroundColor:'#DDD',alignSelf:'center',marginBottom:16},
  modalTitle:{fontSize:16,fontWeight:'700',color:C.text,marginBottom:12},
  modalOpt:{flexDirection:'row',justifyContent:'space-between',alignItems:'center',paddingVertical:13,paddingHorizontal:10,borderRadius:8,marginBottom:2},
  modalOptOn:{backgroundColor:'#E8FFF0'},
  modalOptLeft:{flexDirection:'row',alignItems:'center',gap:10},
  modalOptText:{fontSize:15,fontWeight:'500',color:C.text},
});
