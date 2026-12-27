"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowLeft, ShieldCheck } from "lucide-react";
import { AuthPageShell } from "@/components/auth-page-shell";
import { PublicOnly } from "@/components/auth-gate";
import { useAuth } from "@/components/auth-provider";
import { Button } from "@/components/ui/button";
import { Field, FormAlert, inputClass } from "@/components/ui/form";

export default function LoginPage() {
  const { login } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    if (!email.trim() || !password) {
      setError("Informe e-mail e senha.");
      return;
    }
    setSubmitting(true);
    try {
      await login(email.trim(), password);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Falha na autenticação");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <PublicOnly>
      <AuthPageShell
        title="Entrar"
        subtitle="Autentique-se para acessar o Finance OS."
        footer={
          <div className="space-y-2">
            <div>
              Ainda não tem conta?{" "}
              <Link
                href="/register"
                className="font-semibold text-[#1B2A38] hover:underline"
              >
                Criar conta
              </Link>
            </div>
            <div>
              <Link
                href="/"
                className="inline-flex items-center gap-1.5 text-xs font-medium text-[#718096] hover:text-[#1B2A38]"
              >
                <ArrowLeft className="h-3.5 w-3.5" />
                Voltar à página inicial
              </Link>
            </div>
          </div>
        }
      >
        {error && (
          <div className="mb-4">
            <FormAlert variant="error">{error}</FormAlert>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <Field label="E-mail" htmlFor="login-email">
            <input
              id="login-email"
              type="email"
              autoComplete="email"
              required
              className={inputClass}
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="voce@empresa.com"
            />
          </Field>
          <Field label="Senha" htmlFor="login-password">
            <input
              id="login-password"
              type="password"
              autoComplete="current-password"
              required
              className={inputClass}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              placeholder="Sua senha"
            />
          </Field>
          <div className="flex justify-end">
            <Link
              href="/forgot-password"
              className="text-xs text-[#718096] transition-colors hover:text-[#1B2A38]"
            >
              Esqueceu sua senha?
            </Link>
          </div>
          <Button
            type="submit"
            variant="emerald"
            className="w-full"
            disabled={submitting || !email || !password}
          >
            <ShieldCheck className="mr-2 h-4 w-4" />
            {submitting ? "Entrando..." : "Entrar"}
          </Button>
        </form>

        <div className="mt-5 rounded-xl border border-[#E1E7EC] bg-[#F5F7F9] p-3">
          <p className="text-[11px] leading-relaxed text-[#718096]">
            Novas contas precisam confirmar o e-mail com código de 6 dígitos
            antes do primeiro acesso.
          </p>
        </div>
      </AuthPageShell>
    </PublicOnly>
  );
}
