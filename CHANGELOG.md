# Changelog

Todas as mudanças notáveis são documentadas aqui. Formato baseado em
[Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/).

## [Unreleased]

Resumo da auditoria em [docs/AUDIT-2026-12-24.md](docs/AUDIT-2026-12-24.md).

### Added

- Regra `SPED-VERSAO-001` (EFD ICMS/IPI): o `COD_VER` do 0000 precisa ser o
  leiaute vigente em `DT_FIN` (Guia Prático v3.2.4, registro 0000 campo 02).
  Usar em janeiro o leiaute do ano anterior passava sem aviso.

### Changed

- `SyntheticOptions`: sem `dt_ini`/`dt_fin`, o período é janeiro do primeiro ano
  de vigência do leiaute. O padrão anterior era janeiro de 2024 para qualquer
  leiaute, inclusive os que não valiam nesse ano.

### Fixed

- Arquivo latin-1 cujo primeiro acento vem depois dos 8 KiB iniciais não
  termina mais em `UnicodeDecodeError` em `read`, `validate`, índice, `diff`
  e `fix-totals`: um começo só com ASCII não decide mais a codificação.
- Tabela de CFOP: faltavam 167 códigos criados depois do texto de 2001 do
  Ajuste SINIEF 07/01 (combustíveis `x.65x`, ISSQN `x.933`, `1605`/`5605`,
  atos cooperativos, integração rural...). Notas com esses CFOP recebiam
  `SPED-TAB-CFOP-001` indevidamente. Fonte: Convênio SINIEF s/nº de 1970,
  Anexo II, redação do Ajuste SINIEF 03/24.
- EFD ICMS/IPI: documento cancelado, denegado, inutilizado, complementar ou
  de regime especial (`COD_SIT` 02 a 10) só exige os campos que a exceção do
  Guia Prático mantém obrigatórios. Antes, um único C100 cancelado gerava
  vários erros `campo obrigatório vazio` em `validate` e interrompia `read`.
  Também deixam de ser exigidos `DT_E_S` e `VL_MERC` nas saídas (C100),
  `DT_A_P` e `IND_FRT` nas saídas (D100) e `COD_PART` na NFC-e.
- E110 (validação, `compute_apuracao` e `recompute_apuracao`), conforme o Guia
  Prático v3.2.4, pp. 227-228:
  - C590, C850, D590 etc. usam a operação e a situação do próprio documento;
    antes valia o último C100/D100, e uma conta de energia (C500) depois de uma
    saída virava débito;
  - crédito de documento extemporâneo (`COD_SIT` 01, 07, 10) entra no total;
    só o débito é excluído;
  - CFOP 1605 soma nos débitos e CFOP 5605 nos créditos (eram ignorados);
  - dedução maior que o saldo devedor zera `VL_ICMS_RECOLHER` e o excedente vai
    para `VL_SLD_CREDOR_TRANSPORTAR` (o recálculo gravava valor negativo);
  - com mais de um E100 no arquivo, cada E110 soma só os documentos do seu
    período.
- C190: `VL_RED_BC` não é mais comparado com `VL_ITEM − VL_BC_ICMS` nem
  regravado no recálculo. O Guia não tem essa regra, e item isento, não
  tributado ou com frete na base gerava erro falso.
- C190: a alíquota é comparada como número; com `18` no C190 e `18,00` no C170
  a divergência passava sem aviso.
- NF-e de emissão própria pode ter C170 só de alguns itens (C100, exceções 2, 6
  e 10): a soma desses itens não é mais cobrada do C100 e do C190, e o recálculo
  não reduz mais o imposto do C190.
- `SPED-PERFIL-002` não exige mais C170 quando só há NF-e própria ou NFC-e, nem
  C190/D190 quando todos os documentos são cancelados, denegados ou
  inutilizados.
- `SPED-TOT-ECD-001` aponta a linha e o registro I150 do período; saía com
  linha 0.
- `merge_files`: cada bloco sai uma única vez, com os filhos sob o próprio pai.
  Antes os arquivos eram concatenados: blocos reabertos com dois `x990`, 9001
  antes do 1990 e, pior, 0205/0220/E111/E116 do segundo arquivo presos ao
  registro errado.
- `merge_files`: na ECD só a primeira conta (I050) sobrevivia; na
  EFD-Contribuições, só o primeiro 0100 e o primeiro I010. Agora cada cadastro
  é identificado pela chave do leiaute da própria obrigação.
- `merge_files` e `recompute_apuracao`: registro desconhecido, linha quebrada
  ou com campos a mais interrompe com `SpedParseError` e a linha, sem gravar o
  destino. Antes esses dados sumiam do arquivo gerado sem aviso.
- Escritor: o bloco aberto é encerrado antes do 9001 quando a origem não traz o
  `x990`.
- `split_file`: um registro sem data segue a do pai. Na ECD todos os lançamentos
  (I200/I250) e resultados (I350/I355) iam para o mês do último I150, e J100
  saía em todas as partes, mesmo sem o seu J005.
- `split_file`: bloco que fica sem dados em uma parte é aberto na ordem do
  leiaute e com indicador `1`; saía depois do 9001 e com indicador `0`. Linha
  que não cabe no leiaute interrompe a divisão, como na mescla.

## [0.5.0] — não publicado (auditoria de 2026-12 e milestone 5)

Detalhes item a item em [docs/IMPROVEMENTS-2026-12.md](docs/IMPROVEMENTS-2026-12.md).

### Changed

- **Incompatível:** campos numéricos que são identificadores ou códigos
  (`CNPJ`, `CPF`, `CEP`, `CST_*`, `CFOP`, `COD_*`, `NUM_DOC*`, `CHV_*`, `IE`,
  `NCM`, `TIPO_ITEM`, `SER`, `MES_REF`, `IND_*` com dois ou mais dígitos e
  demais campos inteiros de tamanho fixo) agora são `str` em `Record.get`,
  preservando zeros à esquerda (`"00360305000104"`, `"000"`, `"01310100"`).
  Antes eram `int` e perdiam os zeros. Quantidades e valores continuam `int`
  / `Decimal`. Veja `FieldDef.is_code`.
- Nomes de campos normalizados para `[A-Z0-9_]` (`TP_CT-e` → `TP_CT_E`,
  `CHV_DOCe` → `CHV_DOCE`); `Record.get` aceita também a grafia impressa.
- Leitor 7–8× mais rápido e `validate` 3–4× mais rápido (P2-7): registros
  preguiçosos (cada campo é convertido só quando é lido) e um validador
  compilado por registro; `read(..., validate_fields=False)` para apenas
  percorrer o arquivo (14×+). `Field` e `Record` deixam de ser dataclasses,
  mas mantêm construtores, igualdade, `hash`, `repr`, `pickle` e
  imutabilidade; use `Record(line_no, code, fields, raw)` em vez de
  `dataclasses.replace`. Números em [docs/PERFORMANCE.md](docs/PERFORMANCE.md).

### Fixed

- Leiautes da EFD ICMS/IPI: campos de 2027 (`IND_BENEFICIO`, `MES_REF`) não
  vazam mais para versões antigas; K280/E116/E111 de 019 e outros registros
  conferidos no Guia Prático/Nota Técnica de cada versão; níveis
  hierárquicos corrigidos (C100 é nível 2).
- ECD, ECF e EFD-Contribuições: o gerador não descarta mais linhas com
  número, tamanho ou tipo (`NS`, `D`) impressos de forma irregular; a
  numeração de campos é contígua.
- Arquivos assinados: leitura, detecção e índice param ao fim da linha
  `9999` em nível de bytes; a assinatura fica em `SpedReader.signature` e
  pode ser regravada com `write(..., signature=...)`.
- CNPJ alfanumérico (IN RFB 2.229/2024) aceito pela validação de dígitos.
- `merge_files`/`sped merge` não mesclam mais meses diferentes da EFD ICMS/IPI
  e da EFD-Contribuições (geravam um `0000` de dois meses com um único `E100`);
  `PeriodError`, exit 2 no CLI. `split_file` só divide essas obrigações por mês.
  Nova regra `SPED-PERIODO-001`.
- Detecção de UTF-8 quando um caractere multibyte cruza o limite da amostra de
  8192 bytes; blocos de assinatura com o marcador enquadrado (`|SBMDSIG|…|`)
  agora são removidos; CR final não é mais removido em excesso.
- Apuração de ICMS: `C190` e `D190` usam o pai do seu próprio bloco — um `D100`
  cancelado não herda mais o `C100` anterior.
- **Segurança:** exportação para Excel grava toda célula como texto; antes um
  `0150.NOME` como `=HYPERLINK(...)` virava fórmula ativa (P2-8). CSV ganhou
  `safe=True` / `sped export --csv-safe`, que prefixa `'` em valores iniciados
  por `=`, `+`, `-`, `@`, tab ou CR.
- Campos numéricos só aceitam os dígitos `0`–`9`: `str.isdigit()` aceitava
  `²`, e o leitor quebrava ao convertê-lo.
- `obrig` repetido nas tabelas oficiais (`"O O"`, `"OC OC"`) não desativa mais
  a obrigatoriedade do campo.
- Obrigatoriedade da EFD-Contribuições (`S`/`N`, Guia 1.35) agora é lida; antes
  nenhum campo era obrigatório. `OC` nunca é obrigatório, mesmo quando a nota
  cita "Sim" (ECF 0020.CEBAS).
- Saldo zero no I155/K155 aceita `D` ou `C`, como dizem os manuais da ECD
  (Leiaute 9) e da ECF (Leiaute 12); antes só `D` passava.
- ECF 0010.FORMA_TRIB_PER e MES_BAL_RED são validados posição a posição
  (`PPPP`, `EEEBBB000000`); antes todo valor real era rejeitado.
- EFD ICMS/IPI 013–019: 95 domínios copiados da nota de outro campo foram
  removidos (ex.: 019 `1105.CHV_NFE` só aceitava `0`/`1`, `K010` rejeitava
  `2`); o gerador agora exige que a nota cite o nome do campo. Aspas
  tipográficas, "63 e 67", datas `DDMMAAAA` e listas de alíquotas partidas
  na vírgula não fazem mais parte dos domínios.
- Referências cruzadas 0150/0200/0190 derivadas de todos os registros do
  leiaute, não apenas de uma lista fixa de três registros.
- CLI: avisos não causam mais exit 1; erros de uso retornam 2 (não 3);
  `fix-totals` detecta a codificação de entrada por padrão e a aplica na saída;
  `diff` tolera linhas com framing quebrado.
- `get_dataframe` exportado no pacote raiz; erro acionável quando o pyarrow
  falta na exportação Parquet; índice em disco falha se o arquivo de origem
  estiver ausente.
- CI: job lento usa `--no-cov` (o gate de 95% tornava o job impossível) e novo
  job de build com wheel + sdist.
- **Segurança:** pisos dos extras elevados para fora de versões com avisos
  conhecidos: `pyarrow>=17` (antes `>=14`, que aceitava o 14.0.0 com
  desserialização insegura em IPC/Parquet, CVE-2023-47248 e CVE-2024-52338) e
  `pdfplumber>=0.11.9` (antes `>=0.10`, cujas versões fixam um `pdfminer.six`
  com execução de código via pickle, CVE-2025-64512 e CVE-2025-70559).

### Added

- Regras PVA de documentos e cadastros (Guia Prático 3.1.7):
  `SPED-TOT-ICMS-C100-001` (C100 x soma dos C190), `SPED-CHV-001` a
  `SPED-CHV-005` (DV, CNPJ, ano/mês, UF, série e número da chave da NF-e),
  `SPED-DT-001`/`SPED-DT-002` (datas do C100 x período e DT_E_S x DT_DOC),
  `SPED-DUP-C100-001` (chave do registro), `SPED-TAB-IE-001` (dígito da IE de
  SP, MG, RJ, RS, PR, SC e BA; aviso `SPED-TAB-IE-002` para as demais UFs) e
  `SPED-TAB-MUN-001` (tabela de municípios do IBGE, nova em
  `src/sped/tables/municipios.json`).
- `docs/SPEC-CHECKLIST.md` com verificação de cada requisito da SPEC.
- `sped.build.Register("C100", layout="019", IND_OPER="0", ...)`: monta um
  registro pelos nomes de campo, com formatação de `Decimal`/datas e checagem
  do leiaute; o resultado é aceito por `write` (P3-10).
- `sped validate --format sarif`: relatório SARIF 2.1.0 para code scanning
  (`sped.validation.sarif.to_sarif`) (P3-10).
- README: seção "Comparação" (sped-py, python-sped e PVA) e aviso de que o
  python-sped instala o mesmo pacote `sped`.
- `docs/LAYOUTS.md`: obrigação, COD_VER, fonte, campos preenchidos de outra
  versão e domínios de cada leiaute, conferido por teste (P3-12).
- CI testa Python 3.14 (e 3.15 sem bloquear); classificadores acompanham a
  matriz; `license = "MIT"` (SPDX) com `license-files`; actions/checkout v5
  e setup-python v6 (P3-11).
- Arquivos escritos à mão em `tests/fixtures/real/` para EFD ICMS/IPI 019,
  020 e 021, EFD-Contribuições 006, ECD 009 e ECF 012 (este só estrutural),
  com contagens feitas à mão; `tests/test_real_fixtures.py` exige zero
  ocorrências e `write(read(f))` byte a byte (P2-9).
- Extra `[tools]` com `pdfplumber` para os scripts geradores de leiautes.
- `tests/test_hardening.py` com 15 regressões de entradas maliciosas/edge cases.

## [0.4.0] - 2026-11-20

### Added

- Auxiliares de análise (`sped.analysis`): resumos por CFOP/CST/COD_PART em uma
  única passada; recálculo e comparação da apuração de ICMS/IPI (E110 e C190),
  PIS/COFINS (M200/M210/M600/M610) e saldos contábeis (I155, C155/E155/K155),
  com `recompute_apuracao()` para gravar um arquivo corrigido; diff alinhado
  entre original e retificadora; mesclagem e divisão por período
  (`merge_files`, `split_file`) gerando arquivos que passam em `sped validate`.
- Fórmulas de apuração extraídas para funções puras em `sped.validation.totals`,
  compartilhadas pelo validador e pela análise (fonte única dos manuais oficiais).
- Exportadores (`sped.exports`): CSV streaming, DataFrames pandas/Polars,
  Parquet e Excel, com `SpedExport`, `get_dataframe()` e erro claro quando uma
  extra opcional falta. Mnemônicos repetidos ganham sufixo `_2`/`_3` em formatos
  tabulares, sem alterar posições de campo.
- CLI completa com `summarize`, `apuracao`, `recompute-apuracao`, `merge`,
  `split`, `--json` em todos os comandos e códigos de saída documentados
  (`0` sucesso, `1` não conformidades, `2` uso/extra ausente, `3` E/S).
- Extras `[test]` e atualização da CI para instalar todas as dependências
  opcionais nos testes.
- Testes de vazão com limite generoso e streaming de 1 GB com pico de memória
  medido por `tracemalloc`.

### Fixed

- Escrita de campos de apuração corrigida (o REG implícito causava deslocamento
  de uma posição nos valores recalculados).
- Mesclagem/divisão preservam registros de controle obrigatórios (ex.: 9001 da
  ECD) e blocos sem documentos, evitando inconsistências no resultado.

## [0.3.0] - 2026-11-20

### Added

- Motor de validação PVA-like (`sped.validation`) com catálogo de regras
  imutáveis: cada regra tem id estável, severidade (`error`/`warning`), mensagem
  em pt-BR e fonte oficial citada. Cobertura de estrutura, registros obrigatórios
  por perfil A/B/C da EFD ICMS/IPI, totalizações de todas as obrigações
  (C100/C170, C190, E110, M200/M210, M600/M610, I155 e C155/E155/K155),
  tabelas oficiais e referências cruzadas 0150/0200/0190.
- Tabelas oficiais agrupadas em `src/sped/tables`: CFOP (Ajuste SINIEF 07/01),
  NCM (Receita Federal/Siscomex) e CST/CSOSN (Guia Prático EFD ICMS/IPI e
  Ajuste SINIEF 03/10), com `scripts/update_tables.py` (`--offline`, `--check`)
  registrando URL e data de cada fonte.
- `ValidationIssue.severity` e `severity` na saída JSON de `sped validate`.
- Fábrica sintética com variante quebrada por regra e testes positivo/negativo
  para cada uma delas.

## [0.2.0] - 2026-11-20

### Added

- Leiautes oficiais de EFD-Contribuições (COD_VER 005/006), ECD (008/009) e
  ECF (006–012), extraídos dos guias/manuais do Portal SPED e citados nos
  scripts geradores e no README. Detecção automática da obrigação e da versão
  (ECD via `I010.COD_VER_LC`).
- Hierarquia lazy de registros (`sped.core.hierarchy`) com níveis publicados,
  links pai/filho e iteração de stream com memória proporcional à profundidade.
- Índice opcional em disco (`sped.core.index`, `sped.core.index.IndexedReader`)
  para acesso aleatório por registro, com validação de fingerprint do arquivo.
- Fábrica sintética e testes de round trip byte-idêntico para as 20 combinações
  obrigação/versão, além de vetores inválidos conhecidos para cada uma.
- Escritor e validador cientes do leiaute: nenhum registro estrutural ausente
  da tabela oficial é inventado (ex.: ECF leiaute 12 não define S990).

## [0.1.0] - 2026-11-20

### Added

- Estrutura do projeto com hatchling, `src` layout, `py.typed`, ruff,
  mypy `--strict`, pytest + hypothesis + cobertura ≥ 95% e CI Linux/Windows/macOS
  para Python 3.10–3.13.
- Script `scripts/generate_layouts.py` que busca guias oficiais do Portal SPED e
  da CONFAZ, extrai as tabelas de campos e gera leiautes versionados com
  proveniência (URL e data).
- Leiautes EFD ICMS/IPI para COD_VER 013 a 021.
- Leitor streaming com detecção de encoding, CRLF/LF, remoção do bloco de
  assinatura, conversão tipada com `Decimal` e validação por campo.
- Escritor com recomputação automática de `x990`, `9900` e `9999`.
- Fábrica de arquivos sintéticos realistas e variantes quebradas para testes.
- CLI `sped` com `info`, `validate`, `export`, `diff` e `fix-totals`.
