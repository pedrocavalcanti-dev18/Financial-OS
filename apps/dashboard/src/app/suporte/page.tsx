"use client";

import Link from "next/link";
import { BookOpen, LifeBuoy, MessageSquare, ShieldCheck } from "lucide-react";
import { Card } from "@/components/ui/card";

export default function SuportePage() {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-[#1B2A38]">
          Suporte
        </h1>
        <p className="mt-1 text-sm text-[#718096]">
          Central de apoio e informações de atendimento do Finance OS.
        </p>
      </div>

      <div className="grid gap-5 md:grid-cols-2">
        <Card className="p-6">
          <div className="mb-4 flex items-center gap-3">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#EAF0F3] text-[#1B2A38]">
              <LifeBuoy className="h-5 w-5" />
            </span>
            <div>
              <h2 className="text-base font-bold text-[#1B2A38]">
                Canais de atendimento
              </h2>
              <p className="text-xs text-[#718096]">
                Estrutura preparada para integração de atendimento
              </p>
            </div>
          </div>
          <p className="text-sm leading-relaxed text-[#718096]">
            Os canais oficiais de contato e abertura de chamados ainda não foram
            configurados neste ambiente. Quando forem definidos pela equipe
            responsável, aparecerão automaticamente nesta seção.
          </p>
        </Card>

        <Card className="p-6">
          <div className="mb-4 flex items-center gap-3">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#EAF0F3] text-[#1B2A38]">
              <BookOpen className="h-5 w-5" />
            </span>
            <div>
              <h2 className="text-base font-bold text-[#1B2A38]">
                Guias rápidos do sistema
              </h2>
              <p className="text-xs text-[#718096]">
                Principais fluxos do Finance OS
              </p>
            </div>
          </div>
          <ul className="space-y-2.5 text-sm text-[#1B2A38]">
            <li className="rounded-xl border border-[#E1E7EC] bg-[#F5F7F9] px-3.5 py-2.5">
              <strong>Comprovantes:</strong> envie PNG, JPG ou PDF, revise os
              dados extraídos e confirme o lançamento.
            </li>
            <li className="rounded-xl border border-[#E1E7EC] bg-[#F5F7F9] px-3.5 py-2.5">
              <strong>Planilhas online:</strong> consulte seus lançamentos e
              parcelas por mês em tempo real ou exporte para Excel (.xlsx).
            </li>
            <li className="rounded-xl border border-[#E1E7EC] bg-[#F5F7F9] px-3.5 py-2.5">
              <strong>Personalização:</strong> altere nome de exibição, foto de
              perfil e tema claro/escuro em{" "}
              <Link
                href="/configuracoes?tab=conta"
                className="font-semibold underline"
              >
                Configurações
              </Link>
              .
            </li>
          </ul>
        </Card>
      </div>

      <Card className="p-6">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-[#EAF0F3] text-[#1B2A38]">
              <ShieldCheck className="h-5 w-5" />
            </span>
            <div>
              <h2 className="text-sm font-bold text-[#1B2A38]">
                Diagnóstico e status da operação
              </h2>
              <p className="text-xs text-[#718096]">
                Verifique a disponibilidade da API financeira e do banco de dados.
              </p>
            </div>
          </div>
          <Link
            href="/configuracoes?tab=sistema"
            className="inline-flex items-center gap-2 rounded-xl bg-[#1B2A38] px-4 py-2.5 text-xs font-semibold text-white hover:bg-[#263B4D]"
          >
            <MessageSquare className="h-4 w-4" />
            Ver status do sistema
          </Link>
        </div>
      </Card>
    </div>
  );
}
