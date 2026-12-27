"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

export default function RelatoriosRedirectPage() {
  const router = useRouter();

  useEffect(() => {
    router.replace("/planilhas?view=relatorios");
  }, [router]);

  return (
    <div className="p-6 text-sm text-[#718096]">
      Redirecionando para Planilhas → Relatórios...
    </div>
  );
}
