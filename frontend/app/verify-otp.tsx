import React, { useState, useEffect, useRef } from 'react';
import { View, Text, TextInput, TouchableOpacity, StyleSheet, KeyboardAvoidingView, Platform, ActivityIndicator, SafeAreaView, ScrollView } from 'react-native';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useAuth } from '../context/AuthContext';
import { Ionicons } from '@expo/vector-icons';

const BACKEND_URL = process.env.EXPO_PUBLIC_BACKEND_URL;
const C = { bg: '#FFFDF7', surface: '#FFF', primary: '#BDB2FF', secondary: '#F2C94C', accent: '#81F499', text: '#0A0A0A', muted: '#8A8A8A', border: '#E0E0E0', error: '#FF6B6B' };

export default function VerifyOTPScreen() {
  const { email, dev_otp } = useLocalSearchParams<{ email: string; dev_otp?: string }>();
  const [otp, setOtp] = useState('');
  const [devOtp, setDevOtp] = useState<string>('');

  useEffect(() => { if (dev_otp && dev_otp !== devOtp) setDevOtp(String(dev_otp)); }, [dev_otp]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [resendTimer, setResendTimer] = useState(30);
  const [resending, setResending] = useState(false);
  const { login } = useAuth();
  const router = useRouter();
  const timerRef = useRef<ReturnType<typeof setInterval> | null>(null);

  useEffect(() => {
    timerRef.current = setInterval(() => setResendTimer(p => { if (p <= 1) { clearInterval(timerRef.current!); return 0; } return p - 1; }), 1000);
    return () => { if (timerRef.current) clearInterval(timerRef.current); };
  }, []);

  const handleResend = async () => {
    if (resendTimer > 0) return;
    setResending(true); setError('');
    try {
      const res = await fetch(`${BACKEND_URL}/api/auth/send-otp`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email }) });
      if (res.ok) {
        const d = await res.json();
        if (d.dev_otp) setDevOtp(d.dev_otp);
        setResendTimer(30);
        timerRef.current = setInterval(() => setResendTimer(p => { if (p <= 1) { clearInterval(timerRef.current!); return 0; } return p - 1; }), 1000);
      }
      else { const d = await res.json(); setError(d.detail || 'Failed to resend'); }
    } catch (e) { setError('Network error'); }
    finally { setResending(false); }
  };

  const handleVerify = async () => {
    if (otp.length !== 6) { setError('Please enter a 6-digit OTP'); return; }
    setLoading(true); setError('');
    try {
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
            <Text style={s.checkEmail}>Check your email for the verification code</Text>
            {devOtp ? (
              <View style={s.devBox}>
                <Ionicons name="information-circle" size={16} color={C.text} />
                <View style={{ flex: 1 }}>
                  <Text style={s.devLabel}>Email delivery unavailable. Use this code:</Text>
                  <Text testID="dev-otp" style={s.devOtp} selectable>{devOtp}</Text>
                </View>
                <TouchableOpacity testID="dev-otp-fill" onPress={() => setOtp(devOtp)} style={s.fillBtn}>
                  <Text style={s.fillBtnText}>Use</Text>
                </TouchableOpacity>
              </View>
            ) : null}
            <TextInput testID="otp-input" style={s.otpInput} placeholder="000000" placeholderTextColor={C.muted} value={otp} onChangeText={(t) => setOtp(t.replace(/[^0-9]/g, '').slice(0, 6))} keyboardType="number-pad" maxLength={6} textAlign="center" />
            {error ? <Text testID="otp-error" style={s.error}>{error}</Text> : null}
            <TouchableOpacity testID="verify-otp-button" style={[s.btn, loading && s.btnOff]} onPress={handleVerify} disabled={loading} activeOpacity={0.7}>
              {loading ? <ActivityIndicator color="#FFF" /> : <Text style={s.btnText}>Verify & Continue</Text>}
            </TouchableOpacity>
            <View style={s.resendRow}>
              {resendTimer > 0 ? (
                <Text style={s.resendWait}>Resend OTP in {resendTimer}s</Text>
              ) : (
                <TouchableOpacity testID="resend-otp-button" onPress={handleResend} disabled={resending}>
                  <Text style={s.resendLink}>{resending ? 'Sending...' : 'Resend OTP'}</Text>
                </TouchableOpacity>
              )}
            </View>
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
  checkEmail: { fontSize: 13, color: C.muted, marginBottom: 16, textAlign: 'center' },
  otpInput: { fontSize: 28, fontWeight: '800', letterSpacing: 10, color: C.text, backgroundColor: '#F5F5F5', borderRadius: 10, paddingVertical: 14, paddingHorizontal: 20, marginBottom: 14 },
  error: { color: C.error, fontSize: 13, marginBottom: 10, fontWeight: '600', textAlign: 'center' },
  btn: { backgroundColor: C.text, borderRadius: 10, paddingVertical: 14, alignItems: 'center' },
  btnOff: { opacity: 0.6 },
  btnText: { fontSize: 15, fontWeight: '700', color: '#FFF' },
  resendRow: { alignItems: 'center', marginTop: 16 },
  resendWait: { fontSize: 13, color: C.muted, fontWeight: '500' },
  resendLink: { fontSize: 14, fontWeight: '700', color: C.primary },
  devBox: { flexDirection: 'row', alignItems: 'center', gap: 10, padding: 12, backgroundColor: '#FFF8DB', borderRadius: 10, marginBottom: 12, borderWidth: 1, borderColor: C.secondary },
  devLabel: { fontSize: 11, color: C.muted, fontWeight: '600' },
  devOtp: { fontSize: 18, fontWeight: '900', color: C.text, letterSpacing: 4, marginTop: 2 },
  fillBtn: { backgroundColor: C.text, paddingHorizontal: 12, paddingVertical: 6, borderRadius: 6 },
  fillBtnText: { color: '#FFF', fontSize: 12, fontWeight: '700' },
});
