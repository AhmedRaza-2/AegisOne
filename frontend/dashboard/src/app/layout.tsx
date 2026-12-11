import type { Metadata } from "next";
import "./globals.css";
import { AuthProvider } from "@/lib/auth-context";

export const metadata: Metadata = {
  title: "AegisOne — AI-Powered Phishing Prevention",
  description: "In-house multi-channel phishing detection and prevention platform powered by AI. Protect your organization across email, browser, URLs, and attachments.",
  keywords: ["phishing", "cybersecurity", "AI", "detection", "prevention", "email security"],
};

import { ToastContainer } from "@/components/ui/toast";

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script
          dangerouslySetInnerHTML={{
            __html: `
              try {
                const saved = localStorage.getItem('aegis_theme');
                if (saved === 'dark' || (!saved && window.matchMedia('(prefers-color-scheme: dark)').matches)) {
                  document.documentElement.classList.add('dark');
                } else {
                  document.documentElement.classList.remove('dark');
                }
              } catch (_) {}
              // Where this dashboard's API is (same rule as getApiBaseUrl in lib/api.ts). The AegisOne extension
              // reads it to find its server again after the server's address changes.
              try {
                var api = ${JSON.stringify((process.env.NEXT_PUBLIC_API_BASE || "").replace(/\/$/, ""))}
                  || (location.protocol === 'https:' ? 'https://' + location.hostname + ':8443' : 'http://' + location.hostname + ':8000');
                var m = document.createElement('meta');
                m.name = 'aegisone-api';
                m.content = api;
                document.head.appendChild(m);
              } catch (_) {}
            `,
          }}
        />
      </head>
      <body className="bg-surface-50 text-surface-900 dark:bg-surface-950 dark:text-white antialiased min-h-screen transition-colors duration-300">
        <AuthProvider>
          {children}
          <ToastContainer />
        </AuthProvider>
      </body>
    </html>
  );
}
