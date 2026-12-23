import React, { createContext, useContext, useState } from 'react';
import { apiClient, extractErrorMessage, setAuthToken } from '../services/api';
import type { User } from '../types';

interface Toast {
  id: number;
  message: string;
  type: 'success' | 'error' | 'info';
}

interface AuthContextValue {
  user: User | null;
  token: string | null;
  toasts: Toast[];
  notify: (message: string, type?: Toast['type']) => void;
  dismissToast: (id: number) => void;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [toasts, setToasts] = useState<Toast[]>([]);

  function notify(message: string, type: Toast['type'] = 'info') {
    const id = Date.now() + Math.random();
    setToasts((prev) => [...prev, { id, message, type }]);
    setTimeout(() => setToasts((prev) => prev.filter((t) => t.id !== id)), 4500);
  }

  function dismissToast(id: number) {
    setToasts((prev) => prev.filter((t) => t.id !== id));
  }

  async function login(email: string, password: string) {
    try {
      const { data } = await apiClient.post('/auth/login', { email, password });
      setAuthToken(data.access_token);
      setToken(data.access_token);
      setUser(data.user);
      notify(`Signed in as ${data.user.name} (${data.user.role})`, 'success');
    } catch (err) {
      const msg = extractErrorMessage(err);
      notify(msg, 'error');
      throw err;
    }
  }

  async function logout() {
    try {
      if (token) await apiClient.post('/auth/logout');
    } catch {
      // Ignore network errors on logout
    } finally {
      setAuthToken(null);
      setToken(null);
      setUser(null);
    }
  }

  return (
    <AuthContext.Provider value={{ user, token, toasts, notify, dismissToast, login, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
