import React, { createContext, useContext, useState, useEffect, useCallback } from 'react';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { useRouter, useSegments } from 'expo-router';

const BACKEND_URL = process.env.EXPO_PUBLIC_BACKEND_URL;

interface User {
  user_id: string;
  email: string;
  name: string;
  short_name: string;
  picture: string;
}

interface AuthContextType {
  user: User | null;
  isLoading: boolean;
  login: (token: string, userData: User) => Promise<void>;
  logout: () => Promise<void>;
  updateUser: (userData: User) => void;
  apiFetch: (path: string, options?: RequestInit) => Promise<Response>;
}

const AuthContext = createContext<AuthContextType>({} as AuthContextType);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const segments = useSegments();
  const router = useRouter();

  const apiFetch = useCallback(async (path: string, options: RequestInit = {}) => {
    const token = await AsyncStorage.getItem('session_token');
    const headers: Record<string, string> = {
      'Content-Type': 'application/json',
      ...(options.headers as Record<string, string>),
    };
    if (token) headers['Authorization'] = `Bearer ${token}`;
    return fetch(`${BACKEND_URL}/api${path}`, { ...options, headers });
  }, []);

  useEffect(() => {
    (async () => {
      try {
        const token = await AsyncStorage.getItem('session_token');
        if (token) {
          const res = await apiFetch('/auth/me');
          if (res.ok) {
            setUser(await res.json());
          } else {
            await AsyncStorage.removeItem('session_token');
          }
        }
      } catch (e) {
        console.error('Auth check failed:', e);
      } finally {
        setIsLoading(false);
      }
    })();
  }, []);

  useEffect(() => {
    if (isLoading) return;
    const inTabs = segments[0] === '(tabs)';
    if (!user && inTabs) {
      router.replace('/');
    } else if (user && !inTabs && segments[0] !== 'backup') {
      router.replace('/(tabs)/tasks');
    }
  }, [user, segments, isLoading]);

  const login = async (token: string, userData: User) => {
    await AsyncStorage.setItem('session_token', token);
    setUser(userData);
  };

  const logout = async () => {
    try { await apiFetch('/auth/logout', { method: 'POST' }); } catch {}
    await AsyncStorage.removeItem('session_token');
    setUser(null);
  };

  const updateUser = (userData: User) => setUser(userData);

  return (
    <AuthContext.Provider value={{ user, isLoading, login, logout, updateUser, apiFetch }}>
      {children}
    </AuthContext.Provider>
  );
}

export const useAuth = () => useContext(AuthContext);
