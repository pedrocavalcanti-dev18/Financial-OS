"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { CheckCircle2, MailCheck, RefreshCw } from "lucide-react";
import { AuthPageShell } from "@/components/auth-page-shell";
import { Button } from "@/components/ui/button";
import { Field, FormAlert, inputClass } from "@/components/ui/form";
import {
  FinanceApiError,
  resendVerification,
  verifyEmail,
} from "@/lib/finance-api";

const EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

export default function VerifyEmailPage() {
  const [email, setEmail] = useState("");
  const [delivery, setDelivery] = useState<string | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [resending, setResending] = useState(false);
  const [result, setResult] = useState<{
    message: string;
    role: string;
  } | null>(null);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    setEmail(params.get("email") ?? "");
    setDelivery(params.get("delivery"));
  }, []);

  const handleVerify = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);
    setNotice(null);
    const cleanEmail = email.trim().toLowerCase();
    if (!EMAIL_RE.test(cleanEmail)) {
      setError("Informe o e-mail usado no cadastro.");
      return;
    }
    if (!/^\d{6}$/.test(code)) {
      setError("Digite o código de 6 dígitos recebido por e-mail.");
      return;
    }
    setSubmitting(true);
    try {
      const response = await verifyEmail(cleanEmail, code);
      setResult({
        message: response.message,
        role: response.user.role,
      });
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Não foi possível confirmar o código."
      );
    } finally {
      setSubmitting(false);
    }
  };

  const handleResend = async () => {
    setError(null);
    setNotice(null);
    const cleanEmail = email.trim().toLowerCase();
    if (!EMAIL_RE.test(cleanEmail)) {
      setError("Informe o e-mail usado no cadastro para reenviar o código.");
      return;
    }
    setResending(true);
    try {
      const response = await resendVerification(cleanEmail);
      if (response.email_delivery === "dev_outbox") {
        setNotice(
          "Ambiente de desenvolvimento (SMTP não configurado): novo código gravado no outbox local."
        );
      } else {
        setNotice(response.message);
      }
    } catch (err) {
      setError(
        err instanceof FinanceApiError
          ? err.message
          : "Não foi possível reenviar o código."
      );
    } finally {
      setResending(false);
    }
  };

  return (
    <AuthPageShell
      title="Confirmar e-mail"
      subtitle="Digite o código de 6 dígitos enviado para o seu e-mail. O código é de uso único e expira conforme a configuração do servidor."
      footer={
        <>
          <Link
            href="/login"
            className="font-medium text-[#16A36A] hover:text-[#16A36A]/80"
          >
            Ir para o login
          </Link>
          <span className="mx-2 text-[#1B2A38]/25">·</span>
          <Link href="/register" className="hover:text-[#1B2A38]">
            Novo cadastro
          </Link>
        </>
      }
    >
      {delivery === "dev_outbox" && !result && (
        <div className="mb-4">
          <FormAlert variant="warning">
            Ambiente de desenvolvimento: SMTP não configurado. O código foi
            gravado no outbox local do servidor (não foi enviado por SMTP).
          </FormAlert>
        </div>
      )}
      {delivery === "smtp" && !result && (
        <div className="mb-4">
          <FormAlert variant="info">
            Se o cadastro estiver pendente, o código foi enviado por SMTP.
            Verifique também a pasta de spam.
          </FormAlert>
        </div>
      )}

      {result ? (
        <div className="space-y-4">
          <FormAlert variant="success">
            <div className="flex items-start gap-2.5">
              <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0" />
              <div>
                <p className="font-medium">{result.message}</p>
                <p className="mt-1 text-xs text-[#16A36A]/80">
                  Perfil atual: {result.role}
                </p>
              </div>
            </div>
          </FormAlert>
          <Link href="/login" className="block">
            <Button variant="emerald" className="w-full">
              Entrar na conta
            </Button>
          </Link>
        </div>
      ) : (
        <>
          {error && (
            <div className="mb-4">
              <FormAlert variant="error">{error}</FormAlert>
            </div>
          )}
          {notice && (
            <div className="mb-4">
              <FormAlert variant="success">{notice}</FormAlert>
            </div>
          )}
          <form onSubmit={handleVerify} className="space-y-4">
            <Field label="E-mail" htmlFor="verify-email">
              <input
                id="verify-email"
                type="email"
                autoComplete="email"
                required
                className={inputClass}
                value={email}
                onChange={(event) => setEmail(event.target.value)}
                placeholder="voce@empresa.com"
              />
            </Field>
            <Field label="Código de verificação" htmlFor="verify-code" hint="Seis dígitos numéricos.">
              <input
                id="verify-code"
                type="text"
                inputMode="numeric"
                autoComplete="one-time-code"
                pattern="[0-9]{6}"
                maxLength={6}
                required
                className={`${inputClass} text-center text-lg font-semibold tracking-[0.5em]`}
                value={code}
                onChange={(event) =>
                  setCode(event.target.value.replace(/\D/g, "").slice(0, 6))
                }
                placeholder="000000"
              />
            </Field>
            <Button
              type="submit"
              variant="emerald"
              className="w-full"
              disabled={submitting || code.length !== 6 || !email}
            >
              <MailCheck className="mr-2 h-4 w-4" />
              {submitting ? "Confirmando..." : "Confirmar e-mail"}
            </Button>
          </form>
          <div className="mt-4 flex items-center justify-center">
            <button
              type="button"
              onClick={() => void handleResend()}
              disabled={resending}
              className="inline-flex items-center gap-1.5 text-xs text-[#718096] transition-colors hover:text-[#16A36A] disabled:opacity-50"
            >
              <RefreshCw
                className={`h-3.5 w-3.5 ${resending ? "animate-spin" : ""}`}
              />
              {resending ? "Reenviando..." : "Reenviar código"}
            </button>
          </div>
        </>
      )}
    </AuthPageShell>
  );
}
