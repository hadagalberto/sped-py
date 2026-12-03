# Leiautes incluídos

Uma linha por obrigação e `COD_VER`. As colunas vêm dos metadados de cada
`src/sped/layouts/<obrigacao>/<COD_VER>.json` e do próprio leiaute carregado;
`tests/test_docs_layouts.py` confere esta tabela.

- **Fonte**: documento oficial de onde a tabela foi extraída, com a data do
  documento.
- **Preenchidos de outra versão**: campos que a extração daquela versão
  perdeu e que o gerador completou com o campo de mesmo número da tabela
  completa do Guia Prático 3.2.4 (`metadata.gap_filled_fields`, também em
  `sped info`). Registros que divergem entre versões foram depois conferidos
  à mão no Guia ou na Nota Técnica da versão (`scripts/layout_overrides/`).
- **Domínios**: campos com lista de valores válidos aplicada pela validação.
  Na EFD ICMS/IPI só entram as notas "Campo NN (NOME) - Valores válidos" que
  citam o nome do campo. A ECF traz a coluna "Valores Válidos" na própria
  tabela. EFD ICMS/IPI 020 e 021, EFD-Contribuições e ECD não têm domínios
  extraídos: nesses leiautes um código fora da lista publicada não é acusado.

| Obrigação | COD_VER | Versão | Vigência | Fonte | Registros | Campos | Preenchidos de outra versão | Domínios |
|---|---|---|---|---|---|---|---|---|
| EFD ICMS/IPI | 013 | 3.0.0 | 2019-01-01 a 2019-12-31 | [2019-01-17](http://sped.rfb.gov.br/arquivo/download/4222) | 235 | 1853 | 23 | 60 |
| EFD ICMS/IPI | 014 | 3.0.3 | 2020-01-01 a 2020-12-31 | [2019-10-14](http://sped.rfb.gov.br/arquivo/download/5699) | 252 | 2037 | 17 | 49 |
| EFD ICMS/IPI | 015 | 3.0.6 | 2021-01-01 a 2021-12-31 | [2020-08-01](https://www.confaz.fazenda.gov.br/legislacao/arquivo-manuais/NT_EFD%20ICMS%20IPI%202020.001%20v1.1%20-%20MOC) | 254 | 2077 | 1674 | 9 |
| EFD ICMS/IPI | 016 | 3.0.7 | 2022-01-01 a 2022-12-31 | [2021-08-26](http://sped.rfb.gov.br/arquivo/download/7234) | 255 | 2091 | 9 | 65 |
| EFD ICMS/IPI | 017 | 3.1.1 | 2023-01-01 a 2023-12-31 | [2022-05-01](https://www.confaz.fazenda.gov.br/legislacao/arquivo-manuais/nt_efd-icms-ipi-2022-001-v1-0.pdf) | 269 | 2198 | 1642 | 14 |
| EFD ICMS/IPI | 018 | 3.1.4 | 2024-01-01 a 2024-12-31 | [2023-08-01](https://www.confaz.fazenda.gov.br/legislacao/arquivo-manuais/nota_tecnica_efd_icms_ipi_2023-001_v1-2.pdf) | 269 | 2201 | 1653 | 12 |
| EFD ICMS/IPI | 019 | 3.1.7 | 2025-01-01 a 2025-12-31 | [2024-09-25](http://sped.rfb.gov.br/arquivo/download/7545) | 269 | 2203 | 1638 | 8 |
| EFD ICMS/IPI | 020 | 3.2.1 | 2026-01-01 a 2026-12-31 | [2025-05-01](https://www.confaz.fazenda.gov.br/legislacao/arquivo-manuais/06___anexo_2.pdf) | 268 | 2200 | 335 | 0 |
| EFD ICMS/IPI | 021 | 3.2.3 | 2027-01-01 a 2027-12-31 | [2026-05-01](https://www.confaz.fazenda.gov.br/legislacao/arquivo-manuais/a05___nt_2026-001_v1-0___anexo_iv.pdf) | 265 | 2191 | 269 | 0 |
| EFD-Contribuições | 005 | 3.1.0 | 2019-01-01 a 2019-12-31 | [2019-10-07](http://sped.rfb.gov.br/arquivo/download/4175) | 201 | 1706 | 0 | 0 |
| EFD-Contribuições | 006 | 3.2.0 | 2020-01-01 a 2099-12-31 | [2021-06-18](http://sped.rfb.gov.br/arquivo/download/5837) | 201 | 1706 | 0 | 0 |
| ECD | 008 | 8.00 | 2019-01-01 a 2019-12-31 | [2019-11-01](http://sped.rfb.gov.br/arquivo/download/4217) | 67 | 387 | 0 | 0 |
| ECD | 009 | 9.00 | 2020-01-01 a 2099-12-31 | [2026-05-01](http://sped.rfb.gov.br/arquivo/download/7989) | 70 | 401 | 0 | 0 |
| ECF | 006 | 6.0 | 2019-01-01 a 2019-12-31 | [2019-12-01](http://sped.rfb.gov.br/arquivo/download/4271) | 180 | 1086 | 0 | 220 |
| ECF | 007 | 7.0 | 2020-01-01 a 2020-12-31 | [2020-12-01](http://sped.rfb.gov.br/arquivo/download/5716) | 176 | 1097 | 0 | 230 |
| ECF | 008 | 8.0 | 2021-01-01 a 2021-12-31 | [2022-01-01](http://sped.rfb.gov.br/arquivo/download/5971) | 176 | 1098 | 0 | 230 |
| ECF | 009 | 9.0 | 2022-01-01 a 2022-12-31 | [2022-12-01](http://sped.rfb.gov.br/arquivo/download/7145) | 177 | 1102 | 0 | 230 |
| ECF | 010 | 10.0 | 2023-01-01 a 2023-12-31 | [2024-04-01](http://sped.rfb.gov.br/arquivo/download/7306) | 185 | 1159 | 0 | 244 |
| ECF | 011 | 11.0 | 2024-01-01 a 2024-12-31 | [2025-09-29](http://sped.rfb.gov.br/arquivo/download/7626) | 179 | 1067 | 0 | 224 |
| ECF | 012 | 12.0 | 2025-01-01 a 2099-12-31 | [2026-05-20](http://sped.rfb.gov.br/arquivo/download/8004) | 188 | 1121 | 0 | 232 |
