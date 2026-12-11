"use client";
import React, { createContext, useContext, useState, ReactNode, useEffect } from "react";
import { useRouter } from "next/navigation";
import { API_BASE } from "./api";
import { installAuthFetch, storeTokens, clearTokens } from "./session";
import { unlockChat, forgetLocalChatKey } from "@/lib/e2e-chat";

// Attach the signed-in token to every API call (and refresh it when it expires).
installAuthFetch();

export type Role = "employee" | "department_admin" | "manager" | "admin" | "super_admin" | "global_admin";

type AuthContextType = {
  user: any;
  login: (email: string, pass: string, requestedRole?: string) => Promise<{ success: boolean; role?: string; error?: string }>;
  logout: () => void;
  isLoading: boolean;
  theme: string;
  toggleTheme: () => void;
  fetchWithCache: (url: string, init?: RequestInit, ttlMs?: number) => Promise<any>;
  invalidateCache: (urlPrefix?: string) => void;
};

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<any>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [theme, setTheme] = useState("dark");
  const cacheRef = React.useRef<Map<string, { data: any; timestamp: number }>>(new Map());
  const router = useRouter();

  // Helper to set cookie
  const setCookie = (name: string, value: string, days = 7) => {
    if (typeof document === 'undefined') return;
    const expires = new Date(Date.now() + days * 864e5).toUTCString();
    document.cookie = `${name}=${encodeURIComponent(value)}; expires=${expires}; path=/; SameSite=Lax`;
  };

  // Helper to get cookie
  const getCookie = (name: string) => {
    if (typeof document === 'undefined') return null;
    const value = `; ${document.cookie}`;
    const parts = value.split(`; ${name}=`);
    if (parts.length === 2) {
      // A malformed cookie (left by an older version or another app on localhost) must never crash the session restore.
      try { return decodeURIComponent(parts.pop()?.split(';').shift() || ''); } catch { return null; }
    }
    return null;
  };

  // Helper to erase cookie
  const eraseCookie = (name: string) => {
    if (typeof document === 'undefined') return;
    document.cookie = `${name}=; Max-Age=-99999999; path=/;`;
  };

  // Clear client cache (e.g. after database setup execution)
  const invalidateCache = (urlPrefix?: string) => {
    if (!urlPrefix) {
      cacheRef.current.clear();
      return;
    }
    for (const key of cacheRef.current.keys()) {
      if (key.includes(urlPrefix)) {
        cacheRef.current.delete(key);
      }
    }
  };

  // Client-side SWR Cache Helper (Deduplicates & accelerates page navigation)
  const fetchWithCache = async (url: string, init?: RequestInit, ttlMs = 15000) => {
    const cached = cacheRef.current.get(url);
    const now = Date.now();
    if (cached && (now - cached.timestamp < ttlMs)) {
      return cached.data;
    }
    const res = await fetch(url, init);
    if (!res.ok) {
      throw new Error(`Fetch error: ${res.status}`);
    }
    const data = await res.json();
    cacheRef.current.set(url, { data, timestamp: now });
    return data;
  };

  useEffect(() => {
   // Whatever is in the browser (bad cookie, blocked storage, old format), the page must leave the loading state:
   // an exception here used to keep the shield spinner on screen forever.
   try {
    // 1. Restore Auth State from Cookies / LocalStorage
    const token = localStorage.getItem("aegis_access_token");
    const storedUserStr = getCookie("aegis_user") || localStorage.getItem("user");

    if (token && storedUserStr) {
      try {
        const parsedUser = JSON.parse(storedUserStr);
        setUser(parsedUser);
        // Guarantee synchronization across both storage mechanisms
        localStorage.setItem("aegis_access_token", token);
        localStorage.setItem("user", JSON.stringify(parsedUser));
        setCookie("aegis_user", JSON.stringify(parsedUser));

        // Background fetch to ensure we have the absolute latest user data (including ID)
        fetch(`${API_BASE}/auth/me`, {
          headers: { Authorization: `Bearer ${token}` }
        })
        .then(res => res.ok ? res.json() : null)
        .then(data => {
          if (data && data.id) {
            const updatedUser = { ...parsedUser, ...data };
            setUser(updatedUser);
            localStorage.setItem("user", JSON.stringify(updatedUser));
            setCookie("aegis_user", JSON.stringify(updatedUser));
          }
        })
        .catch(err => console.error("[AuthProvider] Failed to fetch latest user info:", err));
      } catch (e) {
        console.error("[AuthProvider] Error parsing session:", e);
      }
    }

    // 2. Restore Theme Preference
    const savedTheme = localStorage.getItem("aegis_theme") || "dark";
    setTheme(savedTheme);
    if (typeof document !== 'undefined') {
      if (savedTheme === "dark") {
        document.documentElement.classList.add('dark');
      } else {
        document.documentElement.classList.remove('dark');
      }
    }
   } catch (e) {
    console.error("[AuthProvider] Could not restore the session, continuing signed out:", e);
   } finally {
    setIsLoading(false);
   }
  }, []);

  // Listen for aegis-user-login event dispatched by the setup page's auto-login
  // so the auth guard in dashboard/layout.tsx can see the user immediately
  useEffect(() => {
    const handleLoginEvent = () => {
      const token = localStorage.getItem("aegis_access_token");
      const storedUserStr = localStorage.getItem("user");
      if (token && storedUserStr) {
        try {
          const parsedUser = JSON.parse(storedUserStr);
          setUser(parsedUser);
        } catch (_) { }
      }
    };
    window.addEventListener('aegis-user-login', handleLoginEvent);
    return () => window.removeEventListener('aegis-user-login', handleLoginEvent);
  }, []);

  // The API no longer accepts our token (expired and could not be refreshed, password changed
  // elsewhere, account disabled...): sign out cleanly instead of showing broken pages.
  useEffect(() => {
    const onExpired = () => {
      setUser(null);
      cacheRef.current.clear();
      clearTokens();
      eraseCookie("aegis_user");
      try { window.dispatchEvent(new CustomEvent("aegis-user-logout")); } catch (_) { }
      if (!window.location.pathname.startsWith("/login")) router.push("/login");
    };
    window.addEventListener("aegis-session-expired", onExpired);
    return () => window.removeEventListener("aegis-session-expired", onExpired);
  }, [router]);

  const toggleTheme = () => {
    setTheme(prev => {
      const next = prev === "dark" ? "light" : "dark";
      localStorage.setItem("aegis_theme", next);
      if (typeof document !== 'undefined') {
        if (next === "dark") {
          document.documentElement.classList.add('dark');
        } else {
          document.documentElement.classList.remove('dark');
        }
      }
      return next;
    });
  };

  const login = async (email: string, pass: string, requestedRole?: string) => {
    try {
      const response = await fetch(`${API_BASE}/auth/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, password: pass }),
      });
      const data = await response.json();
      if (!response.ok) {
        return { success: false, error: data.detail || "Invalid credentials" };
      }
      const token = data.access_token;
      const userRole = data.role || requestedRole || "employee";
      const loggedUser = {
        id: data.id,
        email: email,
        full_name: data.full_name || email.split("@")[0],
        role: userRole,
        department: data.department || "General",
        organization_id: data.organization_id || "org_default"
      };
      storeTokens(token, data.refresh_token);
      // Open (or create) this user's end-to-end chat key while the password is at hand, so chat works
      // straight away in this browser, whatever address the dashboard was opened on. Done BEFORE the user is
      // set: setting it redirects to the dashboard, and a reload at that moment would cut the key setup short.
      await Promise.race([unlockChat(pass, true), new Promise(r => setTimeout(r, 8000))]).catch(() => {});
      setUser(loggedUser);
      localStorage.setItem("user", JSON.stringify(loggedUser));
      setCookie("aegis_user", JSON.stringify(loggedUser));
      // Notify the browser extension content script about the new login
      // so it can sync user_email to chrome.storage.local immediately
      try {
        window.dispatchEvent(new CustomEvent("aegis-user-login", { detail: { email: loggedUser.email, access_token: token, refresh_token: data.refresh_token } }));
      } catch (_) {}
      return { success: true, role: userRole };
    } catch (e) {
      return { success: false, error: "Network error logging in" };
    }
  };

  const logout = () => {
    setUser(null);
    cacheRef.current.clear();
    forgetLocalChatKey();   // the password restores it at the next sign-in
    clearTokens();
    eraseCookie("aegis_user");
    // Notify the browser extension to clear its cached user email
    try {
      window.dispatchEvent(new CustomEvent("aegis-user-logout"));
    } catch (_) {}
    router.push("/login");
  };

  return (
    <AuthContext.Provider value={{ user, login, logout, isLoading, theme, toggleTheme, fetchWithCache, invalidateCache }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used within an AuthProvider");
  return context;
}

