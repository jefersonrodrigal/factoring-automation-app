# Integração com o ERP — Contas a Receber (Etapa 03)

Integração **somente leitura** com o Senior Gestão Empresarial | ERP (G5/G6), módulo
Contas a Receber (CRE). A aplicação lê títulos, normaliza, valida e grava uma cópia
rastreável na base local. **Nada é escrito, baixado ou excluído no ERP.** A única chamada
que não é de leitura, a confirmação de lotes de exportação, é opcional e vem desligada.

## 1. Arquitetura

```
                 ┌──────────────────────── integrations/erp ─────────────────────────┐
 arquivo CSV/XLSX│ file/validation ─► file/readers ─┐                                 │
                 │                                  ├─► record.build_record ─► ParsedRecord
 Senior SOAP ────│ senior/soap_client ─► senior/connector ┘  (normalization + fields) │
 (ou simulador)  │        ▲ retries, timeout, Fault                                    │
                 └────────┼───────────────────────────────────────────────────────────┘
                          │ ErpConnector (porta do domínio)
                 ┌────────┴──────── application/use_cases/import_receivables ────────┐
                 │ permissão ► lock ► hash/reprocessamento ► classificação/duplicidade│
                 │ ► gravação em lotes (fallback registro a registro) ► checkpoint    │
                 │ ► confirmação opcional ► ImportReport                              │
                 └────────┬──────────────────────────────────────────────────────────┘
                          │ FinancialImportUnitOfWork (porta do domínio)
                 ┌────────┴──── infrastructure/repositories/financial_import ─────────┐
                 │ TitleStore · ImportRunStore · ImportLockStore · CheckpointStore     │
                 └─────────────────────────────────────────────────────────────────────┘
                 presentation/reports/import_report: texto · JSON · CSV de inconsistências
```

| Camada | Local | Responsabilidade |
|---|---|---|
| Modelo financeiro interno | `domain/finance` | `TitleKey`, `FinancialTitle`, validação, diferenças, contadores |
| Políticas | `domain/policies/financial_sync.py` | status interno × status do ERP; permissão |
| Portas | `domain/interfaces/financial_import.py` | `ErpConnector`, stores e UoW |
| Conectores | `integrations/erp/file`, `integrations/erp/senior` | leitura da origem |
| Normalização | `integrations/erp/normalization.py`, `fields.py`, `record.py` | texto → tipos; mapeamento |
| Importação | `application/use_cases/import_receivables.py` | orquestração e idempotência |
| Persistência e auditoria | `infrastructure/...` | tabelas, histórico append-only |
| Relatórios | `presentation/reports/import_report.py`, `scripts/import_receivables.py` | saída ao usuário |

O serviço depende apenas das portas do domínio. Trocar ou acrescentar um conector não
altera o serviço.

## 2. Conectores

| Conector | Origem | Situação |
|---|---|---|
| `FileErpConnector` | `.csv` (`;`, `,` ou tab; UTF-8/UTF-8 BOM/CP1252) e `.xlsx` (1ª aba) | implementado |
| `SeniorSoapConnector` | web services SOAP `com.senior.g5.co.prj.contasreceber` | implementado; **homologar** |
| `SeniorG5Simulator` | transporte HTTP em memória que imita o contrato acima | **SIMULADOR**, dados fictícios |
| REST / leitura direta de banco | — | **não implementados** (ver §9) |

### 2.1 Senior SOAP

Operações usadas (todas documentadas pela Senior, ver §10):

| Modo (`SeniorReadMode`) | Operação | Parâmetros enviados |
|---|---|---|
| `EXPORT_CHANGED` (padrão) | `Exportar`, `tipoIntegracao=A` | `codEmp`, `codFil`, `identificadorSistema`, `quantidadeRegistros`, `codTpt`*, `filtroClientes/codCli`* |
| `EXPORT_ALL` | `Exportar`, `tipoIntegracao=T` | idem |
| `QUERY` | `ConsultarGeral` | `codEmp`, `codFil`, `identificadorSistema`, `indicePagina`, `limitePagina`, filtros* |
| confirmação (opcional) | `com.senior.g5.co.int.geral.exportacao` / `Confirmar` | `codEmp`, `codFil`, `lote{ideInt=85, numLot}`, `sigInt` |

\* opcionais.

- **Paginação:** `Exportar` é chamado de novo enquanto `finalizaramRegistros = N`, guardando
  cada `numeroLote`. Um limite (`max_batches_per_run`) impede laço infinito. `ConsultarGeral`
  avança `indicePagina` até vir uma página menor que `limitePagina`.
- **Alterados:** o modo `A` depende do controle de exportação da Senior (tabela E000CIX).
  Um registro só deixa de vir quando o lote é **confirmado**. Com a confirmação desligada,
  o mesmo título volta a cada execução e é contado como *inalterado*: é idempotente, mas
  não é incremental.
- **Confirmação:** só acontece depois que os dados foram gravados (commit) e a execução
  não falhou. Se a confirmação falhar, os dados ficam gravados, a execução recebe um alerta
  `erp_ack_failed` e o lote volta na próxima exportação.
- **Checkpoint:** guarda o último `numeroLote` por escopo (`senior:emp=X:fil=Y`), para
  rastreabilidade. A Senior controla o "alterados" pelo próprio lote, não por data.
- **Erros:** `tipoRetorno=-1`, `erroExecucao`, SOAP Fault, HTTP ≥ 400 ou XML inválido
  geram `ErpServiceError`, sem nova tentativa. Timeout, falha de conexão e HTTP
  408/429/500/502/503/504 (sem Fault) são repetidos com backoff exponencial
  (`SENIOR_MAX_RETRIES`, `SENIOR_RETRY_BACKOFF_SECONDS`). Depois disso, `ErpUnavailableError`.
- **Razão social:** o título da Senior não traz o nome do cliente. A aplicação usa o nome já
  cadastrado (por código do cliente no ERP ou por CNPJ). Um cliente novo sem nome gera
  erro na linha (`missing_reference_data`), e o título não é gravado. A interface
  `CustomerNameResolver` existe para ligar o cadastro de clientes da Senior em uma etapa
  futura.

### 2.2 Simulador

`integrations/erp/senior/simulator.py` é rotulado **"SIMULADOR - ambiente fictício"**. Ele
**não é** a Senior e não representa a resposta real de nenhum ambiente. Usa somente dados
fictícios (CNPJs gerados com dígito válido, clientes "Cliente Simulado N Ltda.") e serve
para testes e demonstração. Reproduz o fluxo documentado (lotes, `finalizaramRegistros`,
estados de exportação P/C/S, confirmação, paginação) e falhas sob demanda: timeout,
conexão, HTTP 5xx, Fault, erro de serviço e XML inválido. É bloqueado em `APP_ENV=production`.

## 3. Mapeamento de campos

Os cabeçalhos de arquivo aceitam o nome canônico, o nome Senior ou um apelido. Maiúsculas,
acentos e espaços são ignorados.

| Campo canônico | Senior | Obrigatório | Destino (`receivables`) | Observação |
|---|---|:-:|---|---|
| `codigo_empresa` | `codEmp` | ✔ | `erp_company_code` → empresa | empresa local com `erp_company_code` igual |
| `codigo_filial` | `codFil` | ✔ | `erp_branch_code` | |
| `tipo_titulo` | `codTpt` | ✔ | `erp_title_type` | |
| `numero_titulo` | `numTit` | ✔ | `title_number` | |
| `situacao` | `sitTit` | ✔ | `erp_status` → `status` | tabela da §3.1 |
| `situacao_anterior` | `sitAnt` | | `erp_previous_status` | |
| `data_emissao` | `datEmi` | ✔ | `issue_date` | `DD/MM/AAAA`, ISO, Excel |
| `data_vencimento` | `vctOri` | ✔ | `due_date` | vencimento original |
| `codigo_cliente` | `codCli` | | `erp_customer_code`, cliente | |
| `cnpj_cliente` | `docIdeSac` | ✔ | `customer_cnpj`, cliente | dígitos verificados |
| `razao_social` | — | | nome do cliente | não existe no título Senior |
| `valor_original` | `vlrOri` | ✔ | `original_amount` | `Decimal`, 2 casas |
| `saldo_aberto` | `vlrAbe` | ✔ | `open_balance` | `Decimal`, 2 casas |
| `filial_nota_fiscal` | `filNfv` | | `billing_reference` | |
| `serie_nota_fiscal` | `codSnf` | | `invoice_series`, `billing_reference` | |
| `numero_nota_fiscal` | `numNfv` | | `invoice_number`, `billing_reference` | título pode não ter NF |
| `identificador_faturamento` | — | | `billing_reference` | prevalece sobre a NF |
| `numero_parcela` | — | | `installment_number` | |
| `data_ultima_atualizacao` | — | | `erp_updated_at` | |
| `excluido` | `indExc` | | `status=cancelled` + alerta | `S` = excluído no ERP |

Os campos Senior recebidos ficam também em `source_identifiers` (JSON), com os nomes originais.

### 3.1 Situação do título (`sitTit`)

Classificação conforme a tabela de situações da documentação Senior:

| Situação interna | Códigos |
|---|---|
| `open` | AO, AN, AA, AB, AC, AE, AI, AJ, AP, AR, AS, AV, AX, CE, CO, PE |
| `paid` | LQ, LC, LI, LM, LO, LP, LS, LV, LX |
| `cancelled` | CA (e `indExc=S`) |

Código desconhecido gera erro `unknown_status`. A aplicação não tenta adivinhar.
Um título que está `in_bordero` ou `assigned` localmente **mantém** esse status enquanto o
ERP o informar como aberto. Liquidação ou cancelamento no ERP prevalecem.

### 3.2 Identificação do título

Chave = **empresa + filial + tipo + número** (`TitleKey`, gravada em `erp_external_id`
como `codEmp|codFil|codTpt|numTit` e única por empresa). CNPJ, nota fiscal e valor
**nunca** são usados como chave. Dois títulos com o mesmo CNPJ, NF e valor e números
diferentes são títulos distintos.

## 4. Idempotência, reprocessamento e concorrência

| Mecanismo | Como funciona |
|---|---|
| Hash do arquivo | SHA-256 do arquivo inteiro. Um arquivo já importado com sucesso/parcial é recusado (`AlreadyImportedError`) |
| Reprocessamento | `--reprocess` cria nova execução com `reprocess_of_id` apontando para a anterior |
| Hash do registro | SHA-256 dos campos financeiros e cadastrais normalizados. Igual ao gravado → *inalterado*, nada é escrito |
| Duplicidade na origem | mesma chave repetida no mesmo arquivo/lote: só a 1ª conta; as demais vão ao relatório (idêntica ou divergente) |
| Bloqueio | tabela `import_locks` (um por escopo: `file`, `senior:emp=X:fil=Y`) com validade. Lock vencido é assumido |
| Gravação | lotes de `IMPORT_CHUNK_SIZE` registros por transação. Se um lote falhar, é refeito registro a registro, e só o registro com problema fica de fora |
| Checkpoint | `sync_checkpoints` por escopo, salvo apenas em execução não falha |

## 5. Integridade financeira e histórico

- Cada criação e cada mudança de valor original, saldo, situação no ERP ou status interno
  gera uma linha em `financial_change_logs`. A linha registra valor anterior e novo, status
  anterior e novo, data/hora, origem, execução (`batch_id`) e o título (`receivable_id` e
  `erp_title_key`). Na criação, os campos "anterior" ficam nulos.
- O recebível guarda `last_import_batch_id`, `last_synced_at`, `erp_source` e `erp_record_hash`.
- `financial_change_logs`, `erp_import_issues`, `audit_logs` e `validation_history` não
  aceitam UPDATE nem DELETE pela aplicação. `erp_import_batches` não aceita DELETE.
  O bloqueio é feito pelos guards do ORM (`infrastructure/persistence/guards.py`), e as FKs
  `RESTRICT` impedem apagar um recebível com histórico.
- Toda execução gera um registro em `audit_logs` com os contadores.

## 6. Validações

**Arquivo:** existência, extensão (`.csv`/`.xlsx`), arquivo vazio, tamanho máximo
(`IMPORT_MAX_FILE_BYTES`), assinatura de planilha, CSV binário, planilha corrompida,
colunas obrigatórias, colunas duplicadas.

**Linha:** campos obrigatórios (`missing_value`), formato (`invalid_value`) de datas e
valores, CNPJ (`invalid_cnpj`), situação desconhecida (`unknown_status`), precisão de 2 casas
(`amount_precision`), limite do `NUMERIC(15,2)` (`amount_too_large`), valor original > 0,
saldo entre 0 e o original, vencimento ≥ emissão, empresa não cadastrada ou cliente sem
nome (`missing_reference_data`), falha de gravação isolada (`persistence_error`). Linhas
vazias são contadas e ignoradas.

Valores aceitos: `1.234,56`, `1234,56`, `1234.56`, `1,234.56`, `R$ 10,00`, números do
Excel. Valores ambíguos como `1.234` (mil ou um?) são **rejeitados**. Tudo é `Decimal`,
nunca `float`.

O processamento é **parcial**: linhas válidas são gravadas e as inválidas vão para o
relatório. Nesse caso a execução termina `partial`.

## 7. Relatórios

Cada execução fica em `processing_runs` + `erp_import_batches` (contadores) +
`erp_import_issues` (inconsistências). O relatório pode ser refeito a qualquer momento
(`ImportReceivablesService.load_report`).

| Item | Fonte |
|---|---|
| recebidos, válidos, inválidos, novos, atualizados, inalterados, duplicados, erros, alertas, linhas vazias | `ImportCounters` |
| data/hora, duração, resultado (`succeeded`/`partial`/`failed`), origem, hash, reprocessamento | `ImportReport` |
| erros por linha / por título | `issues_by_line()` / `issues_by_title()` |

Formatos: texto (`report_to_text`), JSON (`report_to_json`) e CSV de inconsistências
(`issues_to_csv`, separador `;`).

```powershell
uv run python scripts/import_receivables.py --user operador file data/titulos.csv
uv run python scripts/import_receivables.py --user operador file data/titulos.xlsx --reprocess
uv run python scripts/import_receivables.py --user operador simulator --company 1 --branch 1
uv run python scripts/import_receivables.py --user operador senior --company 1 --branch 1
uv run python scripts/import_receivables.py --user operador --format csv report <id-da-execução>
```

O usuário informado em `--user` precisa existir e estar ativo na tabela `users` com
perfil `admin` ou `operator`. `approver` e `viewer` não importam (`PermissionDeniedError`).

## 8. Segurança e ambientes

- Credenciais apenas em variáveis de ambiente/`.env` (`SENIOR_USER`, `SENIOR_PASSWORD`
  como `SecretStr`). Não ficam no código nem aparecem em `repr` ou nos logs. Os testes
  verificam isso com `caplog`. A senha vai escapada no XML do envelope.
- Ambientes `development`, `staging` (homologação), `production` e `test` (`APP_ENV`).
  Use um `.env` por ambiente (`--env-file`).
- Produção exige `SENIOR_BASE_URL` com `https://` e `SENIOR_VERIFY_TLS=true`, e bloqueia
  o simulador.
- Timeout por requisição (`SENIOR_TIMEOUT_SECONDS`). Indisponibilidade encerra a execução
  como `failed`, sem checkpoint e sem confirmação. O que já tinha sido gravado continua
  rastreável.
- Recomendação: usuário de integração Senior com permissão apenas de consulta/exportação
  de títulos.

## 9. Limitações conhecidas

- **REST:** não foi encontrada documentação oficial de API REST para títulos a receber do
  G5/G6. Não implementado.
- **Acesso direto ao banco do ERP:** não implementado. Não há estrutura de tabelas
  documentada para esse uso, e o acesso contornaria as regras do ERP.
- Nome do cliente: o serviço de clientes da Senior não está integrado (ver §2.1).
- O namespace SOAP e os valores aceitos de `encryption` não constam na página consultada.
  Estão configuráveis e devem ser confirmados no WSDL do ambiente.
- O padrão de `limitePagina` (100) veio de resumo da documentação e deve ser validado.
- Os guards de histórico atuam no ORM. Um SQL manual no banco não é bloqueado (triggers no
  PostgreSQL ficam como melhoria).
- O downgrade da migration torna `invoice_number` obrigatório de novo e falha se existirem
  títulos sem NF.
- Os testes rodam em SQLite. A suíte não foi executada contra o PostgreSQL local nesta etapa
  (requer `TEST_DATABASE_URL`).

## 10. Pendências para homologação com a Senior real

1. Obter o WSDL do ambiente (`<host>/g5-senior-services/sapiens_Synccom_senior_g5_co_prj_contasreceber?wsdl`)
   e confirmar namespace, nomes exatos dos parâmetros/retornos e o valor de `encryption`.
2. Criar usuário de integração com permissão somente leitura e definir `identificadorSistema`.
3. Confirmar com a equipe Senior se o uso de `Confirmar` (integração 85) pode afetar outras
   integrações que usam o mesmo controle de exportação, antes de ativar `SENIOR_CONFIRM_BATCHES`.
4. Validar se empresa + filial + tipo + número é único no ambiente (ex.: títulos
   desdobrados/renegociados) e se `indExc` vem preenchido.
5. Cadastrar `erp_company_code` nas empresas locais e a razão social dos clientes, ou
   integrar o serviço de clientes.
6. Validar formato real de datas e valores (Double com `.`; String com `,`) e encoding do retorno.
7. Medir volume e ajustar `SENIOR_PAGE_SIZE`, `IMPORT_CHUNK_SIZE` e timeouts.
8. Rodar a suíte de persistência contra PostgreSQL (`TEST_DATABASE_URL`) e aplicar a migration.

## 11. Fontes consultadas (documentação oficial Senior)

- Web service `com.senior.g5.co.prj.contasreceber` (G5 / GO UP 5.10.4):
  <https://documentacao.senior.com.br/gestaoempresarialerp/5.10.4/webservices/com_senior_g5_co_prj_contasreceber.htm>,
  <https://documentacao.senior.com.br/goup/5.10.4/webservices/com_senior_g5_co_prj_contasreceber.htm>
- Exportação de títulos a receber:
  <https://documentacao.senior.com.br/goup/5.10.4/manuais_processos/forca-venda/integracao/exportacao/titulos-conta-receber.htm>
- Integração de títulos a receber:
  <https://documentacao.senior.com.br/gestaoempresarialerp/5.10.3/manuais_processos/comercioexterior/processos/integracaotitulosreceber.htm>
- Base de conhecimento Senior:
  <https://suporte.senior.com.br/hc/pt-br/articles/11101285223316>,
  <https://suporte.senior.com.br/hc/pt-br/articles/44173528833172>
