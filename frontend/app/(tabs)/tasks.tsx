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
const AC = { self: '#BDB2FF', common: '#F2C94C', other: '#81F499' };
const MO = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
const fmtD = (d: string) => { const t = new Date(d); return `${String(t.getDate()).padStart(2,'0')}-${MO[t.getMonth()]}`; };
const gc = (a: string) => a === 'self' ? AC.self : a === 'common' ? AC.common : AC.other;

interface Task { task_id: string; text: string; status: string; created_by: string; created_by_name: string; assigned_to: string; assigned_to_name: string; created_at: string; completed_at: string | null; completed_by_name: string | null; }
interface Conn { user_id: string; name: string; email: string; scope: string; }

const TABS = ['pending', 'completed'] as const;

export default function TasksScreen() {
  const { user, apiFetch } = useAuth();
  const [tasks, setTasks] = useState<Task[]>([]);
  const [tab, setTab] = useState<typeof TABS[number]>('pending');
  const [sortOrder, setSortOrder] = useState<'asc'|'desc'>('asc');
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

  // Persist assignedTo
  useEffect(() => { AsyncStorage.getItem('task_assignedTo').then(v => { if (v) setAssignedTo(v); }); }, []);
  const setAndPersistAssign = (v: string) => { setAssignedTo(v); AsyncStorage.setItem('task_assignedTo', v); };

  const fetchTasks = useCallback(async (opts?: { refresh?: boolean; forTab?: string }) => {
    if (opts?.refresh) setRefreshing(true);
    try {
      const t = opts?.forTab || tabRef.current;
      const params = searchQuery ? `search=${encodeURIComponent(searchQuery)}` : `status=${t}&sort=${sortOrder}`;
      const res = await apiFetch(`/tasks?${params}`);
      if (res.ok) setTasks(await res.json());
    } catch (e) { console.error(e); }
    finally { setInitialLoading(false); setRefreshing(false); }
  }, [sortOrder, searchQuery, apiFetch]);

  const fetchConnections = useCallback(async () => {
    try {
      const res = await apiFetch('/connections');
      if (res.ok) setConnections((await res.json()).filter((c: Conn) => c.scope === 'task' || c.scope === 'both'));
    } catch (e) {}
  }, [apiFetch]);

  useEffect(() => { fetchRef.current = () => fetchTasks(); }, [fetchTasks]);
  useEffect(() => { tabRef.current = tab; fetchTasks(); }, [tab, fetchTasks]);
  useEffect(() => { fetchConnections(); }, [fetchConnections]);

  // Auto-refresh 15s when foreground
  useEffect(() => {
    let iv = setInterval(() => fetchRef.current(), 15000);
    const sub = AppState.addEventListener('change', s => {
      clearInterval(iv);
      if (s === 'active') iv = setInterval(() => fetchRef.current(), 15000);
    });
    return () => { clearInterval(iv); sub.remove(); };
  }, []);

  const switchTab = async (newTab: typeof TABS[number]) => {
    if (newTab === tab) return;
    setTasks([]); setSelectedIds(new Set());
    setTab(newTab);
  };

  // Swipe handler
  const panResponder = useRef(PanResponder.create({
    onMoveShouldSetPanResponder: (_, gs) => Math.abs(gs.dx) > Math.abs(gs.dy) && Math.abs(gs.dx) > 40,
    onPanResponderRelease: (_, gs) => {
      if (gs.dx < -60) { switchTab('completed'); }
      else if (gs.dx > 60) { switchTab('pending'); }
    },
  })).current;

  const createTask = async () => {
    const t = inputText.trim(); if (!t) return;
    try {
      const res = await apiFetch('/tasks', { method: 'POST', body: JSON.stringify({ text: t, assigned_to: assignedTo }) });
      if (res.ok) { setInputText(''); fetchTasks(); }
    } catch (e) {}
  };

  const completeSelected = async () => {
    if (selectedIds.size === 0) return;
    const ids = Array.from(selectedIds);
    setTasks(prev => prev.filter(t => !ids.includes(t.task_id)));
    setSelectedIds(new Set());
    try {
      await apiFetch('/tasks/complete', { method: 'PUT', body: JSON.stringify({ task_ids: ids }) });
      fetchTasks();
    } catch (e) {}
  };

  const toggleSelect = (id: string) => setSelectedIds(prev => { const n = new Set(prev); n.has(id) ? n.delete(id) : n.add(id); return n; });
  const getLabel = () => assignedTo === 'self' ? 'Self' : assignedTo === 'common' ? 'Common' : connections.find(c => c.user_id === assignedTo)?.name || 'Self';

  const renderTask = ({ item }: { item: Task }) => {
    const sel = selectedIds.has(item.task_id);
    const date = tab === 'completed' && item.completed_at ? fmtD(item.completed_at) : fmtD(item.created_at);
    return (
      <TouchableOpacity testID={`task-item-${item.task_id}`} style={[styles.row, sel && styles.rowSel]} onPress={() => tab === 'pending' && toggleSelect(item.task_id)} activeOpacity={0.6}>
        {tab === 'pending' ? (
          <View testID={`task-checkbox-${item.task_id}`} style={[styles.chk, sel && styles.chkOn]}>{sel && <Ionicons name="checkmark" size={12} color="#FFF" />}</View>
        ) : (
          <View style={[styles.chk, styles.chkDone]}><Ionicons name="checkmark" size={12} color="#FFF" /></View>
        )}
        <View style={[styles.dot, { backgroundColor: gc(item.assigned_to) }]} />
        <Text style={[styles.rowText, tab === 'completed' && styles.rowTextDone]} numberOfLines={2}>{item.text}</Text>
        <Text style={styles.rowDate}>{date}</Text>
      </TouchableOpacity>
    );
  };

  return (
    <SafeAreaView style={styles.safe}>
      <KeyboardAvoidingView style={styles.flex} behavior={Platform.OS === 'ios' ? 'padding' : 'height'}>
        <View style={styles.header}>
          <Text style={styles.title}>Tasks</Text>
          <TouchableOpacity testID="task-sort-button" onPress={() => setSortOrder(s => s === 'asc' ? 'desc' : 'asc')} style={styles.sortBtn}>
            <Ionicons name={sortOrder === 'asc' ? 'arrow-up' : 'arrow-down'} size={16} color={C.text} />
            <Text style={styles.sortText}>{sortOrder === 'asc' ? 'Oldest' : 'Newest'}</Text>
          </TouchableOpacity>
        </View>
        <View style={styles.searchWrap}>
          <Ionicons name="search" size={16} color={C.muted} />
          <TextInput testID="task-search-input" style={styles.searchInput} placeholder="Search tasks..." placeholderTextColor={C.muted} value={searchQuery} onChangeText={setSearchQuery} />
          {searchQuery ? <TouchableOpacity testID="task-search-clear" onPress={() => setSearchQuery('')}><Ionicons name="close-circle" size={18} color={C.muted} /></TouchableOpacity> : null}
        </View>
        <View style={styles.legend}>
          {[{c:AC.self,l:'Self'},{c:AC.common,l:'Common'},{c:AC.other,l:'Other'}].map(i=><View key={i.l} style={styles.legendItem}><View style={[styles.legendDot,{backgroundColor:i.c}]} /><Text style={styles.legendLabel}>{i.l}</Text></View>)}
        </View>
        <View style={styles.tabRow}>
          {TABS.map(t => (
            <TouchableOpacity key={t} testID={`tab-${t}`} style={[styles.tabBtn, tab === t && styles.tabOn]} onPress={() => switchTab(t)}>
              <Text style={[styles.tabText, tab === t && styles.tabTextOn]}>{t === 'pending' ? 'Pending' : 'Completed'}</Text>
            </TouchableOpacity>
          ))}
        </View>
        {initialLoading ? <View style={styles.center}><ActivityIndicator size="large" color={C.primary} /></View> : (
          <View style={styles.flex} {...panResponder.panHandlers}>
            <FlatList testID="task-list" data={tasks} keyExtractor={i => i.task_id} renderItem={renderTask} contentContainerStyle={styles.listContent} refreshing={refreshing} onRefresh={() => fetchTasks({ refresh: true })} ItemSeparatorComponent={() => <View style={styles.sep} />}
              ListEmptyComponent={<View style={styles.emptyWrap}><Ionicons name="clipboard-outline" size={40} color={C.muted} /><Text style={styles.emptyText}>{searchQuery ? 'No matches' : tab === 'pending' ? 'No pending tasks' : 'No completed tasks'}</Text></View>}
            />
          </View>
        )}
        {selectedIds.size > 0 && (
          <TouchableOpacity testID="complete-selected-button" style={styles.actionBtn} onPress={completeSelected} activeOpacity={0.8}>
            <Ionicons name="checkmark-done" size={18} color="#FFF" /><Text style={styles.actionBtnText}>Complete ({selectedIds.size})</Text>
          </TouchableOpacity>
        )}
        {tab === 'pending' && (
          <View style={styles.inputBar}>
            <TouchableOpacity testID="assign-picker-button" style={styles.assignBtn} onPress={() => setShowAssign(true)}>
              <View style={[styles.assignDot, { backgroundColor: gc(assignedTo) }]} />
              <Text style={styles.assignLabel} numberOfLines={1}>{getLabel()}</Text>
              <Ionicons name="chevron-down" size={12} color={C.muted} />
            </TouchableOpacity>
            <TextInput testID="task-input" style={styles.taskInput} placeholder="Type a task..." placeholderTextColor={C.muted} value={inputText} onChangeText={setInputText} onSubmitEditing={createTask} returnKeyType="send" />
            <TouchableOpacity testID="task-send-button" style={styles.sendBtn} onPress={createTask}><Ionicons name="arrow-up" size={18} color="#FFF" /></TouchableOpacity>
          </View>
        )}
        <Modal visible={showAssign} transparent animationType="slide">
          <TouchableOpacity style={styles.modalOverlay} onPress={() => setShowAssign(false)} activeOpacity={1}>
            <View style={styles.modalSheet}>
              <View style={styles.modalHandle} />
              <Text style={styles.modalTitle}>Assign To</Text>
              {[{id:'self',label:'Self'}, ...connections.map(c=>({id:c.user_id,label:c.name||c.email})), {id:'common',label:'Common'}].map(o=>(
                <TouchableOpacity key={o.id} testID={`assign-option-${o.id}`} style={[styles.modalOpt, assignedTo===o.id && styles.modalOptOn]} onPress={()=>{setAndPersistAssign(o.id);setShowAssign(false);}}>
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
  tabText:{fontSize:13,fontWeight:'700',color:C.muted},
  tabTextOn:{color:C.text},
  center:{flex:1,justifyContent:'center',alignItems:'center'},
  listContent:{paddingHorizontal:20,paddingBottom:12},
  row:{flexDirection:'row',alignItems:'center',paddingVertical:12,gap:10},
  rowSel:{backgroundColor:'#F0EEFF',marginHorizontal:-8,paddingHorizontal:8,borderRadius:8},
  chk:{width:18,height:18,borderRadius:4,borderWidth:1.5,borderColor:'#CCC',alignItems:'center',justifyContent:'center'},
  chkOn:{backgroundColor:C.primary,borderColor:C.primary},
  chkDone:{backgroundColor:C.accent,borderColor:C.accent},
  dot:{width:8,height:8,borderRadius:4},
  rowText:{flex:1,fontSize:14,fontWeight:'500',color:C.text},
  rowTextDone:{textDecorationLine:'line-through',color:C.muted},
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
  taskInput:{flex:1,fontSize:14,color:C.text,backgroundColor:'#F5F5F5',borderRadius:10,paddingHorizontal:12,paddingVertical:9,fontWeight:'500'},
  sendBtn:{width:36,height:36,borderRadius:18,backgroundColor:C.text,alignItems:'center',justifyContent:'center'},
  modalOverlay:{flex:1,justifyContent:'flex-end',backgroundColor:'rgba(0,0,0,0.3)'},
  modalSheet:{backgroundColor:C.surface,borderTopLeftRadius:20,borderTopRightRadius:20,padding:20,paddingBottom:36},
  modalHandle:{width:36,height:4,borderRadius:2,backgroundColor:'#DDD',alignSelf:'center',marginBottom:16},
  modalTitle:{fontSize:16,fontWeight:'700',color:C.text,marginBottom:12},
  modalOpt:{flexDirection:'row',justifyContent:'space-between',alignItems:'center',paddingVertical:13,paddingHorizontal:10,borderRadius:8,marginBottom:2},
  modalOptOn:{backgroundColor:'#F0EEFF'},
  modalOptLeft:{flexDirection:'row',alignItems:'center',gap:10},
  modalOptText:{fontSize:15,fontWeight:'500',color:C.text},
});
