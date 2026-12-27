import type { Metadata } from "next";
import { Inter } from "next/font/google";
import "./globals.css";
import { Providers } from "@/components/providers";
import { AuthProvider } from "@/components/auth-provider";
import { WorkspaceProvider } from "@/components/workspace-provider";
import { ThemeProvider } from "@/components/theme-provider";
import { AppLayout } from "@/components/app-layout";

const inter = Inter({ subsets: ["latin"], variable: "--font-inter" });

export const metadata: Metadata = {
  title: "Finance OS - Gestão Financeira",
  description:
    "Finance OS — Gestão financeira, comprovantes, lançamentos, planilhas online e pagamentos parcelados",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="pt-BR" suppressHydrationWarning>
      <body
        className={`${inter.variable} font-sans antialiased bg-[#F5F7F9] text-[#1B2A38] selection:bg-[#1B2A38] selection:text-white`}
      >
        <Providers>
          <AuthProvider>
            <WorkspaceProvider>
              <ThemeProvider>
                <AppLayout>{children}</AppLayout>
              </ThemeProvider>
            </WorkspaceProvider>
          </AuthProvider>
        </Providers>
      </body>
    </html>
  );
}
