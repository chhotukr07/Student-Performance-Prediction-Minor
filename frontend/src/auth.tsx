import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { api, setAccessToken } from "./api";

export type User = { id: number; name: string; email: string; role: "user" | "admin"; is_active: boolean };
type AuthContextValue = { user: User | null; loading: boolean; login: (email: string, password: string) => Promise<User>; register: (name: string, email: string, password: string) => Promise<void>; logout: () => Promise<void>; refresh: () => Promise<void> };
const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const navigate = useNavigate();
  const refresh = useCallback(async () => {
    try {
      const data = await api<{ access_token: string }>("/api/auth/refresh", { method: "POST" });
      setAccessToken(data.access_token);
      const me = await api<User>("/api/me");
      setUser(me);
    } catch { setAccessToken(null); setUser(null); }
    finally { setLoading(false); }
  }, []);
  useEffect(() => { void refresh(); }, [refresh]);
  useEffect(() => {
    const expire = () => { setAccessToken(null); setUser(null); navigate("/login", { replace: true }); };
    window.addEventListener("auth:expired", expire);
    return () => window.removeEventListener("auth:expired", expire);
  }, [navigate]);

  const login = async (email: string, password: string) => {
    const data = await api<{ access_token: string; user: User }>("/api/auth/login", { method: "POST", body: JSON.stringify({ email, password }) });
    setAccessToken(data.access_token); setUser(data.user); return data.user;
  };
  const register = async (name: string, email: string, password: string) => {
    await api("/api/auth/register", { method: "POST", body: JSON.stringify({ name, email, password }) });
  };
  const logout = async () => {
    try { await api("/api/auth/logout", { method: "POST" }); } finally { setAccessToken(null); setUser(null); }
  };
  const value = useMemo(() => ({ user, loading, login, register, logout, refresh }), [user, loading, refresh]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}
export function useAuth() {
  const value = useContext(AuthContext);
  if (!value) throw new Error("useAuth must be used within AuthProvider");
  return value;
}
