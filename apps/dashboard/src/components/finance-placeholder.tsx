import { Card } from "@/components/ui/card";

export function FinancePlaceholder({
  title,
  description,
  planned,
}: {
  title: string;
  description: string;
  planned: string[];
}) {
  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold tracking-tight text-[#1B2A38]">{title}</h1>
        <p className="mt-1 text-sm text-[#718096]">{description}</p>
      </div>
      <Card>
        <div className="inline-flex items-center rounded-full border border-[#1B2A38]/15 bg-[#EAF0F3] px-3 py-1 text-[11px] font-semibold uppercase tracking-wider text-[#263B4D]">
          Finance OS · evolução planejada
        </div>
        <h2 className="mb-3 mt-4 text-xs font-semibold uppercase tracking-wider text-[#718096]">
          Previsto para esta área
        </h2>
        <ul className="space-y-2">
          {planned.map((item) => (
            <li
              key={item}
              className="flex items-center gap-2.5 rounded-xl border border-[#E1E7EC] bg-[#F5F7F9] px-3.5 py-2.5 text-sm text-[#1B2A38]"
            >
              <span className="h-2 w-2 shrink-0 rounded-full bg-[#263B4D]" />
              {item}
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}
