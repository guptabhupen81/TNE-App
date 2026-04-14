import React, { useState } from 'react';
import {
  View, Text, TextInput, TouchableOpacity, StyleSheet, KeyboardAvoidingView,
  Platform, ActivityIndicator, Image, SafeAreaView, ScrollView,
} from 'react-native';
import { useRouter } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';

const BACKEND_URL = process.env.EXPO_PUBLIC_BACKEND_URL;
const COLORS = {
  bg: '#FFFDF7', surface: '#FFFFFF', primary: '#BDB2FF', secondary: '#F2C94C',
  text: '#0A0A0A', muted: '#52525B', border: '#0A0A0A', error: '#FF6B6B',
};

export default function LoginScreen() {
  const [email, setEmail] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const router = useRouter();

  const handleSendOTP = async () => {
    if (!email.trim() || !email.includes('@')) {
      setError('Please enter a valid email');
      return;
    }
    setLoading(true);
    setError('');
    try {
      const res = await fetch(`${BACKEND_URL}/api/auth/send-otp`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: email.trim().toLowerCase() }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Failed to send OTP');
      router.push({ pathname: '/verify-otp', params: { email: email.trim().toLowerCase(), mockOtp: data.mock_otp } });
    } catch (e: any) {
      setError(e.message || 'Network error');
    } finally {
      setLoading(false);
    }
  };

  return (
    <SafeAreaView style={styles.safe}>
      <KeyboardAvoidingView style={styles.flex} behavior={Platform.OS === 'ios' ? 'padding' : 'height'}>
        <ScrollView contentContainerStyle={styles.container} keyboardShouldPersistTaps="handled">
          <View style={styles.header}>
            <View style={styles.logoBox}>
              <Ionicons name="flash" size={36} color={COLORS.text} />
            </View>
            <Text style={styles.title}>DailyAssist</Text>
            <Text style={styles.subtitle}>Manage tasks & expenses{'\n'}with simplicity</Text>
          </View>

          <View style={styles.card}>
            <Text style={styles.cardTitle}>Sign in with Email</Text>
            <Text style={styles.cardDesc}>We'll send you a verification code</Text>

            <View style={styles.inputWrap}>
              <Ionicons name="mail-outline" size={20} color={COLORS.muted} style={styles.inputIcon} />
              <TextInput
                testID="email-input"
                style={styles.input}
                placeholder="your@email.com"
                placeholderTextColor={COLORS.muted}
                value={email}
                onChangeText={setEmail}
                keyboardType="email-address"
                autoCapitalize="none"
                autoCorrect={false}
              />
            </View>

            {error ? <Text testID="login-error" style={styles.error}>{error}</Text> : null}

            <TouchableOpacity
              testID="send-otp-button"
              style={[styles.button, loading && styles.buttonDisabled]}
              onPress={handleSendOTP}
              disabled={loading}
              activeOpacity={0.8}
            >
              {loading ? (
                <ActivityIndicator color={COLORS.text} />
              ) : (
                <Text style={styles.buttonText}>Send OTP</Text>
              )}
            </TouchableOpacity>
          </View>

          <View style={styles.features}>
            <FeatureChip icon="checkbox-outline" label="Tasks" color={COLORS.primary} />
            <FeatureChip icon="cash-outline" label="Expenses" color="#81F499" />
            <FeatureChip icon="people-outline" label="Collaborate" color={COLORS.secondary} />
          </View>
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

function FeatureChip({ icon, label, color }: { icon: any; label: string; color: string }) {
  return (
    <View style={[styles.chip, { backgroundColor: color }]}>
      <Ionicons name={icon} size={16} color={COLORS.text} />
      <Text style={styles.chipText}>{label}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: COLORS.bg },
  flex: { flex: 1 },
  container: { flexGrow: 1, padding: 24, justifyContent: 'center' },
  header: { alignItems: 'center', marginBottom: 40 },
  logoBox: {
    width: 64, height: 64, borderRadius: 16, backgroundColor: COLORS.secondary,
    borderWidth: 2, borderColor: COLORS.border, alignItems: 'center', justifyContent: 'center',
    shadowColor: COLORS.border, shadowOffset: { width: 3, height: 3 }, shadowOpacity: 1, shadowRadius: 0, elevation: 4,
    marginBottom: 16,
  },
  title: { fontSize: 32, fontWeight: '900', color: COLORS.text, letterSpacing: -1 },
  subtitle: { fontSize: 15, color: COLORS.muted, textAlign: 'center', marginTop: 8, lineHeight: 22 },
  card: {
    backgroundColor: COLORS.surface, borderWidth: 2, borderColor: COLORS.border, borderRadius: 16, padding: 24,
    shadowColor: COLORS.border, shadowOffset: { width: 4, height: 4 }, shadowOpacity: 1, shadowRadius: 0, elevation: 6,
  },
  cardTitle: { fontSize: 20, fontWeight: '800', color: COLORS.text, marginBottom: 4 },
  cardDesc: { fontSize: 14, color: COLORS.muted, marginBottom: 20 },
  inputWrap: {
    flexDirection: 'row', alignItems: 'center', backgroundColor: COLORS.bg, borderWidth: 2, borderColor: COLORS.border,
    borderRadius: 12, paddingHorizontal: 14, marginBottom: 16,
    shadowColor: COLORS.border, shadowOffset: { width: 2, height: 2 }, shadowOpacity: 1, shadowRadius: 0, elevation: 2,
  },
  inputIcon: { marginRight: 10 },
  input: { flex: 1, fontSize: 16, color: COLORS.text, paddingVertical: 14, fontWeight: '500' },
  error: { color: COLORS.error, fontSize: 13, marginBottom: 12, fontWeight: '600' },
  button: {
    backgroundColor: COLORS.primary, borderWidth: 2, borderColor: COLORS.border, borderRadius: 12, paddingVertical: 16,
    alignItems: 'center',
    shadowColor: COLORS.border, shadowOffset: { width: 4, height: 4 }, shadowOpacity: 1, shadowRadius: 0, elevation: 4,
  },
  buttonDisabled: { opacity: 0.7 },
  buttonText: { fontSize: 16, fontWeight: '900', color: COLORS.text },
  features: { flexDirection: 'row', justifyContent: 'center', gap: 10, marginTop: 32 },
  chip: {
    flexDirection: 'row', alignItems: 'center', paddingHorizontal: 14, paddingVertical: 8,
    borderRadius: 20, borderWidth: 2, borderColor: COLORS.border, gap: 6,
  },
  chipText: { fontSize: 13, fontWeight: '700', color: COLORS.text },
});
