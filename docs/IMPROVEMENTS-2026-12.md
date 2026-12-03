# Auditoria de 2026-12: itens e situação

Plano revisado no commit `525550c` (nota 4/10). Cada item abaixo tem testes
com oráculo independente: tabelas e páginas dos Guias Práticos e manuais
oficiais, arquivos escritos à mão com contagens feitas à mão, ou a
implementação de referência anterior. Nenhum valor esperado foi produzido pela
própria biblioteca.

| Item | Situação | Testes |
|---|---|---|
| P1-1 Leiaute 020 rejeitava o bloco C; invariantes entre versões | **Feito** para EFD ICMS/IPI e EFD-Contribuições. **Parcial** para ECD e ECF: as diferenças entre versões estão listadas em `tests/layout_changes.yaml`, mas as que não foram conferidas no manual estão marcadas "NÃO CONFERIDO". | `tests/test_layout_invariants.py`, `tests/fixtures/real/efd_icmsipi_020_minimal.txt`, `tests/test_real_fixtures.py::test_old_020_layout_fails_on_c001` |
| P1-2 Campos e níveis errados (E116, E111, K280, níveis) | **Feito** para EFD ICMS/IPI (mais de 40 registros) e EFD-Contribuições (30 registros), com lista de campos e nível conferidos no Guia de cada versão. **Parcial** para ECD/ECF pelo mesmo motivo do P1-1. | `tests/test_layout_golden.py`, `tests/fixtures/guia_pratico_fields.yaml` |
| P1-3 Arquivos assinados | **Parcial.** O leitor, a detecção, o índice e o `validate` param ao fim da linha `9999` em bytes e guardam o resto em `signature`; `write(..., signature=...)` regrava. O marcador `SBRCAAEPDR` não foi confirmado em documento oficial nem em arquivo assinado real, por isso o leitor não depende de marcador nenhum. Falta um arquivo assinado real como fixture. | `tests/test_signed.py` |
| P1-4 Identificadores e CNPJ alfanumérico | **Feito.** `FieldDef.is_code`; identificadores ficam `str` com zeros à esquerda; dígito verificador do CNPJ alfanumérico (IN RFB 2.229/2024). | `tests/test_identifiers.py` |
| P2-5 Regras PVA | **Feito.** `SPED-TOT-ICMS-C100-001`, `SPED-CHV-001` a `005`, `SPED-DT-001`/`002`, `SPED-DUP-C100-001`, `SPED-TAB-IE-001`/`002` (SP, MG, RJ, RS, PR, SC, BA), `SPED-TAB-MUN-001` (tabela do IBGE). | `tests/test_rules_pva.py` |
| P2-6 `merge` de meses diferentes | **Feito.** `merge_files` recusa EFD ICMS/IPI e EFD-Contribuições de meses diferentes (`PeriodError`, exit 2). `SPED-PERIODO-001` exige o mesmo mês; o primeiro e o último dia só são exigidos na EFD-Contribuições sem situação especial, porque o Guia da EFD ICMS/IPI admite outros dias em eventos que não têm campo próprio. | `tests/test_merge_periods.py` |
| P2-7 Vazão do leitor | **Feito.** Registros preguiçosos, validador compilado por registro e `validate_fields=False`. Leitura 7–8× mais rápida, `validate` 3–4×; números em [PERFORMANCE.md](PERFORMANCE.md). A razão de velocidade roda no CI sem cobertura. | `tests/test_lazy_records.py`, `tests/test_performance.py` |
| P2-8 Injeção de fórmulas na exportação | **Feito.** Excel grava toda célula como texto; CSV ganhou `safe=True` / `--csv-safe`. | `tests/test_exports_security.py` |
| P2-9 Arquivos reais escritos à mão | **Feito**, com a ECF **parcial**: arquivos para EFD ICMS/IPI 019, 020 e 021, EFD-Contribuições 006, ECD 009 e ECF 012, nenhum gerado por `sped.factories`. O arquivo da ECF é só estrutural (0000, 0010, 0020, 0030, 0930 e blocos abertos sem dados): os blocos de conteúdo dependem das tabelas dinâmicas do PVA. Nenhum arquivo passou pelo PVA. | `tests/test_real_fixtures.py` |
| P3-10 Comparação, SARIF e construtor | **Feito.** Seção "Comparação" e aviso sobre o pacote `sped` do python-sped no README; `sped validate --format sarif`; `sped.build.Register`. O pacote não foi renomeado. | `tests/test_cli.py::test_validate_sarif`, `tests/test_build.py` |
| P3-11 Matriz de CI e metadados | **Feito.** Python 3.14 na matriz e nos classificadores, 3.15 com `continue-on-error`; `license = "MIT"` com `license-files`; actions/checkout v5 e setup-python v6. O `unused.txt` não rastreado estava vazio e foi apagado; `tmp/` já estava no `.gitignore`. | `tests/test_packaging.py` |
| P3-12 Proveniência dos leiautes | **Feito.** `sped info` mostra os campos preenchidos de outra versão; [LAYOUTS.md](LAYOUTS.md) lista fonte, vigência e contagens de cada leiaute. | `tests/test_cli.py::test_info_shows_gap_filled`, `tests/test_docs_layouts.py` |

## Defeitos encontrados durante o P2-9

Escrever os arquivos à mão revelou defeitos que os arquivos gerados pelas
factories escondiam. Todos foram corrigidos com teste:

- **Obrigatoriedade da EFD-Contribuições.** O Guia 1.35 marca a coluna
  "Obrig" com `S`/`N` (registro 0000, p. 66); o carregador só entendia
  `O` e `Sim`, então nenhum campo da EFD-Contribuições era obrigatório. `OC`
  nunca é obrigatório, mesmo quando a nota cita "Sim" (ECF 0020.CEBAS).
- **Saldo zero com indicador `C`.** O I155 da ECD (Leiaute 9, p. 135) e o K155
  da ECF (Leiaute 12, p. 146) aceitam `D` ou `C` num saldo zero; a validação
  só aceitava `D`.
- **ECF 0010.FORMA_TRIB_PER e MES_BAL_RED.** O manual (Leiaute 12, pp. 72–73)
  descreve "formato XXXX onde X é igual a" um código por trimestre ou mês. O
  domínio era aplicado ao valor inteiro, e todo arquivo real era rejeitado.
- **Domínios emprestados na EFD ICMS/IPI 013–019.** O gerador anexava a nota
  "Campo NN (NOME) - Valores válidos" ao campo NN do registro corrente, mesmo
  quando a nota era de outro registro da mesma página. 95 domínios estavam
  errados: na 019, `1105.CHV_NFE` só aceitava `0`/`1`, `0600.CCUS` só `S`/`A`
  e `K010.IND_TP_LEIAUTE` rejeitava `2` (o Guia 3.1.7 lista 0, 1 e 2). Eles
  foram removidos conferindo cada nota no Guia da versão, e o gerador agora
  exige que a nota cite o nome do campo.
- **Tipografia nos domínios.** Aspas tipográficas (`“01”`), "63 e 67",
  `DDMMAAAA` em campos de data e listas de alíquotas partidas na vírgula
  decimal são limpas ao carregar o leiaute.

## O que continua em aberto

- A maioria dos campos com lista de valores não tem domínio extraído:
  nenhum na EFD ICMS/IPI 020 e 021, na EFD-Contribuições e na ECD, e 8 na
  EFD ICMS/IPI 019 (contagem por leiaute em [LAYOUTS.md](LAYOUTS.md)). Um
  código fora da lista publicada não é acusado nesses leiautes.
- Diferenças entre versões da ECD e da ECF ainda não conferidas campo a campo
  ("NÃO CONFERIDO" em `tests/layout_changes.yaml`).
- ECF 012, 0010.FORMA_TRIB: o próprio manual do Leiaute 12 (p. 70-71)
  imprime tamanho 1 e lista o valor `10` (TEF). A validação segue o tamanho
  publicado, então um arquivo com `10` é acusado; o carregador descarta `10`
  do domínio por não caber no campo. É o único campo em que isso acontece.
- EFD ICMS/IPI B440.IND_OPER carrega tamanho 0 e 2 casas decimais: linha da
  tabela deslocada na extração, não corrigida.
- A correção do gerador (nota "Campo NN (NOME)" só no campo de mesmo nome)
  não foi executada contra os PDFs, porque o cache `tmp/pdf` não existe nesta
  máquina. Os JSON 013–019 foram corrigidos conferindo cada nota no texto do
  Guia Prático da versão; regenerar pode produzir diferenças.
- Arquivo assinado real e passagem dos arquivos de teste pelo PVA.
- Tabela 5.1.1 de ajustes por UF e a maior parte das validações cruzadas
  entre blocos do PVA.
