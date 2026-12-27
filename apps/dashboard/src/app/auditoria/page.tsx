"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { useWorkspace } from "@/components/workspace-provider";

export default function AuditoriaRedirectPage() {
  const router = useRouter();
  const { activeWorkspace } = useWorkspace();

  React.useEffect(() => {
    if (!activeWorkspace) return;
    if (activeWorkspace.type === "business") {
      router.replace("/grupos");
    } else {
      router.replace("/comprovantes");
    }
  }, [activeWorkspace, router]);

  return (
    <div className="mx-auto max-w-xl p-8 text-center text-sm text-[#718096]">
      Redirecionando para o histórico contextual do workspace ativo...
    </div>
  );
}
