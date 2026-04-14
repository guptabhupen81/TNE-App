import React, { useState, useEffect, useCallback } from 'react';
import {
  View, Text, TextInput, TouchableOpacity, FlatList, StyleSheet,
  KeyboardAvoidingView, Platform, ActivityIndicator, SafeAreaView, Modal,
} from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import { useAuth } from '../../context/AuthContext';

const C = {
  bg: '#FFFDF7', surface: '#FFF', primary: '#BDB2FF', secondary: '#F2C94C',
  accent: '#81F499', text: '#0A0A0A', muted: '#52525B', border: '#0A0A0A',
  error: '#FF6B6B',
};

const ASSIGN_COLORS: Record<string, string> = {
  self: '#BDB2FF',
  other: '#81F499',
};

const MONTHS = ['Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'];
const fmtDate = (d: string) => {
  const dt = new Date(d);
  return `${String(dt.getDate()).padStart(2, '0')}-${MONTHS[dt.getMonth()]}`;
};

const getAssignColor = (assignedTo: string) => {
  if (assignedTo === 'self') return ASSIGN_COLORS.self;
  return ASSIGN_COLORS.other;
};

interface Expense {
  expense_id: string; amount: number; purpose: string; text: string; status: string;
  created_by: string; created_by_name: string;
  assigned_to: string; assigned_to_name: string;
  created_at: string; updated_at: string | null;
}
interface Connection { user_id: string; name: string; email: string; scope: string; }

export default function ExpensesScreen() {
  const { user, apiFetch } = useAuth();
  const [expenses, setExpenses] = useState<Expense[]>([]);
  const [tab, setTab] = useState<'pending' | 'updated'>('pending');
  const [sortOrder, setSortOrder] = useState<'desc' | 'asc'>('desc');
  const [searchQuery, setSearchQuery] = useState('');
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [inputText, setInputText] = useState('');
  const [assignedTo, setAssignedTo] = useState('self');
  const [connections, setConnections] = useState<Connection[]>([]);
  const [showAssign, setShowAssign] = useState(false);
  const [loading, setLoading] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  const fetchExpenses = useCallback(async (isRefresh = false) => {
    if (isRefresh) setRefreshing(true); else setLoading(true);
    try {
      const params = searchQuery
        ? `search=${encodeURIComponent(searchQuery)}`
        : `status=${tab}&sort=${sortOrder}`;
      const res = await apiFetch(`/expenses?${params}`);
      if (res.ok) setExpenses(await res.json());
    } catch (e) { console.error(e); }
    finally { setLoading(false); setRefreshing(false); }
  }, [tab, sortOrder, searchQuery, apiFetch]);

  const fetchConnections = useCallback(async () => {
    try {
      const res = await apiFetch('/connections');
      if (res.ok) {
        const data = await res.json();
        setConnections(data.filter((c: Connection) => c.scope === 'expense' || c.scope === 'both'));
      }
    } catch (e) { console.error(e); }
  }, [apiFetch]);

  useEffect(() => { fetchExpenses(); }, [fetchExpenses]);
  useEffect(() => { fetchConnections(); }, [fetchConnections]);

  const createExpense = async () => {
    const text = inputText.trim();
    if (!text) return;
    try {
      const res = await apiFetch('/expenses', {
        method: 'POST', body: JSON.stringify({ text, assigned_to: assignedTo }),
      });
      if (res.ok) { setInputText(''); setAssignedTo('self'); fetchExpenses(); }
      else {
        const err = await res.json();
        alert(err.detail || 'Failed to create expense');
      }
    } catch (e) { console.error(e); }
  };

  const toggleSelected = (id: string) => {
    setSelectedIds(prev => {
      const next = new Set(prev);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
  };

  const markUpdated = async () => {
    if (selectedIds.size === 0) return;
    try {
      const res = await apiFetch('/expenses/toggle', {
        method: 'PUT', body: JSON.stringify({ expense_ids: Array.from(selectedIds) }),
      });
      if (res.ok) { setSelectedIds(new Set()); fetchExpenses(); }
    } catch (e) { console.error(e); }
  };

  const getAssignLabel = () => {
    if (assignedTo === 'self') return 'Self';
    const c = connections.find(cn => cn.user_id === assignedTo);
    return c ? c.name : 'Self';
  };

  const renderExpense = ({ item }: { item: Expense }) => {
    const isSelected = selectedIds.has(item.expense_id);
    const dotColor = getAssignColor(item.assigned_to);
    const dateStr = tab === 'updated' && item.updated_at ? fmtDate(item.updated_at) : fmtDate(item.created_at);

    return (
      <TouchableOpacity
        testID={`expense-item-${item.expense_id}`}
        style={[styles.expCard, tab === 'updated' && styles.expCardUpdated, isSelected && styles.expCardSelected]}
        onPress={() => tab === 'pending' && toggleSelected(item.expense_id)}
        activeOpacity={0.7}
      >
        <View style={styles.expRow}>
          {tab === 'pending' ? (
            <View testID={`expense-checkbox-${item.expense_id}`} style={[styles.checkbox, isSelected && styles.checkboxChecked]}>
              {isSelected && <Ionicons name="checkmark" size={16} color={C.text} />}
            </View>
          ) : (
            <View style={[styles.checkbox, styles.checkboxDone]}>
              <Ionicons name="checkmark" size={16} color={C.text} />
            </View>
          )}
          <View style={[styles.colorDot, { backgroundColor: dotColor }]} />
          <Text style={styles.expAmount}>₹{item.amount.toLocaleString()}</Text>
          <View style={styles.purposeBadge}>
            <Text style={styles.purposeText}>{item.purpose}</Text>
          </View>
          <View style={styles.spacer} />
          <Text style={styles.dateLabel}>{dateStr}</Text>
        </View>
      </TouchableOpacity>
    );
  };

  return (
    <SafeAreaView style={styles.safe}>
      <KeyboardAvoidingView style={styles.flex} behavior={Platform.OS === 'ios' ? 'padding' : 'height'}>
        {/* Header */}
        <View style={styles.header}>
          <Text style={styles.headerTitle}>Expenses</Text>
          <TouchableOpacity
            testID="expense-sort-button"
            onPress={() => setSortOrder(s => s === 'asc' ? 'desc' : 'asc')}
            style={styles.sortBtn}
          >
            <Ionicons name={sortOrder === 'asc' ? 'arrow-up' : 'arrow-down'} size={18} color={C.text} />
            <Text style={styles.sortText}>{sortOrder === 'asc' ? 'Oldest' : 'Newest'}</Text>
          </TouchableOpacity>
        </View>

        {/* Search */}
        <View style={styles.searchWrap}>
          <Ionicons name="search" size={18} color={C.muted} />
          <TextInput
            testID="expense-search-input"
            style={styles.searchInput}
            placeholder="Search expenses..."
            placeholderTextColor={C.muted}
            value={searchQuery}
            onChangeText={setSearchQuery}
          />
          {searchQuery ? (
            <TouchableOpacity testID="expense-search-clear" onPress={() => setSearchQuery('')}>
              <Ionicons name="close-circle" size={20} color={C.muted} />
            </TouchableOpacity>
          ) : null}
        </View>

        {/* Legend */}
        <View style={styles.legendRow}>
          <View style={styles.legendItem}>
            <View style={[styles.legendDot, { backgroundColor: ASSIGN_COLORS.self }]} />
            <Text style={styles.legendText}>Self</Text>
          </View>
          <View style={styles.legendItem}>
            <View style={[styles.legendDot, { backgroundColor: ASSIGN_COLORS.other }]} />
            <Text style={styles.legendText}>Other</Text>
          </View>
        </View>

        {/* Tab Toggle */}
        <View style={styles.tabRow}>
          <TouchableOpacity
            testID="expense-tab-pending"
            style={[styles.tabBtn, tab === 'pending' && styles.tabBtnActive]}
            onPress={() => { setTab('pending'); setSelectedIds(new Set()); }}
          >
            <Text style={[styles.tabText, tab === 'pending' && styles.tabTextActive]}>Pending</Text>
          </TouchableOpacity>
          <TouchableOpacity
            testID="expense-tab-updated"
            style={[styles.tabBtn, tab === 'updated' && styles.tabBtnActiveGreen]}
            onPress={() => { setTab('updated'); setSelectedIds(new Set()); }}
          >
            <Text style={[styles.tabText, tab === 'updated' && styles.tabTextActive]}>Updated</Text>
          </TouchableOpacity>
        </View>

        {/* Expense List */}
        {loading ? (
          <View style={styles.center}><ActivityIndicator size="large" color={C.accent} /></View>
        ) : (
          <FlatList
            testID="expense-list"
            data={expenses}
            keyExtractor={item => item.expense_id}
            renderItem={renderExpense}
            contentContainerStyle={styles.listContent}
            refreshing={refreshing}
            onRefresh={() => fetchExpenses(true)}
            ListEmptyComponent={
              <View style={styles.emptyWrap}>
                <Ionicons name="receipt-outline" size={48} color={C.muted} />
                <Text style={styles.emptyText}>
                  {searchQuery ? 'No expenses match your search' : tab === 'pending' ? 'No pending expenses' : 'No updated expenses'}
                </Text>
              </View>
            }
          />
        )}

        {/* Mark Updated Button */}
        {selectedIds.size > 0 && (
          <TouchableOpacity
            testID="mark-updated-button"
            style={styles.updateBtn}
            onPress={markUpdated}
            activeOpacity={0.8}
          >
            <Ionicons name="checkmark-done" size={20} color={C.text} />
            <Text style={styles.updateBtnText}>Mark Updated ({selectedIds.size})</Text>
          </TouchableOpacity>
        )}

        {/* Bottom Input */}
        {tab === 'pending' && (
          <View style={styles.inputBar}>
            <TouchableOpacity
              testID="expense-assign-button"
              style={styles.assignBtn}
              onPress={() => setShowAssign(true)}
            >
              <Text style={styles.assignLabel} numberOfLines={1}>{getAssignLabel()}</Text>
              <Ionicons name="chevron-down" size={14} color={C.text} />
            </TouchableOpacity>
            <TextInput
              testID="expense-input"
              style={styles.expInput}
              placeholder="250 food"
              placeholderTextColor={C.muted}
              value={inputText}
              onChangeText={setInputText}
              onSubmitEditing={createExpense}
              returnKeyType="send"
            />
            <TouchableOpacity testID="expense-send-button" style={styles.sendBtn} onPress={createExpense}>
              <Ionicons name="send" size={20} color={C.text} />
            </TouchableOpacity>
          </View>
        )}

        {/* Assign Picker Modal */}
        <Modal visible={showAssign} transparent animationType="slide">
          <TouchableOpacity style={styles.modalOverlay} onPress={() => setShowAssign(false)} activeOpacity={1}>
            <View style={styles.modalContent}>
              <Text style={styles.modalTitle}>Expense For</Text>
              {[
                { id: 'self', label: 'Self' },
                ...connections.map(c => ({ id: c.user_id, label: c.name || c.email })),
              ].map(opt => (
                <TouchableOpacity
                  key={opt.id}
                  testID={`expense-assign-option-${opt.id}`}
                  style={[styles.modalOption, assignedTo === opt.id && styles.modalOptionActive]}
                  onPress={() => { setAssignedTo(opt.id); setShowAssign(false); }}
                >
                  <View style={styles.modalOptRow}>
                    <View style={[styles.legendDot, { backgroundColor: getAssignColor(opt.id) }]} />
                    <Text style={styles.modalOptionText}>{opt.label}</Text>
                  </View>
                  {assignedTo === opt.id && <Ionicons name="checkmark" size={20} color={C.text} />}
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
  safe: { flex: 1, backgroundColor: C.bg },
  flex: { flex: 1 },
  header: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', paddingHorizontal: 20, paddingTop: 16, paddingBottom: 8 },
  headerTitle: { fontSize: 28, fontWeight: '900', color: C.text },
  sortBtn: { flexDirection: 'row', alignItems: 'center', backgroundColor: C.surface, borderWidth: 2, borderColor: C.border, borderRadius: 8, paddingHorizontal: 10, paddingVertical: 6, gap: 4 },
  sortText: { fontSize: 13, fontWeight: '700', color: C.text },
  searchWrap: {
    flexDirection: 'row', alignItems: 'center', marginHorizontal: 20, marginBottom: 8,
    backgroundColor: C.surface, borderWidth: 2, borderColor: C.border, borderRadius: 10,
    paddingHorizontal: 12, gap: 8,
  },
  searchInput: { flex: 1, fontSize: 14, color: C.text, paddingVertical: 10, fontWeight: '500' },
  legendRow: { flexDirection: 'row', paddingHorizontal: 20, marginBottom: 10, gap: 16 },
  legendItem: { flexDirection: 'row', alignItems: 'center', gap: 5 },
  legendDot: { width: 12, height: 12, borderRadius: 6, borderWidth: 1.5, borderColor: C.border },
  legendText: { fontSize: 12, fontWeight: '600', color: C.muted },
  tabRow: { flexDirection: 'row', marginHorizontal: 20, marginBottom: 12, gap: 8 },
  tabBtn: {
    flex: 1, paddingVertical: 10, borderRadius: 10, borderWidth: 2, borderColor: C.border,
    backgroundColor: C.surface, alignItems: 'center',
  },
  tabBtnActive: { backgroundColor: C.primary, shadowColor: C.border, shadowOffset: { width: 3, height: 3 }, shadowOpacity: 1, shadowRadius: 0, elevation: 4 },
  tabBtnActiveGreen: { backgroundColor: C.accent, shadowColor: C.border, shadowOffset: { width: 3, height: 3 }, shadowOpacity: 1, shadowRadius: 0, elevation: 4 },
  tabText: { fontSize: 14, fontWeight: '700', color: C.muted },
  tabTextActive: { color: C.text },
  center: { flex: 1, justifyContent: 'center', alignItems: 'center' },
  listContent: { paddingHorizontal: 20, paddingBottom: 16, gap: 10 },
  expCard: {
    backgroundColor: C.surface, borderWidth: 2, borderColor: C.border, borderRadius: 12, paddingHorizontal: 14, paddingVertical: 12,
    shadowColor: C.border, shadowOffset: { width: 3, height: 3 }, shadowOpacity: 1, shadowRadius: 0, elevation: 3,
  },
  expCardUpdated: { backgroundColor: '#E8FFF0' },
  expCardSelected: { backgroundColor: '#E8FFF0' },
  expRow: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  checkbox: {
    width: 24, height: 24, borderRadius: 6, borderWidth: 2, borderColor: C.border,
    alignItems: 'center', justifyContent: 'center',
  },
  checkboxChecked: { backgroundColor: C.accent },
  checkboxDone: { backgroundColor: C.accent },
  colorDot: { width: 10, height: 10, borderRadius: 5, borderWidth: 1.5, borderColor: C.border },
  expAmount: { fontSize: 18, fontWeight: '900', color: C.text },
  purposeBadge: { backgroundColor: C.secondary, borderWidth: 1.5, borderColor: C.border, borderRadius: 6, paddingHorizontal: 8, paddingVertical: 2 },
  purposeText: { fontSize: 12, fontWeight: '700', color: C.text, textTransform: 'capitalize' },
  spacer: { flex: 1 },
  dateLabel: { fontSize: 12, fontWeight: '700', color: C.muted, minWidth: 48, textAlign: 'right' },
  emptyWrap: { alignItems: 'center', paddingTop: 60, gap: 12 },
  emptyText: { fontSize: 15, color: C.muted, fontWeight: '600' },
  updateBtn: {
    flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: 8,
    marginHorizontal: 20, marginBottom: 8, paddingVertical: 14,
    backgroundColor: C.accent, borderWidth: 2, borderColor: C.border, borderRadius: 12,
    shadowColor: C.border, shadowOffset: { width: 3, height: 3 }, shadowOpacity: 1, shadowRadius: 0, elevation: 4,
  },
  updateBtnText: { fontSize: 15, fontWeight: '800', color: C.text },
  inputBar: {
    flexDirection: 'row', alignItems: 'center', paddingHorizontal: 12, paddingVertical: 10,
    borderTopWidth: 2, borderTopColor: C.border, backgroundColor: C.surface, gap: 8,
  },
  assignBtn: {
    flexDirection: 'row', alignItems: 'center', backgroundColor: C.accent, borderWidth: 2,
    borderColor: C.border, borderRadius: 8, paddingHorizontal: 10, paddingVertical: 8, gap: 4, maxWidth: 100,
  },
  assignLabel: { fontSize: 12, fontWeight: '700', color: C.text },
  expInput: { flex: 1, fontSize: 15, color: C.text, backgroundColor: C.bg, borderWidth: 2, borderColor: C.border, borderRadius: 10, paddingHorizontal: 12, paddingVertical: 10, fontWeight: '500' },
  sendBtn: {
    width: 44, height: 44, borderRadius: 10, backgroundColor: C.accent, borderWidth: 2,
    borderColor: C.border, alignItems: 'center', justifyContent: 'center',
  },
  modalOverlay: { flex: 1, justifyContent: 'flex-end', backgroundColor: 'rgba(0,0,0,0.4)' },
  modalContent: {
    backgroundColor: C.surface, borderTopLeftRadius: 20, borderTopRightRadius: 20,
    borderWidth: 2, borderColor: C.border, padding: 24, paddingBottom: 40,
  },
  modalTitle: { fontSize: 18, fontWeight: '800', color: C.text, marginBottom: 16 },
  modalOption: {
    flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center',
    paddingVertical: 14, paddingHorizontal: 12, borderRadius: 10, marginBottom: 4,
  },
  modalOptRow: { flexDirection: 'row', alignItems: 'center', gap: 10 },
  modalOptionActive: { backgroundColor: C.accent + '33' },
  modalOptionText: { fontSize: 15, fontWeight: '600', color: C.text },
});
