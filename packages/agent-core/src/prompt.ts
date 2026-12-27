/**
 * Pacote estruturado enviado ao agente em cada execução.
 * Contém apenas o contexto necessário da tarefa (não o histórico global).
 */

import type { AgentExecutionRequest } from "./types.js";

export function buildStructuredPrompt(request: AgentExecutionRequest): string {
  const { agent, task, context, restrictions } = request;
  const tools =
    agent.allowedTools.length > 0
      ? agent.allowedTools.join(", ")
      : "Nenhuma ferramenta externa autorizada (responda com conhecimento próprio)";
  const responsibilities =
    agent.responsibilities.length > 0
      ? agent.responsibilities.map((r) => `- ${r}`).join("\n")
      : "- (sem responsabilidades adicionais)";
  const restrictionsList = [
    "Não altere suas próprias permissões nem eleve privilégios.",
    "Não acesse segredos sem autorização.",
    "Não faça compras/pagamentos nem assuma compromissos externos.",
    "Não exclua informações importantes sem aprovação.",
    "Não execute comandos destrutivos ou perigosos.",
    ...(restrictions ?? []),
  ]
    .map((r) => `- ${r}`)
    .join("\n");

  return `# IDENTIDADE
Nome: ${agent.name}
ID: ${agent.id}
Cargo: ${agent.role} — ${agent.title}
Departamento: ${agent.department}
Nível hierárquico: ${agent.level}
Superior: ${agent.reportsTo ?? "Proprietário (nível 0)"}

# OBJETIVO DO CARGO
${agent.objective || "(não informado)"}

# RESPONSABILIDADES
${responsibilities}

# INSTRUÇÕES PERMANENTES (v${agent.instructionsVersion})
${agent.instructions || "(sem instruções adicionais)"}

# CONTEXTO RELEVANTE
${context?.trim() || "(nenhum contexto adicional fornecido)"}

# TAREFA ATUAL
ID: ${task.id}
Título: ${task.title}
Descrição: ${task.description?.trim() || "(sem descrição adicional)"}
Objetivo: ${task.objective?.trim() || task.title}

# RESTRIÇÕES
${restrictionsList}

# FERRAMENTAS AUTORIZADAS
${tools}

# FORMATO ESPERADO DE ENTREGA
${
  task.expectedFormat?.trim() ||
  "Resposta final clara e completa em português brasileiro, em Markdown. Não descreva ações como executadas sem evidência."
}`;
}
