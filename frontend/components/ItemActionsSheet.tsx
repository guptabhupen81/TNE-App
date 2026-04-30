import React from 'react';
import { View, Text, TouchableOpacity, StyleSheet, Modal, ScrollView } from 'react-native';
import { Ionicons } from '@expo/vector-icons';

const C = { primary: '#BDB2FF', text: '#0A0A0A', muted: '#8A8A8A', surface: '#FFF', accent: '#81F499', border: '#E0E0E0', error: '#FF6B6B' };

export interface ItemActionGroup {
  group_id: string;
  name: string;
  scope: string;
  is_owner: boolean;
}

export default function ItemActionsSheet({
  visible, onClose, mode, groups, currentAssignedTo, onAction, kind,
}: {
  visible: boolean;
  onClose: () => void;
  mode: 'select' | 'pickGroup' | null;
  groups: ItemActionGroup[];
  currentAssignedTo?: string;
  onAction: (op: 'move' | 'copy', target: string) => void;
  kind: 'task' | 'expense'; // restricts groups by scope
}) {
  const [step, setStep] = React.useState<'select' | 'moveGroup' | 'copyGroup'>('select');
  React.useEffect(() => { if (visible) setStep('select'); }, [visible]);

  const eligibleGroups = groups.filter(g => g.scope === 'both' || g.scope === (kind === 'task' ? 'tasks' : 'expenses'));

  return (
    <Modal visible={visible} transparent animationType="slide" onRequestClose={onClose}>
      <TouchableOpacity activeOpacity={1} style={st.overlay} onPress={onClose}>
        <TouchableOpacity activeOpacity={1} style={st.sheet} onPress={() => {}}>
          <View style={st.handle} />
          {step === 'select' && (
            <>
              <Text style={st.title}>{kind === 'task' ? 'Task' : 'Expense'} actions</Text>
              <TouchableOpacity testID="action-move" style={st.row} onPress={() => setStep('moveGroup')}>
                <Ionicons name="swap-horizontal-outline" size={20} color={C.text} />
                <View style={st.flex}>
                  <Text style={st.rowTitle}>Move to group</Text>
                  <Text style={st.rowSub}>Reassign this {kind} to another group or back to Self</Text>
                </View>
                <Ionicons name="chevron-forward" size={18} color={C.muted} />
              </TouchableOpacity>
              <TouchableOpacity testID="action-copy" style={st.row} onPress={() => setStep('copyGroup')}>
                <Ionicons name="copy-outline" size={20} color={C.text} />
                <View style={st.flex}>
                  <Text style={st.rowTitle}>Copy to group</Text>
                  <Text style={st.rowSub}>Create a duplicate {kind} in another group</Text>
                </View>
                <Ionicons name="chevron-forward" size={18} color={C.muted} />
              </TouchableOpacity>
            </>
          )}
          {(step === 'moveGroup' || step === 'copyGroup') && (
            <>
              <View style={st.head}>
                <TouchableOpacity onPress={() => setStep('select')}><Ionicons name="arrow-back" size={20} color={C.text} /></TouchableOpacity>
                <Text style={st.title}>{step === 'moveGroup' ? 'Move to' : 'Copy to'}</Text>
                <View style={{ width: 20 }} />
              </View>
              <ScrollView style={{ maxHeight: 360 }}>
                <TouchableOpacity testID="target-self" style={st.target} onPress={() => onAction(step === 'moveGroup' ? 'move' : 'copy', 'self')}>
                  <View style={[st.dot, { backgroundColor: '#BDB2FF' }]} />
                  <Text style={st.targetText}>Self</Text>
                  {currentAssignedTo === 'self' && <Ionicons name="checkmark" size={16} color={C.muted} />}
                </TouchableOpacity>
                {eligibleGroups.length === 0 ? (
                  <Text style={st.empty}>No active groups for {kind}s. Create one in the Groups tab first.</Text>
                ) : eligibleGroups.map(g => {
                  const target = `group:${g.group_id}`;
                  return (
                    <TouchableOpacity key={g.group_id} testID={`target-${g.group_id}`} style={st.target} onPress={() => onAction(step === 'moveGroup' ? 'move' : 'copy', target)}>
                      <View style={[st.dot, { backgroundColor: '#FFB5E8' }]} />
                      <Text style={st.targetText}>{g.name}</Text>
                      {currentAssignedTo === target && <Ionicons name="checkmark" size={16} color={C.muted} />}
                    </TouchableOpacity>
                  );
                })}
              </ScrollView>
            </>
          )}
        </TouchableOpacity>
      </TouchableOpacity>
    </Modal>
  );
}

const st = StyleSheet.create({
  overlay: { flex: 1, justifyContent: 'flex-end', backgroundColor: 'rgba(0,0,0,0.4)' },
  sheet: { backgroundColor: C.surface, borderTopLeftRadius: 20, borderTopRightRadius: 20, padding: 20, paddingBottom: 28, maxHeight: '75%' },
  handle: { width: 36, height: 4, borderRadius: 2, backgroundColor: '#DDD', alignSelf: 'center', marginBottom: 12 },
  head: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginBottom: 8 },
  title: { fontSize: 17, fontWeight: '800', color: C.text, marginBottom: 8 },
  row: { flexDirection: 'row', alignItems: 'center', gap: 14, paddingVertical: 12, borderBottomWidth: 1, borderBottomColor: C.border },
  flex: { flex: 1 },
  rowTitle: { fontSize: 14, fontWeight: '700', color: C.text },
  rowSub: { fontSize: 11, color: C.muted, marginTop: 2 },
  target: { flexDirection: 'row', alignItems: 'center', gap: 12, paddingVertical: 12, borderBottomWidth: 1, borderBottomColor: C.border },
  dot: { width: 10, height: 10, borderRadius: 5 },
  targetText: { flex: 1, fontSize: 14, fontWeight: '600', color: C.text },
  empty: { fontSize: 13, color: C.muted, textAlign: 'center', paddingVertical: 24 },
});
