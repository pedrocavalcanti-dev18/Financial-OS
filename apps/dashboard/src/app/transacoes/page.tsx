import { FinancePlaceholder } from "@/components/finance-placeholder";

export default function TransacoesPage() {
  return (
    <FinancePlaceholder
      title="Transações"
      description="Consulta, filtros e organização dos lançamentos confirmados."
      planned={[
        "Filtros por período, valor, pagador, recebedor e instituição",
        "Status da conferência e histórico de alterações",
        "Detecção de duplicidade por identificador e hash SHA-256",
        "Paginação e preparação para aplicativos mobile",
      ]}
    />
  );
}
