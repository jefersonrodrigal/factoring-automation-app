"""Integração com o ERP (Senior Gestão Empresarial G5/G6) — Contas a Receber.

Camadas:

- ``file`` / ``senior``: conectores (leitura da origem);
- ``normalization`` + ``fields``: normalização para o modelo financeiro interno;
- ``factoring_automation.domain.finance.validation``: validação de negócio.
"""
