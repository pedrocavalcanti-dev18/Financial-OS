"use client";

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { UserPlus } from "lucide-react";
import { AuthPageShell } from "@/components/auth-page-shell";
import { PublicOnly } from "@/components/auth-gate";
import { Button } from "@/components/ui/button";
import { Field, FormAlert, inputClass } from "@/components/ui/form";
import {
  FinanceApiError,
  registerAccount,
} from "@/lib/finance-api";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function validatePassword(password: string): string | null {
  if (password.length < 10) return "A senha deve ter pelo menos 10 caracteres.";
  if (!/[A-Za-zÀ-ÿ]/.test(password)) return "A senha deve conter pelo menos uma letra.";
  if (!/\d/.test(password)) return "A senha deve conter pelo menos um número.";
  if (/\s/.test(password)) return "A senha não pode conter espaços em branco.";
  return null;
}

export default function RegisterPage() {
  const router = useRouter();
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [acceptTerms, setAcceptTerms] = useState(false);
  const [acceptPrivacy, setAcceptPrivacy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    const cleanName = name.trim();
    const cleanEmail = email.trim().toLowerCase();
    if (cleanName.length < 2) {
      setError("Informe seu nome completo.");
      return;
    }
    if (!EMAIL_RE.test(cleanEmail)) {
      setError("Informe um e-mail válido.");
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
    if (!acceptTerms || !acceptPrivacy) {
      setError("É necessário aceitar os Termos de Uso e a Política de Privacidade.");
      return;
    }
    setSubmitting(true);
    try {
      const result = await registerAccount({
        name: cleanName,
        email: cleanEmail,
        password,
        password_confirmation: confirmation,
        accept_terms: acceptTerms,
        accept_privacy: acceptPrivacy,
      });
      const query = new URLSearchParams({
        email: result.email,
        delivery: result.email_delivery,
      });
      router.push(`/verify-email?${query.toString()}`);
    } catch (err) {
      if (err instanceof FinanceApiError) {
        setError(err.message);
      } else {
        setError(err instanceof Error ? err.message : "Erro ao criar conta");
      }
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <PublicOnly>
      <AuthPageShell
        title="Criar conta"
        subtitle="Cadastre-se para enviar e organizar comprovantes PIX. A conta só é ativada após a confirmação do e-mail."
        footer={
          <>
            Já possui conta?{" "}
            <Link
              href="/login"
              className="font-medium text-[#16A36A] hover:text-[#16A36A]/80"
            >
              Entrar
            </Link>
          </>
        }
        wide
      >
        {error && (
          <div className="mb-4">
            <FormAlert variant="error">{error}</FormAlert>
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-4">
          <Field label="Nome completo" htmlFor="register-name">
            <input
              id="register-name"
              type="text"
              autoComplete="name"
              required
              maxLength={160}
              className={inputClass}
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="Seu nome completo"
            />
          </Field>
          <Field label="E-mail" htmlFor="register-email" hint="Você receberá um código de 6 dígitos para confirmar o endereço.">
            <input
              id="register-email"
              type="email"
              autoComplete="email"
              required
              className={inputClass}
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              placeholder="voce@empresa.com"
            />
          </Field>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field
              label="Senha"
              htmlFor="register-password"
              hint="Mínimo de 10 caracteres, com letra e número."
            >
              <input
                id="register-password"
                type="password"
                autoComplete="new-password"
                required
                minLength={10}
                className={inputClass}
                value={password}
                onChange={(event) => setPassword(event.target.value)}
                placeholder="Crie uma senha forte"
              />
            </Field>
            <Field label="Confirmar senha" htmlFor="register-confirmation">
              <input
                id="register-confirmation"
                type="password"
                autoComplete="new-password"
                required
                minLength={10}
                className={inputClass}
                value={confirmation}
                onChange={(event) => setConfirmation(event.target.value)}
                placeholder="Repita a senha"
              />
            </Field>
          </div>

          <div className="space-y-2.5 rounded-lg border border-border/60 bg-[#F5F7F9] p-3.5">
            <label className="flex cursor-pointer items-start gap-2.5 text-xs leading-relaxed text-[#263B4D]">
              <input
                type="checkbox"
                checked={acceptTerms}
                onChange={(event) => setAcceptTerms(event.target.checked)}
                className="mt-0.5 h-4 w-4 shrink-0 accent-emerald-dark"
              />
              <span>
                Li e aceito os{" "}
                <span className="font-medium text-[#16A36A]">
                  Termos de Uso
                </span>{" "}
                do Finance PIX.
              </span>
            </label>
            <label className="flex cursor-pointer items-start gap-2.5 text-xs leading-relaxed text-[#263B4D]">
              <input
                type="checkbox"
                checked={acceptPrivacy}
                onChange={(event) => setAcceptPrivacy(event.target.checked)}
                className="mt-0.5 h-4 w-4 shrink-0 accent-emerald-dark"
              />
              <span>
                Li e aceito a{" "}
                <span className="font-medium text-[#16A36A]">
                  Política de Privacidade
                </span>{" "}
                e o tratamento dos meus dados para operação da conta.
              </span>
            </label>
          </div>

          <Button
            type="submit"
            variant="emerald"
            className="w-full"
            disabled={
              submitting ||
              !name ||
              !email ||
              !password ||
              !confirmation ||
              !acceptTerms ||
              !acceptPrivacy
            }
          >
            <UserPlus className="mr-2 h-4 w-4" />
            {submitting ? "Criando conta..." : "Criar conta"}
          </Button>
        </form>
      </AuthPageShell>
    </PublicOnly>
  );
}
