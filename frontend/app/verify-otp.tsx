import React, { useState, useRef } from 'react';
import {
  View, Text, TextInput, TouchableOpacity, StyleSheet, KeyboardAvoidingView,
  Platform, ActivityIndicator, SafeAreaView, ScrollView,
} from 'react-native';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useAuth } from '../context/AuthContext';
import { Ionicons } from '@expo/vector-icons';

const COLORS = {
  bg: '#FFFDF7', surface: '#FFFFFF', primary: '#BDB2FF', secondary: '#F2C94C',
  text: '#0A0A0A', muted: '#52525B', border: '#0A0A0A', error: '#FF6B6B', success: '#81F499',
};

export default function VerifyOTPScreen() {
  const { email, mockOtp } = useLocalSearchParams<{ email: string; mockOtp: string }>();
  const [otp, setOtp] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const { login } = useAuth();
  const router = useRouter();

  const handleVerify = async () => {
    if (otp.length !== 6) {
      setError('Please enter a 6-digit OTP');
      return;
    }
    setLoading(true);
    setError('');
    try {
      const BACKEND_URL = process.env.EXPO_PUBLIC_BACKEND_URL;
      const res = await fetch(`${BACKEND_URL}/api/auth/verify-otp`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, otp }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Verification failed');
      await login(data.session_token, data.user);
    } catch (e: any) {
      setError(e.message || 'Verification failed');
    } finally {
      setLoading(false);
    }
  };

  return (
    <SafeAreaView style={styles.safe}>
      <KeyboardAvoidingView style={styles.flex} behavior={Platform.OS === 'ios' ? 'padding' : 'height'}>
        <ScrollView contentContainerStyle={styles.container} keyboardShouldPersistTaps="handled">
          <TouchableOpacity testID="back-button" onPress={() => router.back()} style={styles.backBtn}>
            <Ionicons name="arrow-back" size={24} color={COLORS.text} />
          </TouchableOpacity>

          <View style={styles.header}>
            <View style={styles.iconBox}>
              <Ionicons name="shield-checkmark" size={32} color={COLORS.text} />
            </View>
            <Text style={styles.title}>Verify Email</Text>
            <Text style={styles.subtitle}>Enter the code sent to</Text>
            <Text style={styles.email}>{email}</Text>
          </View>

          <View style={styles.card}>
            {mockOtp ? (
              <View style={styles.mockBanner}>
                <Ionicons name="information-circle" size={18} color={COLORS.text} />
                <Text style={styles.mockText}>Mock OTP: <Text style={styles.mockCode}>{mockOtp}</Text></Text>
              </View>
            ) : null}

            <TextInput
              testID="otp-input"
              style={styles.otpInput}
              placeholder="000000"
              placeholderTextColor={COLORS.muted}
              value={otp}
              onChangeText={(t) => setOtp(t.replace(/[^0-9]/g, '').slice(0, 6))}
              keyboardType="number-pad"
              maxLength={6}
              textAlign="center"
            />

            {error ? <Text testID="otp-error" style={styles.error}>{error}</Text> : null}

            <TouchableOpacity
              testID="verify-otp-button"
              style={[styles.button, loading && styles.buttonDisabled]}
              onPress={handleVerify}
              disabled={loading}
              activeOpacity={0.8}
            >
              {loading ? (
                <ActivityIndicator color={COLORS.text} />
              ) : (
                <Text style={styles.buttonText}>Verify & Continue</Text>
              )}
            </TouchableOpacity>
          </View>
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: COLORS.bg },
  flex: { flex: 1 },
  container: { flexGrow: 1, padding: 24, justifyContent: 'center' },
  backBtn: { position: 'absolute', top: 16, left: 0, padding: 8 },
  header: { alignItems: 'center', marginBottom: 32 },
  iconBox: {
    width: 64, height: 64, borderRadius: 16, backgroundColor: COLORS.success,
    borderWidth: 2, borderColor: COLORS.border, alignItems: 'center', justifyContent: 'center',
    shadowColor: COLORS.border, shadowOffset: { width: 3, height: 3 }, shadowOpacity: 1, shadowRadius: 0, elevation: 4,
    marginBottom: 16,
  },
  title: { fontSize: 28, fontWeight: '900', color: COLORS.text },
  subtitle: { fontSize: 14, color: COLORS.muted, marginTop: 8 },
  email: { fontSize: 15, fontWeight: '700', color: COLORS.text, marginTop: 4 },
  card: {
    backgroundColor: COLORS.surface, borderWidth: 2, borderColor: COLORS.border, borderRadius: 16, padding: 24,
    shadowColor: COLORS.border, shadowOffset: { width: 4, height: 4 }, shadowOpacity: 1, shadowRadius: 0, elevation: 6,
  },
  mockBanner: {
    flexDirection: 'row', alignItems: 'center', backgroundColor: COLORS.secondary, borderWidth: 2,
    borderColor: COLORS.border, borderRadius: 10, padding: 12, marginBottom: 20, gap: 8,
  },
  mockText: { fontSize: 14, fontWeight: '600', color: COLORS.text },
  mockCode: { fontSize: 18, fontWeight: '900', letterSpacing: 2 },
  otpInput: {
    fontSize: 32, fontWeight: '900', letterSpacing: 12, color: COLORS.text,
    backgroundColor: COLORS.bg, borderWidth: 2, borderColor: COLORS.border, borderRadius: 12,
    paddingVertical: 16, paddingHorizontal: 20, marginBottom: 16,
    shadowColor: COLORS.border, shadowOffset: { width: 2, height: 2 }, shadowOpacity: 1, shadowRadius: 0, elevation: 2,
  },
  error: { color: COLORS.error, fontSize: 13, marginBottom: 12, fontWeight: '600', textAlign: 'center' },
  button: {
    backgroundColor: COLORS.primary, borderWidth: 2, borderColor: COLORS.border, borderRadius: 12, paddingVertical: 16,
    alignItems: 'center',
    shadowColor: COLORS.border, shadowOffset: { width: 4, height: 4 }, shadowOpacity: 1, shadowRadius: 0, elevation: 4,
  },
  buttonDisabled: { opacity: 0.7 },
  buttonText: { fontSize: 16, fontWeight: '900', color: COLORS.text },
});
