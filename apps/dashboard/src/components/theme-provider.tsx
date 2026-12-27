"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { useAuth } from "@/components/auth-provider";
import { updateMyProfile, type ThemePreference } from "@/lib/finance-api";

interface ThemeContextValue {
  theme: ThemePreference;
  saving: boolean;
  setTheme(next: ThemePreference): Promise<void>;
  toggleTheme(): Promise<void>;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);

function applyDomTheme(theme: ThemePreference) {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  if (theme === "dark") {
    root.classList.add("dark");
  } else {
    root.classList.remove("dark");
  }
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const { user, setUserData } = useAuth();
  const [theme, setThemeState] = useState<ThemePreference>("light");
  const [saving, setSaving] = useState(false);

  // Sincroniza o tema sempre que o usuário autenticado muda (isolado por conta)
  useEffect(() => {
    if (!user) {
      setThemeState("light");
      applyDomTheme("light");
      return;
    }
    const preferred: ThemePreference =
      user.theme_preference === "dark" ? "dark" : "light";
    setThemeState(preferred);
    applyDomTheme(preferred);
    try {
      window.localStorage.setItem(`finance_theme_${user.id}`, preferred);
    } catch {
      // ignora erro de storage
    }
  }, [user?.id, user?.theme_preference]);

  const setTheme = useCallback(
    async (next: ThemePreference) => {
      setThemeState(next);
      applyDomTheme(next);
      if (!user) return;
      try {
        window.localStorage.setItem(`finance_theme_${user.id}`, next);
      } catch {
        // ignora erro de storage
      }
      setSaving(true);
      try {
        const updated = await updateMyProfile({ theme_preference: next });
        setUserData(updated);
      } catch {
        // mantém experiência fluida caso ocorra falha transitória
      } finally {
        setSaving(false);
      }
    },
    [user, setUserData]
  );

  const toggleTheme = useCallback(async () => {
    const next: ThemePreference = theme === "dark" ? "light" : "dark";
    await setTheme(next);
  }, [theme, setTheme]);

  const value = useMemo(
    () => ({ theme, saving, setTheme, toggleTheme }),
    [theme, saving, setTheme, toggleTheme]
  );

  return (
    <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
  );
}

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext);
  if (!ctx) {
    throw new Error("useTheme deve ser usado dentro de ThemeProvider");
  }
  return ctx;
}
