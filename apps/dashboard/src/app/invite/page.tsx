"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { acceptWorkspaceInvitation } from "@/lib/finance-api";
import { useWorkspace } from "@/components/workspace-provider";

export default function InviteAcceptPage() {
  const router = useRouter();
  const { refreshWorkspaces, switchWorkspace } = useWorkspace();
  const [tokenOrCode, setTokenOrCode] = React.useState("");
  const [statusMsg, setStatusMsg] = React.useState<string | null>(null);
  const [error, setError] = React.useState<string | null>(null);
  const [busy, setBusy] = React.useState(false);

  React.useEffect(() => {
    if (typeof window !== "undefined") {
      const params = new URLSearchParams(window.location.search);
      const token = params.get("token") ?? params.get("code");
      if (token) setTokenOrCode(token);
    }
  }, []);

  const handleAccept = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!tokenOrCode.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const res = await acceptWorkspaceInvitation(tokenOrCode.trim());
      setStatusMsg(res.message);
      await refreshWorkspaces();
      await switchWorkspace(res.workspace.id);
      router.push("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Convite inválido ou expirado");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto w-full max-w-md px-4 py-6">
      <div className="space-y-4 rounded-2xl border border-[#E1E7EC] bg-white p-6 shadow-sm">
        <h1 className="text-xl font-bold text-[#1B2A38]">Aceitar Convite de Workspace</h1>
        <p className="text-sm text-[#718096]">
          Confirme o token do link ou código de convite para entrar no grupo empresarial.
        </p>
        {statusMsg && (
          <div className="rounded-xl border border-[#16A36A]/30 bg-[#E8F7F0] p-3 text-sm font-medium text-[#0F7A4F]">
            {statusMsg}
          </div>
        )}
        {error && (
          <div className="rounded-xl border border-[#E05265]/30 bg-[#FDECEE] p-3 text-sm font-medium text-[#B91C32]">
            {error}
          </div>
        )}
        <form onSubmit={handleAccept} className="space-y-3">
          <input
            type="text"
            value={tokenOrCode}
            onChange={(e) => setTokenOrCode(e.target.value)}
            placeholder="Token ou código XXXX-XXXX-XXXX"
            className="w-full rounded-xl border border-[#E1E7EC] bg-[#F5F7F9] px-3 py-2 text-sm text-[#1B2A38] placeholder:text-[#718096] outline-none focus:border-[#263B4D] focus:bg-white"
            required
          />
          <button
            type="submit"
            disabled={busy}
            className="w-full rounded-xl bg-[#1B2A38] px-4 py-2.5 text-sm font-semibold text-white hover:bg-[#263B4D] disabled:opacity-50"
          >
            {busy ? "Validando..." : "Aceitar e Entrar"}
          </button>
        </form>
      </div>
    </div>
  );
}
