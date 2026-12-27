"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { CheckCircle2, LockKeyhole } from "lucide-react";
import { AuthPageShell } from "@/components/auth-page-shell";
import { Button } from "@/components/ui/button";
import { Field, FormAlert, inputClass } from "@/components/ui/form";
import { resetPassword } from "@/lib/finance-api";

function validatePassword(password: string): string | null {
  if (password.length < 10) return "A senha deve ter pelo menos 10 caracteres.";
  if (!/[A-Za-zÀ-ÿ]/.test(password)) return "A senha deve conter pelo menos uma letra.";
  if (!/\d/.test(password)) return "A senha deve conter pelo menos um número.";
  if (/\s/.test(password)) return "A senha não pode conter espaços em branco.";
  return null;
}

export default function ResetPasswordPage() {
  const [token, setToken] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [success, setSuccess] = useState<string | null>(null);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    setToken(params.get("token") ?? "");
    setEmail(params.get("email") ?? "");
  }, []);

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    if (!token) {
      setError("Token de redefinição ausente ou inválido.");
      return;
    }
    const passwordError = validatePassword(password);
    if (passwordError) {
      setError(passwordError);
      return;
    }
    if (password !== confirmation) {
      setError("A confirmação de senha não coincide.");
      return;
    }
    setSubmitting(true);
    try {
      const response = await resetPassword(token, password, confirmation);
      setSuccess(response.message);
      setPassword("");
      setConfirmation("");
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "Não foi possível redefinir a senha."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <AuthPageShell
      title="Redefinir senha"
      subtitle="Crie uma nova senha forte para sua conta. O link é de uso único e expira; todas as sessões anteriores serão revogadas."
      footer={
        <>
          <Link
            href="/login"
            className="font-medium text-[#16A36A] hover:text-[#16A36A]/80"
          >
            Voltar ao login
          </Link>
          <span className="mx-2 text-[#1B2A38]/25">·</span>
          <Link href="/forgot-password" className="hover:text-[#1B2A38]">
            Solicitar novo link
          </Link>
        </>
      }
    >
      {email && (
        <p className="mb-4 text-xs text-[#718096]">
          Redefinindo a senha de <span className="text-[#1B2A38]">{email}</span>
        </p>
      )}
      {error && (
        <div className="mb-4">
          <FormAlert variant="error">{error}</FormAlert>
        </div>
      )}
      {success ? (
        <div className="space-y-4">
          <FormAlert variant="success">
            <div className="flex items-start gap-2.5">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{success}</span>
            </div>
          </FormAlert>
          <Link href="/login" className="block">
            <Button variant="emerald" className="w-full">
              Entrar com a nova senha
            </Button>
          </Link>
        </div>
      ) : (
        <form onSubmit={handleSubmit} className="space-y-4">
          {!token && (
            <FormAlert variant="warning">
              Nenhum token encontrado no link. Solicite uma nova recuperação de
              senha.
            </FormAlert>
          )}
          <Field
            label="Nova senha"
            htmlFor="reset-password"
            hint="Mínimo de 10 caracteres, com letra e número."
          >
            <input
              id="reset-password"
              type="password"
              autoComplete="new-password"
              required
              minLength={10}
              className={inputClass}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              placeholder="Nova senha"
            />
          </Field>
          <Field label="Confirmar nova senha" htmlFor="reset-confirmation">
            <input
              id="reset-confirmation"
              type="password"
              autoComplete="new-password"
              required
              minLength={10}
              className={inputClass}
              value={confirmation}
              onChange={(event) => setConfirmation(event.target.value)}
              placeholder="Repita a nova senha"
            />
          </Field>
          <Button
            type="submit"
            variant="emerald"
            className="w-full"
            disabled={submitting || !token || !password || !confirmation}
          >
            <LockKeyhole className="mr-2 h-4 w-4" />
            {submitting ? "Redefinindo..." : "Redefinir senha"}
          </Button>
        </form>
      )}
    </AuthPageShell>
  );
}
