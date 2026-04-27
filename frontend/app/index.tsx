import React, { useState } from 'react';
import { View, Text, TextInput, TouchableOpacity, StyleSheet, KeyboardAvoidingView, Platform, ActivityIndicator, SafeAreaView, ScrollView } from 'react-native';
import { useRouter } from 'expo-router';
import { Ionicons } from '@expo/vector-icons';

const BACKEND_URL = process.env.EXPO_PUBLIC_BACKEND_URL;
const C = { bg: '#FFFDF7', surface: '#FFF', primary: '#BDB2FF', secondary: '#F2C94C', accent: '#81F499', text: '#0A0A0A', muted: '#8A8A8A', border: '#E0E0E0', error: '#FF6B6B' };

export default function LoginScreen() {
  const [email, setEmail] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const router = useRouter();

  const handleSendOTP = async () => {
    if (!email.trim() || !email.includes('@')) { setError('Please enter a valid email'); return; }
    setLoading(true); setError('');
    try {
      const res = await fetch(`${BACKEND_URL}/api/auth/send-otp`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email: email.trim().toLowerCase() }) });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Failed to send OTP');
      router.push({ pathname: '/verify-otp', params: { email: email.trim().toLowerCase(), dev_otp: data.dev_otp || '' } });
    } catch (e: any) { setError(e.message || 'Network error'); }
    finally { setLoading(false); }
  };

  return (
    <SafeAreaView style={s.safe}>
      <KeyboardAvoidingView style={s.flex} behavior={Platform.OS === 'ios' ? 'padding' : 'height'}>
        <ScrollView contentContainerStyle={s.scroll} keyboardShouldPersistTaps="handled">
          <View style={s.header}>
            <View style={s.logoBox}><Ionicons name="flash" size={28} color={C.text} /></View>
            <Text style={s.appName}>DailyAssist</Text>
            <Text style={s.tagline}>Tasks & expenses,{'\n'}made simple</Text>
          </View>

          <View style={s.form}>
            <Text style={s.formTitle}>Sign in</Text>
            <Text style={s.formDesc}>Enter your email to receive a verification code</Text>
            <View style={s.inputWrap}>
              <Ionicons name="mail-outline" size={18} color={C.muted} />
              <TextInput testID="email-input" style={s.input} placeholder="your@email.com" placeholderTextColor={C.muted} value={email} onChangeText={setEmail} keyboardType="email-address" autoCapitalize="none" autoCorrect={false} />
            </View>
            {error ? <Text testID="login-error" style={s.error}>{error}</Text> : null}
            <TouchableOpacity testID="send-otp-button" style={[s.btn, loading && s.btnOff]} onPress={handleSendOTP} disabled={loading} activeOpacity={0.7}>
              {loading ? <ActivityIndicator color="#FFF" /> : <Text style={s.btnText}>Continue</Text>}
            </TouchableOpacity>
          </View>

          <View style={s.chips}>
            {[{ icon: 'checkbox-outline' as const, label: 'Tasks', bg: C.primary }, { icon: 'cash-outline' as const, label: 'Expenses', bg: C.accent }, { icon: 'people-outline' as const, label: 'Share', bg: C.secondary }].map(c => (
              <View key={c.label} style={[s.chip, { backgroundColor: c.bg }]}>
                <Ionicons name={c.icon} size={14} color={C.text} /><Text style={s.chipText}>{c.label}</Text>
              </View>
            ))}
          </View>
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  safe: { flex: 1, backgroundColor: C.bg }, flex: { flex: 1 },
  scroll: { flexGrow: 1, padding: 24, justifyContent: 'center' },
  header: { alignItems: 'center', marginBottom: 36 },
  logoBox: { width: 52, height: 52, borderRadius: 14, backgroundColor: C.secondary, alignItems: 'center', justifyContent: 'center', marginBottom: 14 },
  appName: { fontSize: 28, fontWeight: '800', color: C.text, letterSpacing: -0.5 },
  tagline: { fontSize: 14, color: C.muted, textAlign: 'center', marginTop: 6, lineHeight: 20 },
  form: { backgroundColor: C.surface, borderRadius: 16, padding: 24, borderWidth: 1, borderColor: C.border },
  formTitle: { fontSize: 18, fontWeight: '700', color: C.text, marginBottom: 4 },
  formDesc: { fontSize: 13, color: C.muted, marginBottom: 18 },
  inputWrap: { flexDirection: 'row', alignItems: 'center', backgroundColor: '#F5F5F5', borderRadius: 10, paddingHorizontal: 14, marginBottom: 14, gap: 10 },
  input: { flex: 1, fontSize: 15, color: C.text, paddingVertical: 13, fontWeight: '500' },
  error: { color: C.error, fontSize: 13, marginBottom: 10, fontWeight: '600' },
  btn: { backgroundColor: C.text, borderRadius: 10, paddingVertical: 14, alignItems: 'center' },
  btnOff: { opacity: 0.6 },
  btnText: { fontSize: 15, fontWeight: '700', color: '#FFF' },
  chips: { flexDirection: 'row', justifyContent: 'center', gap: 10, marginTop: 28 },
  chip: { flexDirection: 'row', alignItems: 'center', paddingHorizontal: 12, paddingVertical: 6, borderRadius: 16, gap: 5 },
  chipText: { fontSize: 12, fontWeight: '600', color: C.text },
});
