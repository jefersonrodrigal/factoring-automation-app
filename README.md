# Factoring Automation

Automação de operações de factoring: importação de títulos a receber do ERP, controle de
recebíveis e borderôs, auditoria e relatórios. Próximas etapas: integração com portais de
factoring.

> **Status:** Etapa 03 concluída. Integração **somente leitura** com o Contas a Receber do
> ERP Senior G5/G6 (CSV/Excel, web services SOAP e simulador). A Senior real ainda precisa
> ser homologada (ver [pendências](docs/erp-integration.md#10-pendências-para-homologação-com-a-senior-real)).

## O que já está implementado

| Etapa | Entrega |
|---|---|
| **01 — Fundação** | Clean Architecture em camadas, `uv`, Python 3.13, configuração por ambiente (`pydantic-settings`, `.env`), logging centralizado (texto/JSON, rotação de arquivos), ponto de entrada CLI, Ruff, mypy strict e Pytest |
| **02 — Persistência** | SQLAlchemy 2 com PostgreSQL. 13 entidades: empresas, clientes, recebíveis, NFs, documentos, factorings, borderôs, itens, execuções, validações, usuários, aprovações e auditoria. Também repositórios, Unit of Work, regras de borderô, migrations Alembic e dados fictícios |
| **03 — Integração com ERP** | Conectores CSV/XLSX, Senior SOAP e simulador. Normalização e validação linha a linha. Importação idempotente com chave empresa + filial + tipo + número, hash de arquivo e de registro, detecção de duplicidade, reprocessamento, bloqueio de concorrência e checkpoints. Histórico de alterações financeiras com valores anterior e novo, relatórios por execução, permissões por perfil e regras de segurança para produção |

### Destaques da integração com o ERP

- **Nada é escrito no ERP.** A confirmação de lotes de exportação da Senior é opcional e vem
  desligada.
- **Processamento parcial:** linhas válidas são gravadas e as inválidas vão para o relatório,
  com linha, título, campo e motivo.
- **Idempotente:** o mesmo arquivo não é importado duas vezes (a não ser com
  `--reprocess`). Um registro igual ao gravado é contado como *inalterado* e não gera escrita.
- **Rastreável:** cada criação ou mudança de valor, saldo ou situação gera um registro em
  `financial_change_logs`. Esse histórico não pode ser alterado nem apagado pela aplicação.
- **Valores monetários sempre em `Decimal`.** Formatos ambíguos (ex.: `1.234`) são rejeitados.
- **Simulador** claramente identificado como fictício, para testes e demonstração. É
  bloqueado em produção.

Detalhes em [`docs/erp-integration.md`](docs/erp-integration.md): arquitetura, mapeamento de
campos Senior, situações dos títulos, relatórios, segurança, limitações e fontes oficiais.

## Requisitos

- [uv](https://docs.astral.sh/uv/) 0.9 ou superior
- Python 3.13 (o `uv` instala automaticamente, conforme o `.python-version`)
- PostgreSQL local (banco-alvo). Os testes usam SQLite em memória por padrão.

## Primeiros passos

```powershell
# 1. Instalar dependências (cria .venv e respeita o uv.lock)
uv sync

# 2. Criar o arquivo de configuração local e preencher DB_* (e SENIOR_*, se for usar a Senior)
Copy-Item .env.example .env

# 3. Verificar a inicialização (configuração + logging)
uv run factoring-automation --check

# 4. Criar o banco (migrations) e carregar dados fictícios
uv run python scripts/init_db.py --seed
```

A criação do usuário e do banco no PostgreSQL está em
[`docs/data-model.md`](docs/data-model.md#8-postgresql-local). O `--seed` cria, entre outros,
os usuários fictícios `operador` (perfil `operator`) e `aprovador` (perfil `approver`).

Outras formas de execução:

```powershell
uv run python -m factoring_automation
uv run factoring-automation --version
uv run factoring-automation --env-file .env.staging
```

## Importação de títulos do ERP

Antes da primeira importação, a empresa local precisa estar ligada ao código da empresa no ERP
(`codEmp`). Por exemplo, para a empresa de demonstração e o código `1`:

```sql
UPDATE companies SET erp_company_code = '1' WHERE legal_name = 'Indústria Demonstração Ltda.';
```

Clientes que ainda não existem na base são criados na importação. Para isso, o arquivo
precisa trazer a coluna `razao_social`, porque o título da Senior não contém o nome do cliente.

```powershell
# Arquivo CSV ou Excel (.xlsx)
uv run python scripts/import_receivables.py --user operador file data/titulos.csv

# Reprocessar um arquivo já importado
uv run python scripts/import_receivables.py --user operador file data/titulos.csv --reprocess

# Simulador da Senior (dados fictícios; não disponível em produção)
uv run python scripts/import_receivables.py --user operador simulator --company 1 --branch 1

# Senior real via SOAP (requer SENIOR_* no .env; modos: export_changed, export_all, query)
uv run python scripts/import_receivables.py --user operador senior --company 1 --branch 1 --mode export_changed

# Relatório de uma execução anterior (text, json ou csv)
uv run python scripts/import_receivables.py --user operador --format csv report <id-da-execução>
```

Só usuários ativos com perfil `admin` ou `operator` podem importar. Use `--env-file` para
escolher o ambiente.

**Colunas do arquivo.** São aceitos o nome canônico ou o nome Senior. Maiúsculas, acentos e
espaços não importam.

| Obrigatórias | Opcionais |
|---|---|
| `codigo_empresa` (`codEmp`), `codigo_filial` (`codFil`), `tipo_titulo` (`codTpt`), `numero_titulo` (`numTit`), `situacao` (`sitTit`), `data_emissao` (`datEmi`), `data_vencimento` (`vctOri`), `cnpj_cliente` (`docIdeSac`), `valor_original` (`vlrOri`), `saldo_aberto` (`vlrAbe`) | `situacao_anterior` (`sitAnt`), `codigo_cliente` (`codCli`), `razao_social`, `filial_nota_fiscal` (`filNfv`), `serie_nota_fiscal` (`codSnf`), `numero_nota_fiscal` (`numNfv`), `identificador_faturamento`, `numero_parcela`, `data_ultima_atualizacao`, `excluido` (`indExc`) |

CSV com separador `;`, `,` ou tabulação, em UTF-8 ou Windows-1252. Datas em `DD/MM/AAAA` ou
ISO. Valores como `1.234,56` ou `1234.56`.

**O relatório traz:** registros recebidos, válidos, inválidos, novos, atualizados, inalterados,
duplicados, erros, alertas e linhas vazias. Também traz data/hora, duração, resultado
(`succeeded`, `partial` ou `failed`) e as inconsistências por linha e por título.

## Configuração

As configurações são lidas de variáveis de ambiente e do arquivo `.env`
(as variáveis de ambiente têm prioridade). Veja o [`.env.example`](.env.example).
Credenciais ficam somente no `.env`, que não é versionado, e nunca aparecem nos logs.

| Variável                | Padrão                 | Descrição                                       |
|-------------------------|------------------------|-------------------------------------------------|
| `APP_NAME`              | `factoring-automation` | Nome da aplicação nos logs                      |
| `APP_ENV`               | `development`          | `development`, `staging` (homologação), `production`, `test` |
| `APP_DEBUG`             | `false`                | Força o nível de log `DEBUG`                    |
| `DATA_DIR`              | `data`                 | Diretório de dados locais                       |
| `LOG_LEVEL`             | `INFO`                 | `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL` |
| `LOG_FORMAT`            | `text`                 | `text` ou `json`                                |
| `LOG_DIR`               | `logs`                 | Diretório do arquivo de log                     |
| `LOG_TO_FILE`           | `true`                 | Habilita o arquivo de log rotativo              |
| `LOG_FILE_MAX_BYTES`    | `5242880`              | Tamanho máximo de cada arquivo de log           |
| `LOG_FILE_BACKUP_COUNT` | `5`                    | Quantidade de arquivos rotacionados mantidos    |
| `DB_USER`               | `—`                    | Usuário do PostgreSQL                           |
| `DB_PASSWORD`           | `—`                    | Senha (nunca aparece em logs)                   |
| `DB_HOST`               | `localhost`            | Servidor do PostgreSQL                          |
| `DB_PORT`               | `5432`                 | Porta (1–65535)                                 |
| `DATABASE`              | `factoring_automation` | Nome do banco                                   |
| `DATABASE_ECHO`         | `false`                | Loga o SQL emitido                              |
| `DATABASE_POOL_SIZE`    | `5`                    | Conexões mantidas no pool                       |
| `DATABASE_MAX_OVERFLOW` | `10`                   | Conexões extras sob demanda                     |
| `DATABASE_POOL_TIMEOUT` | `30`                   | Espera máxima por conexão (s)                   |
| `TEST_DATABASE_URL`     | SQLite em memória      | Banco usado pelos testes de persistência        |
| `IMPORT_MAX_FILE_BYTES` | `20971520`             | Tamanho máximo do arquivo importado (20 MB)     |
| `IMPORT_CHUNK_SIZE`     | `500`                  | Registros por transação na importação           |
| `IMPORT_LOCK_TTL_SECONDS` | `3600`               | Validade do bloqueio de importação              |
| `SENIOR_BASE_URL`       | —                      | Servidor Senior (`https://` obrigatório em produção) |
| `SENIOR_USER` / `SENIOR_PASSWORD` | —            | Usuário de integração, somente leitura (senha nunca vai a logs) |
| `SENIOR_SYSTEM_ID`      | —                      | `identificadorSistema` (até 15 caracteres)      |
| `SENIOR_ENCRYPTION`     | `0`                    | Parâmetro `encryption` do envelope              |
| `SENIOR_SOAP_NAMESPACE` | `http://services.senior.com.br` | Confirmar no WSDL do ambiente          |
| `SENIOR_TIMEOUT_SECONDS`| `30`                   | Timeout por requisição                          |
| `SENIOR_MAX_RETRIES` / `SENIOR_RETRY_BACKOFF_SECONDS` | `3` / `1` | Novas tentativas em falha transitória |
| `SENIOR_PAGE_SIZE`      | `100`                  | Registros por lote/página                       |
| `SENIOR_CONFIRM_BATCHES`| `false`                | Confirma lotes exportados (ver documentação)    |
| `SENIOR_VERIFY_TLS`     | `true`                 | Verificação do certificado (obrigatória em produção) |

## Desenvolvimento

```powershell
uv run ruff check .          # lint
uv run ruff format .         # formatação
uv run mypy                  # tipagem estática (strict)
uv run pytest --cov          # testes com cobertura
uv run alembic upgrade head  # aplica migrations
uv run alembic check         # verifica se modelos e banco estão sincronizados
```

Ou tudo de uma vez:

```powershell
.\scripts\check.ps1
```

Situação atual: 194 testes passando, cobertura de 93%, Ruff e mypy strict sem erros.
Os testes cobrem configuração, logging, arquitetura (regra de dependência entre camadas),
CNPJ, regras de borderô, CRUD, migrations, normalização, conectores CSV/XLSX, cliente SOAP
contra o simulador (paginação, retries, falhas, credenciais fora dos logs) e o serviço de
importação (idempotência, reprocessamento, concorrência, histórico protegido, relatórios).

Para rodar a suíte de persistência no PostgreSQL, defina `TEST_DATABASE_URL` apontando para
um banco **dedicado a testes**, porque os dados dele são apagados.

## Estrutura

```
src/factoring_automation/
├── core/            # configuração, logging, bootstrap (composition root)
├── domain/          # enums, value objects (CNPJ), modelo financeiro (finance/), políticas, portas
├── application/     # casos de uso (importação de títulos) e DTOs (relatório)
├── infrastructure/  # persistência SQLAlchemy, modelos ORM, repositórios, Unit of Work
├── integrations/
│   └── erp/         # file/ (CSV/XLSX), senior/ (SOAP, simulador), normalização e mapeamento
├── presentation/    # CLI e relatórios (texto, JSON, CSV)
├── utils/
└── main.py
migrations/          # Alembic (esquema inicial + integração ERP)
scripts/             # init_db.py, import_receivables.py, check.ps1
tests/               # domain/, integrations/, persistence/ e testes da fundação
docs/                # arquitetura, modelo de dados, integração com ERP
```

## Documentação

- Arquitetura e regra de dependência: [`docs/architecture.md`](docs/architecture.md)
- Modelo de dados e persistência: [`docs/data-model.md`](docs/data-model.md)
- Integração com o ERP (Senior G5/G6, Contas a Receber): [`docs/erp-integration.md`](docs/erp-integration.md)

## Limitações atuais

- A integração com a Senior foi validada apenas contra o simulador. A homologação no ambiente
  real depende do WSDL, das credenciais e dos itens listados na documentação.
- Não há conectores REST nem de leitura direta no banco do ERP: não foi encontrada
  documentação oficial para esses acessos.
- O nome do cliente não vem do cadastro de clientes da Senior. Ele vem do arquivo ou da base local.
- A suíte de testes ainda não foi executada contra o PostgreSQL local.
