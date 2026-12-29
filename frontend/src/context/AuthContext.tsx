import React, { createContext, useContext, useState } from 'react';
import { apiClient, extractErrorMessage, setAuthToken } from '../services/api';
import type { User } from '../types';

interface Toast {
  id: number;
  message: string;
  type: 'success' | 'error' | 'info';
}

interface SessionPopup {
  title: string;
  message: string;
  kind: 'login' | 'logout';
}

interface AuthContextValue {
  user: User | null;
  token: string | null;
  toasts: Toast[];
  sessionPopup: SessionPopup | null;
  dismissSessionPopup: () => void;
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
  const [sessionPopup, setSessionPopup] = useState<SessionPopup | null>(null);

  function dismissSessionPopup() {
    setSessionPopup(null);
  }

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
      if (data.user?.role === 'EMPLOYEE') {
        setSessionPopup({
          title: 'Logged In Successfully',
          message: `Welcome, ${data.user.name}. You logged in at ${new Date().toLocaleTimeString()}.`,
          kind: 'login',
        });
      }
      notify(`Signed in as ${data.user.name} (${data.user.role})`, 'success');
    } catch (err) {
      const msg = extractErrorMessage(err);
      notify(msg, 'error');
      throw err;
    }
  }

  async function logout() {
    const wasEmployee = user?.role === 'EMPLOYEE';
    const empName = user?.name || 'Employee';
    try {
      if (token) await apiClient.post('/auth/logout');
    } catch {
      // Ignore network errors on logout
    } finally {
      setAuthToken(null);
      setToken(null);
      setUser(null);
      if (wasEmployee) {
        setSessionPopup({
          title: 'Logged Out Successfully',
          message: `${empName}, you logged out at ${new Date().toLocaleTimeString()}.`,
          kind: 'logout',
        });
      }
    }
  }

  return (
    <AuthContext.Provider value={{ user, token, toasts, sessionPopup, dismissSessionPopup, notify, dismissToast, login, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
