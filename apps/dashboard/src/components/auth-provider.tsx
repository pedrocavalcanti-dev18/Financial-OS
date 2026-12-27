"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  FINANCE_AUTH_EVENT,
  financeLogin,
  financeLogout,
  getFinanceMe,
  type FinanceUser,
} from "@/lib/finance-api";

interface AuthContextValue {
  user: FinanceUser | null;
  ready: boolean;
  avatarVersion: number;
  login(email: string, password: string): Promise<void>;
  logout(): Promise<void>;
  refreshUser(): Promise<void>;
  setUserData(next: FinanceUser): void;
  bumpAvatarVersion(): void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<FinanceUser | null>(null);
  const [ready, setReady] = useState(false);
  const [avatarVersion, setAvatarVersion] = useState(0);
  const userRef = useRef<FinanceUser | null>(null);
  userRef.current = user;

  const sync = useCallback(async () => {
    try {
      const me = await getFinanceMe();
      setUser(me);
    } catch {
      setUser(null);
    } finally {
      setReady(true);
    }
  }, []);

  useEffect(() => {
    void sync();
    const onAuthEvent = () => {
      if (userRef.current) void sync();
    };
    const onFocus = () => {
      if (userRef.current) void sync();
    };
    window.addEventListener(FINANCE_AUTH_EVENT, onAuthEvent);
    window.addEventListener("focus", onFocus);
    return () => {
      window.removeEventListener(FINANCE_AUTH_EVENT, onAuthEvent);
      window.removeEventListener("focus", onFocus);
    };
  }, [sync]);

  const login = useCallback(async (email: string, password: string) => {
    const result = await financeLogin(email, password);
    setUser(result.user);
    setAvatarVersion((v) => v + 1);
    setReady(true);
  }, []);

  const logout = useCallback(async () => {
    try {
      await financeLogout();
    } finally {
      setUser(null);
      setReady(true);
    }
  }, []);

  const refreshUser = useCallback(async () => {
    await sync();
  }, [sync]);

  const setUserData = useCallback((next: FinanceUser) => {
    setUser(next);
  }, []);

  const bumpAvatarVersion = useCallback(() => {
    setAvatarVersion((v) => v + 1);
  }, []);

  const value = useMemo(
    () => ({
      user,
      ready,
      avatarVersion,
      login,
      logout,
      refreshUser,
      setUserData,
      bumpAvatarVersion,
    }),
    [user, ready, avatarVersion, login, logout, refreshUser, setUserData, bumpAvatarVersion]
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth deve ser usado dentro de AuthProvider");
  }
  return ctx;
}
