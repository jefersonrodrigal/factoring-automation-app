# Arquitetura — Factoring Automation

## 1. Visão geral

A aplicação segue **Clean Architecture** com elementos de **Ports & Adapters (hexagonal)**.
O objetivo é manter as regras de factoring (cálculo de deságio, elegibilidade de títulos,
limites de cedente/sacado) isoladas de detalhes voláteis: ERP, portais de factoring,
banco de dados, RPA e formatos de relatório.

```
            ┌──────────────────────────────────────────────┐
            │  presentation (CLI, dashboard, relatórios)   │
            └───────────────────────┬──────────────────────┘
                                    │ chama
            ┌───────────────────────▼──────────────────────┐
            │  application (use_cases, services, dto)      │
            └───────────────────────┬──────────────────────┘
                                    │ usa
            ┌───────────────────────▼──────────────────────┐
            │  domain (entities, value_objects, enums,     │
            │          exceptions, interfaces = portas)    │
            └───────────────────────▲──────────────────────┘
                                    │ implementam portas
     ┌──────────────────────────────┴───────────────────────────────┐
     │  infrastructure (persistence, repositories, file_storage, rpa)│
     │  integrations   (erp, factoring)                              │
     └──────────────────────────────────────────────────────────────┘

  core (config, logger, bootstrap) = composition root e serviços transversais
```

### Regra de dependência

As dependências apontam **sempre para dentro**:

| Camada           | Pode importar                                    | Não pode importar                                   |
|------------------|--------------------------------------------------|-----------------------------------------------------|
| `domain`         | apenas biblioteca padrão                         | qualquer outra camada (inclusive `core`)            |
| `application`    | `domain`, `core` (logger/config), `utils`        | `infrastructure`, `integrations`, `presentation`    |
| `infrastructure` | `domain`, `application`, `core`, `utils`         | `presentation`                                      |
| `integrations`   | `domain`, `application`, `core`, `utils`         | `presentation`                                      |
| `presentation`   | `application`, `core`, `utils`                   | detalhes de `infrastructure` (recebe via injeção)   |
| `utils`          | apenas biblioteca padrão                         | qualquer camada                                     |
| `core.bootstrap` | tudo (composition root)                          | —                                                   |

A regra é verificada automaticamente em [`tests/test_architecture.py`](../tests/test_architecture.py).

## 2. Estrutura de diretórios

```
factoring-automation/
├── src/factoring_automation/
│   ├── core/
│   │   ├── config/          # Settings (pydantic-settings) + .env
│   │   ├── logger.py        # logging centralizado (texto/JSON, rotação)
│   │   ├── bootstrap.py     # composition root
│   │   └── exceptions.py    # exceções não-negociais (ex.: ConfigurationError)
│   ├── domain/
│   │   ├── entities/        # entidades de domínio puras (próximas etapas)
│   │   ├── value_objects/   # CNPJ (normalização e dígitos verificadores)
│   │   ├── enums/           # status de recebível, borderô, processamento...
│   │   ├── exceptions/      # DomainError e regras de borderô
│   │   ├── finance/         # modelo financeiro interno: TitleKey, FinancialTitle, validação
│   │   ├── policies/        # regras puras (borderô; status ERP × interno; permissão de importação)
│   │   └── interfaces/      # portas: Repository, UnitOfWork, ErpConnector, stores de importação
│   ├── application/
│   │   ├── use_cases/       # import_receivables (importação/sincronização do ERP)
│   │   ├── services/
│   │   └── dto/             # ImportReport
│   ├── infrastructure/
│   │   ├── persistence/     # Database, modelos ORM, tipos, Unit of Work, seed
│   │   ├── repositories/    # repositórios SQLAlchemy (CRUD + consultas)
│   │   ├── file_storage/    # planilhas, XML, PDFs, remessas
│   │   └── rpa/             # automação de UI para sistemas sem API
│   ├── integrations/
│   │   ├── erp/             # adaptador do ERP: file/ (CSV/XLSX), senior/ (SOAP + simulador)
│   │   └── factoring/       # adaptadores de portais/APIs de factoring
│   ├── presentation/
│   │   ├── cli/             # argparse / comandos
│   │   ├── dashboard/
│   │   └── reports/     # relatório de importação (texto, JSON, CSV)
│   ├── utils/
│   ├── main.py              # ponto de entrada
│   └── __main__.py          # python -m factoring_automation
├── migrations/              # Alembic (env.py + versions/)
├── tests/
├── data/                    # dados locais de execução (não versionados)
├── docs/
└── scripts/
```

## 3. Adaptações em relação à estrutura sugerida

| Sugestão                       | Adotado                                    | Justificativa |
|--------------------------------|--------------------------------------------|---------------|
| `src/core`, `src/domain`...    | `src/factoring_automation/...`             | *src layout* com pacote nomeado: evita colisão de nomes genéricos (`core`, `domain`, `utils`) no `sys.path`, permite instalação via `uv` e garante que os testes rodem contra o pacote instalado. |
| `core/database`                | `infrastructure/persistence`               | Banco de dados é detalhe de infraestrutura; em `core` ele ficaria acessível ao domínio e à aplicação, violando a regra de dependência. |
| `integrations/` no topo        | mantido no topo                            | ERP e factoring são adaptadores externos com ciclo de vida próprio (autenticação, retry, mapeamento de contratos). Separá-los de `infrastructure` deixa claro o que é *anti-corruption layer*. |
| —                              | `domain/value_objects/`                    | CNPJ, valores monetários e taxas são conceitos centrais do factoring e precisam de validação e imutabilidade próprias. |
| —                              | `presentation/cli/`                        | O ponto de entrada já expõe uma CLI (`--check`, `--version`, `--env-file`). |
| `src/main.py`                  | `factoring_automation/main.py` + `__main__.py` | Expõe o script `factoring-automation` e a execução via `python -m`. |
| —                              | `domain/policies/`                         | Regras puras de borderô reutilizadas pelo repositório; dependem de *Protocols*, não dos modelos ORM. |
| `core/database`                | `migrations/` na raiz                      | Convenção do Alembic; as migrations são artefatos de deploy, não código importável. |
| logging dentro de `core/config`| `core/logger.py`                           | Configuração e logging são responsabilidades distintas; o módulo não se chama `logging` para não sombrear a biblioteca padrão. |

## 4. Fluxo de inicialização

1. `main()` interpreta os argumentos da CLI.
2. `bootstrap()` carrega `Settings` (variáveis de ambiente → `.env` → padrões).
   Erros de validação viram `ConfigurationError` e o processo encerra com código `2`.
3. `configure_logging()` aplica a configuração via `logging.config.dictConfig`.
4. Diretórios de trabalho (`DATA_DIR`, `LOG_DIR`) são criados.
5. Um `ApplicationContext` é devolvido. Nas próximas etapas, ele receberá as
   dependências concretas (repositórios, clientes de ERP e factoring) injetadas nos casos de uso.

Códigos de saída: `0` sucesso, `1` erro inesperado, `2` configuração inválida.

## 5. Logging

- Logger raiz da aplicação: `factoring_automation`. Módulos usam `get_logger(__name__)`.
- Saídas: `stderr` sempre; arquivo rotativo `LOG_DIR/factoring_automation.log` quando `LOG_TO_FILE=true`.
- Formatos: `text` (leitura humana) ou `json` (uma linha por evento, campos de `extra=` em `"extra"`).
- `APP_DEBUG=true` força o nível `DEBUG`.
- Bibliotecas de terceiros ficam em `WARNING` para não poluir os logs.
- Dados sensíveis (senhas, tokens, dados bancários) **não devem** ser registrados em log.

## 6. Configuração

Todas as configurações ficam em `core/config/settings.py` (`Settings`, imutável).
Novas variáveis devem ser adicionadas na classe **e** no `.env.example`.
Segredos nunca são versionados: o `.gitignore` bloqueia `.env*`, exceto `.env.example`.

## 7. Qualidade

| Ferramenta | Papel                          | Comando                    |
|------------|--------------------------------|----------------------------|
| Ruff       | lint + formatação              | `uv run ruff check .` / `uv run ruff format .` |
| Mypy       | tipagem estática (`strict`)    | `uv run mypy`              |
| Pytest     | testes + cobertura             | `uv run pytest --cov`      |

## 8. Persistência (Etapa 02)

Modelos ORM, repositórios, Unit of Work, migrations e regras de integridade estão
documentados em [`docs/data-model.md`](data-model.md).

**Decisão:** os modelos SQLAlchemy ficam na infraestrutura e funcionam como modelo de
persistência. O domínio não os conhece. As regras que precisam de dados das entidades
(ex.: inclusão em borderô) recebem *Protocols* (`domain/policies`), aos quais os modelos ORM
atendem por tipagem estrutural. Entidades de domínio puras com mapeamento explícito podem
ser criadas quando as regras de negócio crescerem, sem mudar as portas.

## 9. Integração com ERP (Etapa 03)

Detalhes em [`docs/erp-integration.md`](erp-integration.md). Resumo das decisões:

- **Modelo financeiro interno** (`domain/finance`): dataclasses imutáveis independentes
  do ERP e do ORM. O conector traduz a origem para `FinancialTitle`. Funciona como
  *anti-corruption layer*: nomes Senior (`codEmp`, `vlrAbe`...) não passam da camada
  `integrations`.
- **Portas** (`domain/interfaces/financial_import.py`): `ErpConnector`, `TitleStore`,
  `ImportRunStore`, `ImportLockStore`, `CheckpointStore` e `FinancialImportUnitOfWork`. O
  caso de uso `ImportReceivablesService` depende só delas. A UoW SQLAlchemy atende por
  tipagem estrutural.
- **Somente leitura no ERP.** A confirmação de lotes da Senior é opcional e vem desligada.
- **Histórico append-only** protegido por eventos do ORM (`persistence/guards.py`).
- **Segurança:** credenciais via `Settings` (`SecretStr`); produção exige HTTPS/TLS
  verificado e bloqueia o simulador.

## 10. Próximas etapas

- Adaptadores de portais/APIs de factoring (`integrations/factoring`).
- Integração do cadastro de clientes da Senior (razão social) após homologação.
