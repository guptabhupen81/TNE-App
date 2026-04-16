import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  View, Text, TextInput, TouchableOpacity, FlatList, StyleSheet,
  KeyboardAvoidingView, Platform, ActivityIndicator, SafeAreaView, Modal,
  AppState, PanResponder,
} from 'react-native';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { Ionicons } from '@expo/vector-icons';
import { useAuth } from '../../context/AuthContext';

const C = { bg: '#FFFDF7', surface: '#FFF', primary: '#BDB2FF', secondary: '#F2C94C', accent: '#81F499', text: '#0A0A0A', muted: '#8A8A8A', border: '#E0E0E0', error: '#FF6B6B' };
const AC = { self: '#BDB2FF', other: '#81F499' };
const MO = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
const fmtD = (d: string) => { const t = new Date(d); return `${String(t.getDate()).padStart(2,'0')}-${MO[t.getMonth()]}`; };
const gc = (a: string) => a === 'self' ? AC.self : AC.other;

interface Expense { expense_id: string; amount: number; purpose: string; text: string; status: string; created_by: string; created_by_name: string; assigned_to: string; assigned_to_name: string; created_at: string; updated_at: string | null; }
interface Conn { user_id: string; name: string; email: string; scope: string; }

const TABS = ['pending', 'updated'] as const;

export default function ExpensesScreen() {
  const { user, apiFetch } = useAuth();
  const [expenses, setExpenses] = useState<Expense[]>([]);
  const [tab, setTab] = useState<typeof TABS[number]>('pending');
  const [sortOrder, setSortOrder] = useState<'desc'|'asc'>('desc');
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [inputText, setInputText] = useState('');
  const [assignedTo, setAssignedTo] = useState('self');
  const [connections, setConnections] = useState<Conn[]>([]);
  const [showAssign, setShowAssign] = useState(false);
  const [initialLoading, setInitialLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const fetchRef = useRef<() => void>(() => {});
  const tabRef = useRef(tab);

  useEffect(() => { AsyncStorage.getItem('exp_assignedTo').then(v => { if (v) setAssignedTo(v); }); }, []);
  const setAndPersistAssign = (v: string) => { setAssignedTo(v); AsyncStorage.setItem('exp_assignedTo', v); };

  const fetchExpenses = useCallback(async (opts?: { refresh?: boolean; forTab?: string }) => {
    if (opts?.refresh) setRefreshing(true);
    try {
      const t = opts?.forTab || tabRef.current;
      const params = searchQuery ? `search=${encodeURIComponent(searchQuery)}` : `status=${t}&sort=${sortOrder}`;
      const res = await apiFetch(`/expenses?${params}`);
      if (res.ok) setExpenses(await res.json());
    } catch (e) { console.error(e); }
    finally { setInitialLoading(false); setRefreshing(false); }
  }, [sortOrder, searchQuery, apiFetch]);

  const fetchConnections = useCallback(async () => {
    try {
      const res = await apiFetch('/connections');
      if (res.ok) setConnections((await res.json()).filter((c: Conn) => c.scope === 'expense' || c.scope === 'both'));
    } catch (e) {}
  }, [apiFetch]);

  useEffect(() => { fetchRef.current = () => fetchExpenses(); }, [fetchExpenses]);
  useEffect(() => { tabRef.current = tab; fetchExpenses(); }, [tab, fetchExpenses]);
  useEffect(() => { fetchConnections(); }, [fetchConnections]);

  useEffect(() => {
    let iv = setInterval(() => fetchRef.current(), 15000);
    const sub = AppState.addEventListener('change', s => { clearInterval(iv); if (s === 'active') iv = setInterval(() => fetchRef.current(), 15000); });
    return () => { clearInterval(iv); sub.remove(); };
  }, []);

  const switchTab = (newTab: typeof TABS[number]) => {
    if (newTab === tab) return;
    setExpenses([]); setSelectedIds(new Set()); setTab(newTab);
  };

  const panResponder = useRef(PanResponder.create({
    onMoveShouldSetPanResponder: (_, gs) => Math.abs(gs.dx) > Math.abs(gs.dy) && Math.abs(gs.dx) > 40,
    onPanResponderRelease: (_, gs) => { if (gs.dx < -60) switchTab('updated'); else if (gs.dx > 60) switchTab('pending'); },
  })).current;

  const createExpense = async () => {
    const t = inputText.trim(); if (!t) return;
    try {
      const res = await apiFetch('/expenses', { method: 'POST', body: JSON.stringify({ text: t, assigned_to: assignedTo }) });
      if (res.ok) { setInputText(''); fetchExpenses(); }
      else { const err = await res.json(); alert(err.detail || 'Failed'); }
    } catch (e) {}
  };

  const markUpdated = async () => {
    if (selectedIds.size === 0) return;
    const ids = Array.from(selectedIds);
    setExpenses(prev => prev.filter(e => !ids.includes(e.expense_id)));
    setSelectedIds(new Set());
    try {
      await apiFetch('/expenses/toggle', { method: 'PUT', body: JSON.stringify({ expense_ids: ids }) });
      fetchExpenses();
    } catch (e) {}
  };

  const toggleSelected = (id: string) => setSelectedIds(prev => { const n = new Set(prev); n.has(id) ? n.delete(id) : n.add(id); return n; });
  const getLabel = () => assignedTo === 'self' ? 'Self' : connections.find(c => c.user_id === assignedTo)?.name || 'Self';

  const renderExpense = ({ item }: { item: Expense }) => {
    const sel = selectedIds.has(item.expense_id);
    const date = tab === 'updated' && item.updated_at ? fmtD(item.updated_at) : fmtD(item.created_at);
    return (
      <TouchableOpacity testID={`expense-item-${item.expense_id}`} style={[styles.row, sel && styles.rowSel]} onPress={() => tab === 'pending' && toggleSelected(item.expense_id)} activeOpacity={0.6}>
        {tab === 'pending' ? (
          <View testID={`expense-checkbox-${item.expense_id}`} style={[styles.chk, sel && styles.chkOn]}>{sel && <Ionicons name="checkmark" size={12} color="#FFF" />}</View>
        ) : (
          <View style={[styles.chk, styles.chkDone]}><Ionicons name="checkmark" size={12} color="#FFF" /></View>
        )}
        <View style={[styles.dot, { backgroundColor: gc(item.assigned_to) }]} />
        <Text style={styles.purposeText} numberOfLines={2}>{item.purpose}</Text>
        <Text style={styles.amountText}>{item.amount}</Text>
        <Text style={styles.rowDate}>{date}</Text>
      </TouchableOpacity>
    );
  };

  return (
    <SafeAreaView style={styles.safe}>
      <KeyboardAvoidingView style={styles.flex} behavior={Platform.OS === 'ios' ? 'padding' : 'height'}>
        <View style={styles.header}>
          <Text style={styles.title}>Expenses</Text>
          <TouchableOpacity testID="expense-sort-button" onPress={() => setSortOrder(s => s === 'asc' ? 'desc' : 'asc')} style={styles.sortBtn}>
            <Ionicons name={sortOrder === 'asc' ? 'arrow-up' : 'arrow-down'} size={16} color={C.text} />
            <Text style={styles.sortText}>{sortOrder === 'asc' ? 'Oldest' : 'Newest'}</Text>
          </TouchableOpacity>
        </View>
        <View style={styles.searchWrap}>
          <Ionicons name="search" size={16} color={C.muted} />
          <TextInput testID="expense-search-input" style={styles.searchInput} placeholder="Search expenses..." placeholderTextColor={C.muted} value={searchQuery} onChangeText={setSearchQuery} />
          {searchQuery ? <TouchableOpacity testID="expense-search-clear" onPress={() => setSearchQuery('')}><Ionicons name="close-circle" size={18} color={C.muted} /></TouchableOpacity> : null}
        </View>
        <View style={styles.legend}>
          {[{c:AC.self,l:'Self'},{c:AC.other,l:'Other'}].map(i=><View key={i.l} style={styles.legendItem}><View style={[styles.legendDot,{backgroundColor:i.c}]} /><Text style={styles.legendLabel}>{i.l}</Text></View>)}
        </View>
        <View style={styles.tabRow}>
          {TABS.map(t => (
            <TouchableOpacity key={t} testID={`expense-tab-${t}`} style={[styles.tabBtn, tab === t && (t === 'pending' ? styles.tabOn : styles.tabOnGreen)]} onPress={() => switchTab(t)}>
              <Text style={[styles.tabText, tab === t && styles.tabTextOn]}>{t === 'pending' ? 'Pending' : 'Updated'}</Text>
            </TouchableOpacity>
          ))}
        </View>
        {initialLoading ? <View style={styles.center}><ActivityIndicator size="large" color={C.accent} /></View> : (
          <View style={styles.flex} {...panResponder.panHandlers}>
            <FlatList testID="expense-list" data={expenses} keyExtractor={i => i.expense_id} renderItem={renderExpense} contentContainerStyle={styles.listContent} refreshing={refreshing} onRefresh={() => fetchExpenses({ refresh: true })} ItemSeparatorComponent={() => <View style={styles.sep} />}
              ListEmptyComponent={<View style={styles.emptyWrap}><Ionicons name="receipt-outline" size={40} color={C.muted} /><Text style={styles.emptyText}>{searchQuery ? 'No matches' : tab === 'pending' ? 'No pending expenses' : 'No updated expenses'}</Text></View>}
            />
          </View>
        )}
        {selectedIds.size > 0 && (
          <TouchableOpacity testID="mark-updated-button" style={styles.actionBtn} onPress={markUpdated} activeOpacity={0.8}>
            <Ionicons name="checkmark-done" size={18} color="#FFF" /><Text style={styles.actionBtnText}>Mark Updated ({selectedIds.size})</Text>
          </TouchableOpacity>
        )}
        {tab === 'pending' && (
          <View style={styles.inputBar}>
            <TouchableOpacity testID="expense-assign-button" style={styles.assignBtn} onPress={() => setShowAssign(true)}>
              <View style={[styles.assignDot, { backgroundColor: gc(assignedTo) }]} />
              <Text style={styles.assignLabel} numberOfLines={1}>{getLabel()}</Text>
              <Ionicons name="chevron-down" size={12} color={C.muted} />
            </TouchableOpacity>
            <TextInput testID="expense-input" style={styles.expInput} placeholder="250 food" placeholderTextColor={C.muted} value={inputText} onChangeText={setInputText} onSubmitEditing={createExpense} returnKeyType="send" />
            <TouchableOpacity testID="expense-send-button" style={styles.sendBtn} onPress={createExpense}><Ionicons name="arrow-up" size={18} color="#FFF" /></TouchableOpacity>
          </View>
        )}
        <Modal visible={showAssign} transparent animationType="slide">
          <TouchableOpacity style={styles.modalOverlay} onPress={() => setShowAssign(false)} activeOpacity={1}>
            <View style={styles.modalSheet}>
              <View style={styles.modalHandle} />
              <Text style={styles.modalTitle}>Expense For</Text>
              {[{id:'self',label:'Self'}, ...connections.map(c=>({id:c.user_id,label:c.name||c.email}))].map(o=>(
                <TouchableOpacity key={o.id} testID={`expense-assign-option-${o.id}`} style={[styles.modalOpt, assignedTo===o.id && styles.modalOptOn]} onPress={()=>{setAndPersistAssign(o.id);setShowAssign(false);}}>
                  <View style={styles.modalOptLeft}><View style={[styles.legendDot,{backgroundColor:gc(o.id)}]} /><Text style={styles.modalOptText}>{o.label}</Text></View>
                  {assignedTo===o.id && <Ionicons name="checkmark" size={18} color={C.text} />}
                </TouchableOpacity>
              ))}
            </View>
          </TouchableOpacity>
        </Modal>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe:{flex:1,backgroundColor:C.bg}, flex:{flex:1},
  header:{flexDirection:'row',justifyContent:'space-between',alignItems:'center',paddingHorizontal:20,paddingTop:14,paddingBottom:6},
  title:{fontSize:24,fontWeight:'800',color:C.text},
  sortBtn:{flexDirection:'row',alignItems:'center',gap:4,paddingHorizontal:10,paddingVertical:6,borderRadius:8,backgroundColor:'#F0F0F0'},
  sortText:{fontSize:12,fontWeight:'600',color:C.text},
  searchWrap:{flexDirection:'row',alignItems:'center',marginHorizontal:20,marginBottom:6,backgroundColor:'#F5F5F5',borderRadius:10,paddingHorizontal:12,gap:8},
  searchInput:{flex:1,fontSize:14,color:C.text,paddingVertical:9,fontWeight:'500'},
  legend:{flexDirection:'row',paddingHorizontal:20,marginBottom:8,gap:14},
  legendItem:{flexDirection:'row',alignItems:'center',gap:5},
  legendDot:{width:10,height:10,borderRadius:5},
  legendLabel:{fontSize:11,fontWeight:'600',color:C.muted},
  tabRow:{flexDirection:'row',marginHorizontal:20,marginBottom:8,backgroundColor:'#F0F0F0',borderRadius:10,padding:3},
  tabBtn:{flex:1,paddingVertical:8,borderRadius:8,alignItems:'center'},
  tabOn:{backgroundColor:C.primary},
  tabOnGreen:{backgroundColor:C.accent},
  tabText:{fontSize:13,fontWeight:'700',color:C.muted},
  tabTextOn:{color:C.text},
  center:{flex:1,justifyContent:'center',alignItems:'center'},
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
