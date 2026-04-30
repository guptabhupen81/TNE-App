import { Tabs } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';
import { View, StyleSheet, ActivityIndicator } from 'react-native';
import { useEffect, useState } from 'react';
import { useAuth } from '../../context/AuthContext';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import Tour, { shouldShowTour } from '../../components/Tour';

const C = { bg: '#FFFDF7', primary: '#BDB2FF', text: '#0A0A0A', muted: '#8A8A8A', border: '#E0E0E0' };

export default function TabsLayout() {
  const { isLoading, user } = useAuth();
  const insets = useSafeAreaInsets();
  const [showTour, setShowTour] = useState(false);

  useEffect(() => {
    if (user) {
      shouldShowTour().then(should => setShowTour(should));
    }
  }, [user?.user_id]);

  if (isLoading) {
    return <View style={styles.loading}><ActivityIndicator size="large" color={C.primary} /></View>;
  }

  return (
    <>
      <Tabs
        screenOptions={{
          headerShown: false,
          tabBarStyle: [styles.tabBar, { paddingBottom: Math.max(insets.bottom, 8) }],
          tabBarActiveTintColor: C.text,
          tabBarInactiveTintColor: C.muted,
          tabBarLabelStyle: styles.tabLabel,
        }}
      >
        <Tabs.Screen name="tasks" options={{ title: 'Tasks', tabBarIcon: ({ color, size }) => <Ionicons name="checkbox-outline" size={size} color={color} />, tabBarTestID: 'tab-tasks' }} />
        <Tabs.Screen name="expenses" options={{ title: 'Expenses', tabBarIcon: ({ color, size }) => <Ionicons name="cash-outline" size={size} color={color} />, tabBarTestID: 'tab-expenses' }} />
        <Tabs.Screen name="groups" options={{ title: 'Groups', tabBarIcon: ({ color, size }) => <Ionicons name="people-outline" size={size} color={color} />, tabBarTestID: 'tab-groups' }} />
        <Tabs.Screen name="profile" options={{ title: 'Profile', tabBarIcon: ({ color, size }) => <Ionicons name="person-outline" size={size} color={color} />, tabBarTestID: 'tab-profile' }} />
      </Tabs>
      <Tour visible={showTour} onClose={() => setShowTour(false)} />
    </>
  );
}

const styles = StyleSheet.create({
  loading: { flex: 1, justifyContent: 'center', alignItems: 'center', backgroundColor: C.bg },
  tabBar: { backgroundColor: C.bg, borderTopWidth: 1, borderTopColor: C.border, paddingTop: 6 },
  tabLabel: { fontSize: 11, fontWeight: '600' },
});
