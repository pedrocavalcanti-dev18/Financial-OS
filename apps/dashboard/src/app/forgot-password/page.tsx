"use client";

import { useState } from "react";
import Link from "next/link";
import { KeyRound } from "lucide-react";
import { AuthPageShell } from "@/components/auth-page-shell";
import { PublicOnly } from "@/components/auth-gate";
import { Button } from "@/components/ui/button";
import { Field, FormAlert, inputClass } from "@/components/ui/form";
import { forgotPassword } from "@/lib/finance-api";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [sentMessage, setSentMessage] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    const cleanEmail = email.trim().toLowerCase();
    if (!EMAIL_RE.test(cleanEmail)) {
      setError("Informe um e-mail válido.");
      return;
    }
    setSubmitting(true);
    try {
      const response = await forgotPassword(cleanEmail);
      setSentMessage(response.message);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Não foi possível solicitar a recuperação de senha."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <PublicOnly>
      <AuthPageShell
        title="Recuperar senha"
        subtitle="Enviaremos por e-mail um link de uso único para redefinir sua senha. Por segurança, a resposta é a mesma para qualquer e-mail informado."
        footer={
          <>
            Lembrou a senha?{" "}
            <Link
              href="/login"
              className="font-medium text-[#16A36A] hover:text-[#16A36A]/80"
            >
              Voltar ao login
            </Link>
          </>
        }
      >
        {error && (
          <div className="mb-4">
            <FormAlert variant="error">{error}</FormAlert>
          </div>
        )}
        {sentMessage && (
          <div className="mb-4">
            <FormAlert variant="success">{sentMessage}</FormAlert>
          </div>
        )}
        <form onSubmit={handleSubmit} className="space-y-4">
          <Field label="E-mail" htmlFor="forgot-email">
            <input
              id="forgot-email"
              type="email"
              autoComplete="email"
              required
              className={inputClass}
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="voce@empresa.com"
            />
          </Field>
          <Button
            type="submit"
            variant="emerald"
            className="w-full"
            disabled={submitting || !email}
          >
            <KeyRound className="mr-2 h-4 w-4" />
            {submitting ? "Solicitando..." : "Enviar link de redefinição"}
          </Button>
        </form>
      </AuthPageShell>
    </PublicOnly>
  );
}
