import React, { useState } from 'react';
import { View, Text, TextInput, TouchableOpacity, StyleSheet, KeyboardAvoidingView, Platform, ActivityIndicator, SafeAreaView, ScrollView } from 'react-native';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useAuth } from '../context/AuthContext';
import { Ionicons } from '@expo/vector-icons';

const C = { bg: '#FFFDF7', surface: '#FFF', primary: '#BDB2FF', secondary: '#F2C94C', accent: '#81F499', text: '#0A0A0A', muted: '#8A8A8A', border: '#E0E0E0', error: '#FF6B6B' };

export default function VerifyOTPScreen() {
  const { email, mockOtp } = useLocalSearchParams<{ email: string; mockOtp: string }>();
  const [otp, setOtp] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const { login } = useAuth();
  const router = useRouter();

  const handleVerify = async () => {
    if (otp.length !== 6) { setError('Please enter a 6-digit OTP'); return; }
    setLoading(true); setError('');
    try {
      const BACKEND_URL = process.env.EXPO_PUBLIC_BACKEND_URL;
      const res = await fetch(`${BACKEND_URL}/api/auth/verify-otp`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email, otp }) });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Verification failed');
      await login(data.session_token, data.user);
    } catch (e: any) { setError(e.message || 'Verification failed'); }
    finally { setLoading(false); }
  };

  return (
    <SafeAreaView style={s.safe}>
      <KeyboardAvoidingView style={s.flex} behavior={Platform.OS === 'ios' ? 'padding' : 'height'}>
        <ScrollView contentContainerStyle={s.scroll} keyboardShouldPersistTaps="handled">
          <TouchableOpacity testID="back-button" onPress={() => router.back()} style={s.backBtn}><Ionicons name="arrow-back" size={22} color={C.text} /></TouchableOpacity>
          <View style={s.header}>
            <View style={s.iconBox}><Ionicons name="shield-checkmark" size={26} color={C.text} /></View>
            <Text style={s.title}>Verify Email</Text>
            <Text style={s.subtitle}>Enter the code sent to</Text>
            <Text style={s.email}>{email}</Text>
          </View>
          <View style={s.form}>
            {mockOtp ? (
              <View style={s.mockBanner}><Ionicons name="information-circle" size={16} color={C.text} /><Text style={s.mockText}>Mock OTP: <Text style={s.mockCode}>{mockOtp}</Text></Text></View>
            ) : null}
            <TextInput testID="otp-input" style={s.otpInput} placeholder="000000" placeholderTextColor={C.muted} value={otp} onChangeText={(t) => setOtp(t.replace(/[^0-9]/g, '').slice(0, 6))} keyboardType="number-pad" maxLength={6} textAlign="center" />
            {error ? <Text testID="otp-error" style={s.error}>{error}</Text> : null}
            <TouchableOpacity testID="verify-otp-button" style={[s.btn, loading && s.btnOff]} onPress={handleVerify} disabled={loading} activeOpacity={0.7}>
              {loading ? <ActivityIndicator color="#FFF" /> : <Text style={s.btnText}>Verify & Continue</Text>}
            </TouchableOpacity>
          </View>
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  safe: { flex: 1, backgroundColor: C.bg }, flex: { flex: 1 },
  scroll: { flexGrow: 1, padding: 24, justifyContent: 'center' },
  backBtn: { position: 'absolute', top: 16, left: 0, padding: 8 },
  header: { alignItems: 'center', marginBottom: 28 },
  iconBox: { width: 52, height: 52, borderRadius: 14, backgroundColor: C.accent, alignItems: 'center', justifyContent: 'center', marginBottom: 14 },
  title: { fontSize: 24, fontWeight: '800', color: C.text },
  subtitle: { fontSize: 13, color: C.muted, marginTop: 6 },
  email: { fontSize: 14, fontWeight: '700', color: C.text, marginTop: 2 },
  form: { backgroundColor: C.surface, borderRadius: 16, padding: 24, borderWidth: 1, borderColor: C.border },
  mockBanner: { flexDirection: 'row', alignItems: 'center', backgroundColor: C.secondary, borderRadius: 8, padding: 10, marginBottom: 16, gap: 6 },
  mockText: { fontSize: 13, fontWeight: '500', color: C.text },
  mockCode: { fontSize: 16, fontWeight: '800', letterSpacing: 2 },
  otpInput: { fontSize: 28, fontWeight: '800', letterSpacing: 10, color: C.text, backgroundColor: '#F5F5F5', borderRadius: 10, paddingVertical: 14, paddingHorizontal: 20, marginBottom: 14 },
  error: { color: C.error, fontSize: 13, marginBottom: 10, fontWeight: '600', textAlign: 'center' },
  btn: { backgroundColor: C.text, borderRadius: 10, paddingVertical: 14, alignItems: 'center' },
  btnOff: { opacity: 0.6 },
  btnText: { fontSize: 15, fontWeight: '700', color: '#FFF' },
});
