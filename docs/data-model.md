# Modelo de dados — Factoring Automation

Etapa 02. Persistência com **SQLAlchemy 2.x** (API 2.0: `Mapped` / `mapped_column`),
migrations com **Alembic** e **PostgreSQL** como banco-alvo. O esquema também roda em
**SQLite**, usado nos testes automatizados e como alternativa de desenvolvimento offline.

## 1. Diagrama entidade-relacionamento

```mermaid
erDiagram
    companies ||--o{ customers : "possui"
    companies ||--o{ invoices : "emite"
    companies ||--o{ receivables : "é dona"
    companies ||--o{ borderos : "oferece"
    companies ||--o{ documents : "armazena"
    companies ||--o{ processing_runs : "executa"
    customers ||--o{ invoices : "recebe"
    customers ||--o{ receivables : "é sacado"
    invoices ||--o{ receivables : "origina"
    factoring_companies ||--o{ receivables : "adquiriu"
    factoring_companies ||--o{ borderos : "recebe"
    borderos ||--o{ bordero_items : "contém"
    receivables ||--o{ bordero_items : "incluído em"
    borderos ||--o{ approvals : "recebe"
    users ||--o{ approvals : "decide"
    receivables ||--o{ validation_history : "validado"
    processing_runs ||--o{ validation_history : "gera"
    users ||--o{ processing_runs : "dispara"
    users ||--o{ audit_logs : "executa"
    receivables ||--o{ documents : "anexa"
    invoices ||--o{ documents : "anexa"
    borderos ||--o{ documents : "anexa"
    processing_runs ||--|| erp_import_batches : "detalha"
    erp_import_batches ||--o{ erp_import_issues : "registra"
    erp_import_batches ||--o{ financial_change_logs : "gera"
    receivables ||--o{ financial_change_logs : "histórico"
    erp_import_batches ||--o{ receivables : "última sincronização"
    erp_import_batches ||--o{ sync_checkpoints : "avança"
```

## 2. Entidades

| # | Entidade              | Tabela                | Modelo              | Observação |
|---|-----------------------|-----------------------|---------------------|------------|
| 1 | Empresa               | `companies`           | `Company`           | Cedente: dona dos recebíveis |
| 2 | Cliente               | `customers`           | `Customer`          | Sacado; único por (empresa, CNPJ) |
| 3 | Recebível             | `receivables`         | `Receivable`        | Título importado do ERP |
| 4 | Nota fiscal           | `invoices`            | `Invoice`           | Única por (empresa, número, série) |
| 5 | Documento             | `documents`           | `Document`          | Metadados; o arquivo fica no file storage |
| 6 | Empresa de Factoring  | `factoring_companies` | `FactoringCompany`  | Factoring/FIDC |
| 7 | Borderô               | `borderos`            | `Bordero`           | Lote oferecido a uma factoring |
| 8 | Item de borderô       | `bordero_items`       | `BorderoItem`       | Associação borderô ↔ recebível |
| 9 | Execução de processamento | `processing_runs` | `ProcessingRun`     | Importação, validação, envio... |
| 10| Histórico de validação| `validation_history`  | `ValidationHistory` | Append-only |
| 11| Usuário               | `users`               | `User`              | Perfis: admin, operator, approver, viewer |
| 12| Aprovação             | `approvals`           | `Approval`          | Uma por (borderô, usuário) |
| 13| Log de auditoria      | `audit_logs`          | `AuditLog`          | Append-only |
| 14| Lote de importação ERP| `erp_import_batches`  | `ErpImportBatch`    | Etapa 03; 1:1 com `processing_runs`; sem DELETE |
| 15| Inconsistência de importação | `erp_import_issues` | `ErpImportIssue` | Etapa 03; append-only |
| 16| Alteração financeira  | `financial_change_logs` | `FinancialChangeLog` | Etapa 03; append-only |
| 17| Checkpoint de sincronização | `sync_checkpoints` | `SyncCheckpoint` | Etapa 03; um por escopo |
| 18| Bloqueio de importação| `import_locks`        | `ImportLock`        | Etapa 03; controle de concorrência |

Modelos em `src/factoring_automation/infrastructure/persistence/models/`.

### Convenções comuns

- **Chave primária:** `id UUID` (v4, gerado na aplicação). Permite criar IDs antes do
  `INSERT`, evita enumeração sequencial e é tipo nativo no PostgreSQL.
- **Timestamps:** `created_at` e `updated_at` (`TIMESTAMP WITH TIME ZONE`, sempre UTC).
  Tabelas append-only (`bordero_items`, `validation_history`, `audit_logs`) têm só `created_at`.
- **Valores monetários:** `NUMERIC(15, 2)` mapeado para `Decimal`. Nunca `float`.
- **Enums:** `VARCHAR(32)` com `CHECK` (não `CREATE TYPE`). Incluir um valor novo exige
  migration, mas não exige `ALTER TYPE`. Os valores ficam em `domain/enums/statuses.py`.
- **JSON:** `JSONB` no PostgreSQL e `JSON` no SQLite.
- **CNPJ:** gravado sem máscara (14 dígitos). O modelo normaliza e valida os dígitos
  verificadores (`@validates`) antes de chegar ao banco, e o banco ainda confere o tamanho com `CHECK`.
- **Nomes de constraints** seguem uma convenção fixa (`pk_`, `fk_`, `uq_`, `ck_`, `ix_`),
  o que deixa as migrations reproduzíveis.

## 3. Recebível (`receivables`)

| Campo                  | Tipo           | Obrigatório | Descrição |
|------------------------|----------------|:-----------:|-----------|
| `id`                   | UUID           | ✔ | Identificador |
| `company_id`           | FK companies   | ✔ | Empresa dona do título |
| `customer_id`          | FK customers   | ✔ | Cliente (sacado) |
| `invoice_id`           | FK invoices    |   | Nota fiscal de origem, se cadastrada |
| `factoring_company_id` | FK factoring_companies |   | Factoring associada, quando aplicável |
| `erp_external_id`      | VARCHAR(64)    | ✔ | Identificador externo no ERP |
| `title_number`         | VARCHAR(32)    | ✔ | Número do título (ex.: `1001/1`) |
| `invoice_number`       | VARCHAR(32)    |   | Número da NF informado pelo ERP (opcional desde a Etapa 03: título pode não ter NF) |
| `customer_cnpj`        | VARCHAR(14)    | ✔ | CNPJ do sacado informado pelo ERP |
| `issue_date`           | DATE           | ✔ | Emissão |
| `due_date`             | DATE           | ✔ | Vencimento |
| `original_amount`      | NUMERIC(15,2)  | ✔ | Valor original |
| `open_balance`         | NUMERIC(15,2)  | ✔ | Saldo em aberto |
| `status`               | VARCHAR(32)    | ✔ | `open`, `in_bordero`, `assigned`, `paid`, `cancelled` |
| `created_at`/`updated_at` | TIMESTAMPTZ | ✔ | Auditoria temporal |

Colunas acrescentadas na Etapa 03 (todas opcionais, preenchidas pela importação do ERP):

| Campo | Tipo | Descrição |
|---|---|---|
| `erp_company_code`, `erp_branch_code`, `erp_title_type` | VARCHAR | Empresa, filial e tipo do título no ERP (com `title_number`, formam a chave `erp_external_id` = `emp\|fil\|tipo\|número`) |
| `erp_customer_code` | VARCHAR | Código do cliente no ERP |
| `invoice_series`, `installment_number` | VARCHAR | Série da NF e parcela |
| `erp_status`, `erp_previous_status` | VARCHAR | Situação no ERP (`sitTit`/`sitAnt`) |
| `billing_reference`, `source_identifiers` | JSON | Referência de faturamento e identificadores originais do ERP |
| `erp_updated_at`, `last_synced_at` | TIMESTAMPTZ | Última alteração informada pelo ERP / última sincronização |
| `erp_record_hash` | VARCHAR(64) | Hash do registro (detecção de "inalterado") |
| `erp_source` | VARCHAR | Origem: `csv`, `xlsx`, `senior_soap`, `simulator` |
| `last_import_batch_id` | FK erp_import_batches | Última execução que tocou o título (`SET NULL`) |

`companies.erp_company_code` (único, opcional) liga a empresa local ao `codEmp` do ERP.

`customer_cnpj` e `invoice_number` são uma cópia do que veio do ERP. O título fica
registrado como foi importado, mesmo que o cadastro do cliente ou da nota mude depois.

**Restrições:**

- `uq_receivables_company_id_erp_external_id`: o título do ERP não é importado em duplicidade.
- `ck_..._original_amount_positive`: `original_amount > 0`.
- `ck_..._open_balance_non_negative` e `ck_..._open_balance_le_original`: `0 ≤ saldo ≤ valor original`.
- `ck_..._due_date_after_issue`: `due_date ≥ issue_date`.
- Índices: `(status, due_date)`, `(company_id, title_number)` e as FKs.

## 4. Borderô e regras de inclusão

```
borderos 1 ──── N bordero_items N ──── 1 receivables
```

| Regra | Onde é garantida |
|-------|------------------|
| O recebível não entra duas vezes no mesmo borderô | `uq_bordero_items_bordero_id_receivable_id` (banco) e o repositório |
| O recebível não pode estar em dois borderôs ativos ao mesmo tempo | índice único **parcial** `uq_bordero_items_active_receivable` (`WHERE is_active`) e o repositório |
| Só borderô em rascunho (`draft`) aceita incluir ou remover itens | `domain/policies/bordero.py` |
| O recebível precisa ser da mesma empresa do borderô | `domain/policies/bordero.py` |
| Recebível já associado a outra factoring não entra | `domain/policies/bordero.py` |
| Só recebível `open` com saldo > 0 entra | `domain/policies/bordero.py` |
| Valor do item > 0 | `ck_bordero_items_amount_positive` (banco) |

As regras de negócio ficam em um só lugar: `domain/policies`. Elas usam *Protocols*
(tipagem estrutural) e por isso funcionam com os modelos ORM sem que o domínio importe a
infraestrutura. As restrições do banco são a última barreira, para o caso de alguém gravar
sem passar pelo repositório.

**Ciclo do item:** `BorderoRepository.add_receivable` cria o item ativo e muda o recebível
para `in_bordero`. `remove_receivable` (só em rascunho) apaga o item e devolve o recebível
para `open`. `cancel` desativa os itens (`is_active = false`) e libera os recebíveis para
uma nova operação, mantendo o histórico.

## 5. Demais entidades

- **`approvals`**: `decision` (`pending`/`approved`/`rejected`). `decided_at` é obrigatório
  exatamente quando a decisão não é `pending` (`CHECK`). Única por (borderô, usuário).
- **`processing_runs`**: `run_type`, `status`, `started_at`/`finished_at` (o fim não pode
  ser anterior ao início), contadores `>= 0`, `error_message`.
- **`validation_history`**: `rule_code`, `result` (`passed`/`warning`/`failed`), `message`
  e `details` (JSON). Apagada em cascata com o recebível.
- **`documents`**: tipo, nome, caminho no storage, MIME, tamanho e `sha256`. É única por
  (empresa, sha256), o que impede gravar o mesmo arquivo duas vezes. Pode estar ligada a recebível, NF ou borderô.
- **`audit_logs`**: `action`, `entity_type`, `entity_id` e `changes` (JSON). O repositório
  não expõe `update` nem `delete`.

- **Tabelas da Etapa 03:**
  - **`erp_import_batches`**: origem (`source_type`, `source_name`, `scope`), `file_sha256`
    e tamanho, `outcome` (`succeeded`/`partial`/`failed`), checkpoints antes e depois,
    `reprocess_of_id` (auto-referência), contadores (recebidos, válidos, inválidos, novos,
    atualizados, inalterados, duplicados, erros, alertas, linhas vazias; `CHECK >= 0`).
  - **`erp_import_issues`**: sequência, linha, referência, chave do título, campo, código,
    gravidade e mensagem.
  - **`financial_change_logs`**: valor original, saldo, situação ERP e status interno, cada um
    com anterior e novo. Também execução, origem e chave do título. Na criação os campos
    "anterior" ficam nulos. `receivable_id` é `RESTRICT`.
  - **`sync_checkpoints`**: `scope` único, `value` e execução.
  - **`import_locks`**: `name` único, `owner` e `expires_at`.
  - Proteção: `erp_import_issues`, `financial_change_logs`, `audit_logs` e `validation_history`
    não aceitam UPDATE/DELETE, e `erp_import_batches` não aceita DELETE. A proteção é feita
    por eventos do ORM em `infrastructure/persistence/guards.py`, que geram `HistoryProtectionError`.

### Política de exclusão (`ON DELETE`)

- `RESTRICT` (padrão): dados financeiros não somem em cascata. Por exemplo, um cliente com recebíveis não pode ser excluído.
- `CASCADE`: `bordero_items` e `approvals` (com o borderô) e `validation_history` (com o recebível).
- `SET NULL`: referências opcionais (`documents.*`, `receivables.invoice_id`,
  `processing_runs.triggered_by_user_id`, `audit_logs.user_id`).

## 6. Sessões, Unit of Work e repositories

```python
from factoring_automation.infrastructure.persistence import Database
from factoring_automation.infrastructure.persistence.unit_of_work import SqlAlchemyUnitOfWork

database = Database.from_settings(settings)

with SqlAlchemyUnitOfWork(database.session_factory) as uow:
    receivable = uow.receivables.get_by_erp_id(company_id, "ERP-1001-1")
    uow.borderos.add_receivable(bordero, receivable)
    uow.commit()  # sem commit, tudo é desfeito ao sair do bloco
```

- `Database`: engine e `sessionmaker`. No PostgreSQL usa pool com `pool_pre_ping`. No
  SQLite ativa `PRAGMA foreign_keys=ON`. `safe_url` esconde a senha.
- `Database.session_scope()`: sessão avulsa com commit e rollback automáticos.
- `SqlAlchemyRepository[T]`: `add`, `get`, `get_or_raise`, `list`, `count`, `update`, `delete`.
- `AppendOnlySqlAlchemyRepository[T]`: só inclusão e leitura (auditoria e histórico).
- Os repositórios fazem `flush`, nunca `commit`. Erros de integridade viram
  `IntegrityViolationError`, e os de regra viram exceções de `domain/exceptions`.
- As portas genéricas (`Repository`, `AppendOnlyRepository`, `UnitOfWork`) estão em
  `domain/interfaces/repository.py`.

## 7. Migrations (Alembic)

- Configuração em `alembic.ini` e `migrations/env.py`. A URL é montada a partir de
  `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` e `DATABASE`, e não fica gravada no `.ini`.
- `render_as_batch` (compatível com SQLite), `compare_type` e `compare_server_default` ligados.
- Tipos customizados são gravados na migration como tipos SQLAlchemy puros. Assim a
  migration não depende do código da aplicação.
- Ao gerar uma revisão, o Ruff formata o arquivo automaticamente (`post_write_hooks`).

```powershell
uv run alembic upgrade head                                   # aplica
uv run alembic revision --autogenerate -m "descricao"         # nova revisão
uv run alembic check                                          # modelos == banco?
uv run alembic upgrade head --sql                             # gera o SQL sem conectar
uv run alembic -x url=sqlite:///data/dev.db upgrade head      # outro banco pontualmente
```

O teste `tests/persistence/test_migrations.py` aplica `upgrade head`, compara o banco com
os modelos (não pode haver diferença) e executa `downgrade base`.

## 8. PostgreSQL local

1. Crie o usuário e o banco (com `psql` como superusuário):

   ```sql
   CREATE ROLE factoring LOGIN PASSWORD 'troque-esta-senha';
   CREATE DATABASE factoring_automation OWNER factoring;
   CREATE DATABASE factoring_automation_test OWNER factoring;
   ```

2. Ajuste no `.env` as variáveis de conexão:

   ```dotenv
   DB_USER=factoring
   DB_PASSWORD=troque-esta-senha
   DB_HOST=localhost
   DB_PORT=5432
   DATABASE=factoring_automation
   ```

   A aplicação monta a URL com `build_database_url()` (`infrastructure/persistence/database.py`),
   usando `sqlalchemy.URL.create`. Senhas com `@`, `:`, `/` ou `%` funcionam sem escape manual.
3. Aplique as migrations e, se quiser, carregue os dados fictícios:

   ```powershell
   uv run python scripts/init_db.py --seed
   ```

4. Para rodar os testes de persistência no PostgreSQL:

   ```powershell
   $env:TEST_DATABASE_URL = "postgresql+psycopg://factoring:<senha>@localhost:5432/factoring_automation_test"
   uv run pytest tests/persistence
   ```

### Por que o esquema também roda no SQLite

O SQLite só serve para testes e para desenvolvimento sem servidor. Os pontos abaixo
mantêm o esquema igual nos dois bancos e facilitam passar do SQLite para o PostgreSQL:

- `Uuid`, `DateTime(timezone=True)`, `Numeric` e `JSON`/`JSONB` são tipos portáveis.
- Enums gravados como texto com `CHECK`, sem tipos nativos.
- O índice parcial é declarado para os dois dialetos (`postgresql_where` e `sqlite_where`).
- `CHECK` usa apenas SQL comum aos dois bancos (`length()`, comparações).
- Migrations em modo batch.

## 9. Dados fictícios

- `infrastructure/persistence/seed.py`: `seed_demo_data(uow)` cria 1 empresa, 1 factoring,
  2 usuários, 3 clientes, 3 NFs, 6 recebíveis e 1 borderô com 2 itens. Rodar de novo não
  insere nada. Os CNPJs são inventados, mas com dígitos verificadores válidos, e os
  e-mails usam o domínio reservado `.invalid`.
- `tests/factories.py`: fábrica usada nos testes, com valores únicos e campos que podem ser sobrescritos.
