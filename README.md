# Finance OS

Plataforma web de gestão financeira multi-workspace para controle pessoal e empresarial, com leitura automática de comprovantes PIX por OCR, revisão humana, lançamentos financeiros, parcelamentos/dívidas, planilhas mensais (`.xlsx`), relatórios e auditoria imutável.

---

## Principais Funcionalidades

- **Workspaces Pessoais e Empresariais**
  - Todo usuário recebe automaticamente um workspace pessoal privado.
  - Criação de múltiplos workspaces empresariais compartilhados com isolamento rigoroso entre grupos.
  - Permissões financeiras unificadas para todos os membros dentro de cada workspace; apenas o **Dono** gerencia membros, convites e configurações do grupo.
  - Saída voluntária de membros convidados com preservação integral dos dados da empresa e histórico de auditoria.
- **Convites Seguros**
  - Convite por e-mail (via SMTP configurável) e convite por código de uso limitado com validade máxima de **15 minutos** (armazenados por hash SHA-256, com rate limit contra força bruta).
- **Controle de Horário de Acesso Financeiro (24h)**
  - O Dono pode definir dias da semana, fuso horário IANA (padrão `America/Recife`) e múltiplos intervalos diários em formato 24h (ex.: `08:00–12:00` e `13:00–18:00`), aplicados diretamente no backend FastAPI.
- **Comprovantes PIX & OCR Automático**
  - Upload de PNG, JPG/JPEG e PDF com validação de conteúdo, hash SHA-256 e processamento OCR automático (Tesseract + Poppler).
  - Revisão e confirmação humana obrigatória antes de consolidar lançamentos.
  - Exclusão lógica preservando histórico de documentos apagados.
- **Lançamentos, Dívidas e Planilhas Mensais**
  - Gestão completa de entradas, saídas, dívidas parceladas, alertas de atraso e dashboard consolidado.
  - Geração, visualização e download de planilhas mensais (`.xlsx`) com persistência em armazenamento local ou bucket privado no Supabase Storage.
- **Auditoria Imutável & Segurança**
  - Histórico contextual: comprovantes apagados no espaço pessoal; auditoria empresarial financeira restrita ao Dono no backend.
  - Autenticação com Argon2id, JWT + refresh token revogável, cookies `HttpOnly`/`Secure`/`SameSite`, proteção CSRF double-submit, rate limiting, security headers HTTP e proxy same-origin (`/api/backend/*`).

---

## Arquitetura Geral

- **Frontend (`apps/dashboard`):** Next.js 15, React 19, TypeScript, Tailwind CSS 3. Comunica-se com o backend exclusivamente via proxy interno same-origin (`/api/backend/*`).
- **Backend (`apps/finance-api`):** Python 3.13, FastAPI, Uvicorn, SQLAlchemy 2, Pydantic, Alembic, Tesseract 5, Poppler, Pillow e OpenPyXL.
- **Banco de Dados:** PostgreSQL (schema `finance`) com migrations versionadas via Alembic.
- **Armazenamento de Arquivos:** Disco local (`/data/uploads`) em desenvolvimento ou buckets privados no Supabase Storage em produção.
- **Pacotes Compartilhados (`packages/shared`):** Tipos e contratos TypeScript compartilhados.

---

## Estrutura de Diretórios

```text
.
├── apps/
│   ├── dashboard/          # Frontend Next.js 15 (React 19 + Tailwind)
│   ├── finance-api/        # Backend FastAPI (Python 3.13)
│   │   ├── alembic/        # Migrations Alembic (schema finance)
│   │   ├── app/            # Rotas, serviços, modelos, schemas e CLI
│   │   └── tests/          # Testes automatizados (pytest)
│   └── api/                # Módulo legado (referência)
├── packages/
│   └── shared/             # Tipos compartilhados TypeScript
├── infrastructure/
│   ├── docker-compose.yml  # Serviços locais (PostgreSQL, Finance API, Redis)
│   └── postgres/           # Scripts SQL de inicialização
├── scripts/
│   └── cloud/              # Scripts operacionais de backup e hardening RLS
├── .env.example            # Modelo de variáveis de ambiente (sem segredos)
├── render.yaml             # Configuração de serviço do backend
└── package.json            # Workspaces npm
```

---

## Requisitos Locais

- **Docker** e **Docker Compose**
- **Node.js 20+** e **npm**
- **Python 3.13+** (opcional fora do Docker, para rodar testes locais)

---

## Configuração do Ambiente Local

1. Copie o arquivo de exemplo de variáveis de ambiente:
   ```bash
   cp .env.example .env
   ```
2. Edite `.env` com credenciais locais seguras (nunca versione `.env` nem chaves reais).

### Principais Variáveis de Ambiente

| Variável | Descrição |
|---|---|
| `FINANCE_ENVIRONMENT` | Ambiente (`development`, `test`, `staging`, `production`) |
| `FINANCE_DATABASE_URL` | String de conexão PostgreSQL (`postgresql+psycopg://...`) |
| `FINANCE_DB_SCHEMA` | Schema principal (padrão: `finance`) |
| `FINANCE_JWT_SECRET` | Segredo JWT (mínimo 32 caracteres aleatórios) |
| `FINANCE_CORS_ORIGINS` | Origens permitidas no CORS (ex.: `http://localhost:3000`) |
| `FINANCE_PUBLIC_BASE_URL` | URL pública do frontend (ex.: `http://localhost:3000`) |
| `FINANCE_API_INTERNAL_URL` | URL interna usada pelo proxy Next.js (padrão: `http://127.0.0.1:8000`) |
| `FINANCE_STORAGE_BACKEND` | `local` (padrão dev) ou `supabase` (buckets privados) |
| `FINANCE_SMTP_HOST` / `PORT` / `USERNAME` / `PASSWORD` / `FROM_EMAIL` | Configuração SMTP para envio de e-mails e convites |
| `FINANCE_ADMIN_EMAIL` / `PASSWORD` / `NAME` | Bootstrap inicial do administrador (opcional) |
| `FINANCE_PROXY_SHARED_SECRET` | Segredo compartilhado entre proxy Next.js e backend em produção |

---

## Como Executar Localmente

### 1. Subir PostgreSQL e Backend (Docker)
```bash
docker compose --env-file .env -f infrastructure/docker-compose.yml up -d --build postgres finance-api
```

### 2. Aplicar Migrations do Banco de Dados
```bash
docker compose --env-file .env -f infrastructure/docker-compose.yml run --rm finance-api alembic upgrade head
```

### 3. Criar um Usuário Local via CLI (Opcional)
```bash
docker exec -it ai_finance_api python -m app.cli create-local-user --name "Seu Nome" --email "usuario@local.test"
```
*(A senha é solicitada de forma interativa e silenciosa; o comando é restrito a ambiente e banco locais e cria apenas usuários `viewer` já ativos e verificados.)*

### 4. Instalar Dependências e Iniciar o Frontend
```bash
npm install
npm run build --workspace=packages/shared
npm run dev --workspace=apps/dashboard
```

- **Frontend:** `http://localhost:3000`
- **Health check da API:** `http://127.0.0.1:8000/api/v1/health`
- **Documentação OpenAPI (apenas em desenvolvimento):** `http://127.0.0.1:8000/docs`

---

## Como Executar os Testes e Validações

### Backend (`pytest`)
```bash
cd apps/finance-api
python -m pytest tests/ -v
```

### Frontend (Typecheck e Build de Produção)
```bash
npm run typecheck --workspace=apps/dashboard
npm run build --workspace=packages/shared
npm run build --workspace=apps/dashboard
```
