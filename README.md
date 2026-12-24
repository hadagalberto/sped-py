# sped-py

Leitura, validação, escrita e análise de arquivos SPED (EFD ICMS/IPI,
EFD-Contribuições, ECD e ECF) em Python puro, com leitura **streaming** de
arquivos de vários GB em memória constante.

- Python ≥ 3.10, **zero dependências obrigatórias**.
- Leiautes versionados gerados a partir das tabelas oficiais do Portal SPED e
  da CONFAZ, para **todas as obrigações e versões de 2019 em diante**:
  EFD ICMS/IPI (013–021), EFD-Contribuições (005–006), ECD (008–009) e ECF
  (006–012).
- Hierarquia de registros com níveis publicados nos manuais e iteração lazy;
  índice opcional em disco para acesso aleatório por registro.
- `Decimal` para valores monetários, datas `DDMMAAAA` convertidas para `date`.
- CLI `sped` completa: `info`, `validate`, `export`, `diff`, `fix-totals`,
  `summarize`, `apuracao`, `recompute-apuracao`, `merge` e `split`, todas com
  `--json` e códigos de saída estáveis.
- Auxiliares de análise: resumos por CFOP/CST/participante, recálculo de
  apuração (ICMS/IPI, PIS/COFINS e saldos contábeis), diff de retificadora e
  mesclagem/divisão por período.
- Exportação para CSV (sem dependências), pandas, Polars, Parquet e Excel.

> **Atenção:** os campos de totais (`x990`, `9900`, `9999`) são recalculados
> pelo escritor. Nunca confie em totais de um arquivo recebido sem validar.

## Instalação

```bash
pip install -e .            # biblioteca + CLI
pip install -e '.[pandas]'  # DataFrame + Parquet (pyarrow)
pip install -e '.[polars]'  # DataFrame + Parquet (Polars)
pip install -e '.[excel]'   # Excel (openpyxl)
pip install -e '.[test]'    # todas as extras, para rodar a suíte de testes
```

## Uso rápido

```python
from sped import read, write, load_layout

with read("efd.txt") as arquivo:
    for registro in arquivo:
        print(registro.line_no, registro.code, registro.values)

layout = load_layout("020")
print(layout.versao, layout.source_url)

with read("efd.txt") as entrada:
    write(entrada, "corrigido.txt")
```

Os registros são preguiçosos: cada campo só é convertido quando é lido. Para
apenas percorrer o arquivo, `validate_fields=False` pula a validação campo a
campo (registros desconhecidos e contagem de campos continuam sendo
relatados). Números medidos em [docs/PERFORMANCE.md](docs/PERFORMANCE.md).

```python
with read("efd.txt", validate_fields=False) as arquivo:
    total = sum(1 for registro in arquivo if registro.code == "C100")
```

A conversão tipada usa `Decimal` (nunca `float`) para campos `N` com decimais:

```python
with read("efd.txt") as arquivo:
    registro = next(registro for registro in arquivo if registro.code == "C170")
    print(registro.get("VL_ITEM"))  # Decimal('100.00')
```

Campos `N` que são identificadores ou códigos (CNPJ, CPF, CEP, CST, CFOP,
`COD_*`, `NUM_DOC`, `CHV_*`, IE, NCM…) ficam como `str`, com os zeros à
esquerda: `"00360305000104"`, `"000"`, `"01310100"`. O CNPJ alfanumérico
(IN RFB 2.229/2024) é aceito na validação de dígitos verificadores.

### Montar registros por nome

`sped.build.Register` preenche um registro pelos nomes de campo do leiaute
oficial, formata `Decimal` com as casas publicadas e datas como `DDMMAAAA`, e
verifica tamanho, tipo e domínio de cada valor (`ValueError` lista todos os
problemas). O resultado é um par `(código, valores)` aceito por `write`:

```python
from decimal import Decimal
from sped.build import Register

c190 = Register(
    "C190",
    layout="019",
    CST_ICMS="000",
    CFOP="5102",
    ALIQ_ICMS=18,
    VL_OPR=Decimal("1000"),
    VL_BC_ICMS=Decimal("1000"),
    VL_ICMS=Decimal("180"),
    VL_BC_ICMS_ST=0,
    VL_ICMS_ST=0,
    VL_RED_BC=0,
    VL_IPI=0,
)
print(c190.line())  # |C190|000|5102|18,00|1000,00|1000,00|180,00|0,00|0,00|0,00|0,00||
```

A obrigação e a versão são detectadas automaticamente (para a ECD a versão vem
de `I010.COD_VER_LC` ou, na ausência desse registro, do ano de `0000.DT_INI`):

```python
from sped.layouts import detect_layout, available_versions

layout = detect_layout("arquivo.txt")
print(layout.obrigacao, layout.cod_ver, available_versions(layout.obrigacao))
```

### Hierarquia e índice

```python
from sped.core.hierarchy import RecordTree
from sped.core.index import IndexedReader, build_index
from sped.core.reader import read

with read("arquivo.txt") as arquivo:
    for entrada in RecordTree(arquivo, arquivo.layout).iter_entries():
        print(entrada.line_no, entrada.code, entrada.level, entrada.parent)

indice = build_index("arquivo.txt")  # grava arquivo.txt.spedidx
leitor = IndexedReader("arquivo.txt")  # reaproveita/cria o índice
for registro in leitor.by_type("C170"):  # só busca as linhas C170
    print(registro.get("VL_ITEM"))
```

## Validação PVA-like

```python
from sped.validation import RULES, validate

for issue in validate("efd.txt"):
    print(issue.rule, issue.severity.value, issue.message)

print(len(RULES))  # catálogo completo de regras
```

Cada regra possui id estável, severidade (`error` ou `warning`), mensagem em
pt-BR e a fonte oficial citada. O motor verifica estrutura, registros
obrigatórios por perfil (A/B/C da EFD ICMS/IPI), totalizações de todas as
obrigações, tabelas oficiais e referências cruzadas (`0150`/`0200`/`0190`).
A saída JSON do CLI inclui a severidade:

```bash
sped validate efd.txt --json    # exit 1 quando há erros
sped validate efd.txt --format sarif > sped.sarif   # SARIF 2.1.0 para code scanning
```

### Tabelas oficiais

`src/sped/tables` agrupa CFOP (Ajuste SINIEF 07/01), NCM (Receita
Federal/Siscomex) e CST/CSOSN (Guia Prático EFD ICMS/IPI e Ajuste SINIEF 03/10).
Cada JSON registra `source_url` e `retrieved_at`; a atualização é feita por
`python scripts/update_tables.py` (use `--offline` para o cache em
`tmp/tables_cache` e `--check` para conferir se está atualizado).

```python
from sped.validation.tables import valid_cfop, valid_cst_icms, ncm_codes

valid_cfop("1101")  # True (operacional)
valid_cfop("1100")  # False (código de grupo)
valid_cst_icms("000")  # True
"84713011" in ncm_codes()  # True
```

## Análise

```python
from sped import (
    compute_apuracao,
    diff_files,
    merge_files,
    recompute_apuracao,
    split_file,
    summarize_file,
)
from sped.core.reader import read
from sped.layouts import detect_layout

# Resumos em uma passada: CFOP, CST/CSOSN e COD_PART do C100 pai.
for resumo in summarize_file("efd.txt"):
    print(resumo.dimension, resumo.as_dict())

# Recálculo da apuração: compara informado x apurado e grava um corrigido.
with read("efd.txt", strict=False) as arquivo:
    apuracao = compute_apuracao(arquivo.iter_records(), layout=detect_layout("efd.txt"))
print(apuracao.ok, [c.as_dict() for c in apuracao.divergences])
corrigido = recompute_apuracao("efd.txt")  # grava efd-apurado.txt

# Diff alinhado (inserções/remoções não viram cascata de "alterados").
resultado = diff_files("original.txt", "retificadora.txt")
print(resultado.added, resultado.removed, resultado.changed)

# Mesclar partes do mesmo período e dividir por mês. EFD ICMS/IPI e
# EFD-Contribuições são mensais: mesclar meses diferentes levanta
# PeriodError (exit 2 no CLI); a ECD aceita períodos maiores.
merge_files(["jan-parte1.txt", "jan-parte2.txt"], "jan.txt")
for parte in split_file("ano.txt", "partes/", by="month"):
    print(parte)
```

As fórmulas de apuração não são reimplementadas: são as mesmas funções puras
usadas pelo validador (`sped.validation.totals`), que citam os manuais oficiais
na seção "Leiautes e fonte oficial". `merge_files` e `split_file` geram arquivos
com totais estruturais e apuração recalculados — o resultado passa em
`sped validate`. Para obrigações mensais, `split_file` só divide por mês e
`merge_files` só junta arquivos do mesmo mês; um `0000` com `DT_INI` e
`DT_FIN` em meses diferentes é apontado por `SPED-PERIODO-001`, e um `COD_VER`
fora de vigência em `DT_FIN`, por `SPED-VERSAO-001` (EFD ICMS/IPI). Um registro
desconhecido ou com campos a mais interrompe a mescla, a divisão e o recálculo
com `SpedParseError`, para que nenhum dado se perca.

## Exportação

```python
from sped import SpedExport, get_dataframe

exportador = SpedExport("efd.txt")
exportador.csv("saida/")  # <REG>.csv, sem dependências
exportador.frames(library="pandas")  # dict[código] -> DataFrame
exportador.frames(library="polars")
exportador.parquet("saida/")  # <REG>.parquet
exportador.excel("saida/sped.xlsx")
c170 = get_dataframe("efd.txt", "C170")  # atalho de acesso
```

CSV e Excel mantêm os nomes de campos publicados. Em pandas/Polars/Parquet,
mnemônicos repetidos no leiaute oficial (ex.: `ALIQ_PIS` no C170) recebem sufixo
`_2`, `_3`… para que as colunas sejam únicas; as posições dos campos não mudam.

Arquivos SPED vêm de terceiros, e um `NOME` ou `TXT_COMPL` que começa com `=`
viraria fórmula numa planilha. No Excel toda célula é gravada como texto, com
o valor exato do arquivo. O CSV guarda os valores crus; com
`exportador.csv("saida/", safe=True)` (ou `sped export --to csv --csv-safe`)
valores que começam com `=`, `+`, `-`, `@`, tab ou CR recebem um `'` na frente
— inclusive negativos como `-1,00`.

## CLI

```bash
sped info efd.txt
sped validate efd.txt --json          # exit 1 quando há erros
sped validate efd.txt --format sarif  # relatório SARIF 2.1.0
sped export efd.txt --to csv saida/
sped export efd.txt --to parquet saida/
sped export efd.txt --to excel saida/sped.xlsx
sped export efd.txt --to polars --json
sped diff original.txt retificadora.txt --json
sped fix-totals efd.txt -o corrigido.txt
sped summarize efd.txt --dimension CFOP --json
sped apuracao efd.txt --json
sped recompute-apuracao efd.txt -o corrigido.txt
sped merge jan-parte1.txt jan-parte2.txt -o jan.txt   # mesmo mês
sped split ano.txt -o partes/ --by month
```

Todos os comandos aceitam `--json`. Códigos de saída: `0` sucesso (avisos de
validação não falham o comando); `1` o comando encontrou erros (validação,
diff ou apuração); `2` uso inválido ou extra opcional ausente; `3` falha de
leitura/E/S.

## Leiautes e fonte oficial

Os JSON em `src/sped/layouts/<obrigacao>/<COD_VER>.json` contêm todos os
registros e campos extraídos das tabelas publicadas pelo
[Portal SPED](http://sped.rfb.gov.br/item/show/1573) e pela
[CONFAZ](https://www.confaz.fazenda.gov.br/legislacao/arquivo-manuais).
Cada JSON registra `source_url`, `source_date` e vigência. Fontes utilizadas
(todas oficiais, verificadas em 2026-11-20):

- EFD ICMS/IPI — [Guias Práticos e Notas Técnicas do Portal SPED](http://sped.rfb.gov.br/item/show/1573).
- EFD-Contribuições — [Guia Prático v1.32 (item 4175, COD_VER 005)](http://sped.rfb.gov.br/item/show/4175)
  e [v1.35 (item 5837, COD_VER 006)](http://sped.rfb.gov.br/item/show/5837);
  tabela oficial 3.1.1 "Versão do Leiaute".
- ECD — [Manual do Leiaute 8 (item 4217)](http://sped.rfb.gov.br/item/show/4217)
  e [Leiaute 9 (item 7989)](http://sped.rfb.gov.br/item/show/7989);
  `I010.COD_VER_LC` = 8.00 / 9.00.
- ECF — [Manuais dos Leiautes 6 a 12 (item 1644)](http://sped.rfb.gov.br/item/show/1644);
  `0000.COD_VER` = 0006 a 0012.

Scripts geradores (com `--offline` para usar o cache em `tmp/pdf`; exigem
`pip install -e '.[tools]'` pelo `pdfplumber`):

```bash
python scripts/generate_layouts.py
python scripts/generate_layouts_accounting.py
```

As tabelas estruturadas dos manuais oficiais são extraídas pelos scripts, mas
a extração automática de PDF/Word não é perfeita. Para a EFD ICMS/IPI, quando a
extração de uma versão perde linhas, o gerador completa a lacuna com o campo de
mesmo número do Guia Prático v3.2.4 e registra a quantidade em
`metadata.gap_filled_fields` (visível em `layout.gap_filled_fields` e em
`sped info`). Como esse preenchimento já trouxe campos de outra versão (por
exemplo `IND_BENEFICIO`, que só existe a partir de 2027), os registros
divergentes são substituídos por listas conferidas à mão no Guia Prático ou na
Nota Técnica de cada versão, com documento e página anotados em
`scripts/layout_overrides/` (`scripts/layout_fixes.py`). Os testes
`tests/test_layout_golden.py` (lista de campos e nível de mais de 40 registros
da EFD ICMS/IPI e 30 da EFD-Contribuições, conferidos nos Guias Práticos) e
`tests/test_layout_invariants.py` (toda diferença entre versões precisa de uma
fonte em `tests/layout_changes.yaml`) impedem que ruído de extração volte. As
diferenças entre versões da ECD e da ECF ainda não foram conferidas campo a
campo nos manuais e estão marcadas como "NÃO CONFERIDO" nesse arquivo.
Pesquisas posteriores que alteram campos sem criar novo COD_VER são refletidas
no último guia/manual publicado daquela versão.

Domínios de valores ("Valores válidos") da EFD ICMS/IPI só são lidos das notas
"Campo NN (NOME) - Valores válidos: [...]" que citam o nome do campo; muitos
campos não têm domínio extraído (nenhum na EFD ICMS/IPI 020 e 021, na
EFD-Contribuições e na ECD), então a validação não acusa um código fora da
lista nesses campos. A tabela por obrigação e versão, com documento de
origem e campos preenchidos de outra versão, está em
[docs/LAYOUTS.md](docs/LAYOUTS.md).

## Comparação

| | sped-py | [python-sped](https://github.com/Trust-Code/python-sped) | PVA da Receita |
|---|---|---|---|
| Ler arquivos | sim, em streaming | sim (`readfile`, arquivo inteiro em memória) | sim |
| Validar | parte das regras do PVA (catálogo em `RULES`) | formato dos campos | completo, é a referência |
| Escrever / recalcular totais | sim | sim (geração) | não |
| Assinar e transmitir | não | não | sim |
| Tabelas externas | CFOP, NCM, CST, municípios IBGE, IE de 7 UFs | não | todas, atualizadas pela Receita |
| Obrigações | EFD ICMS/IPI, EFD-Contribuições, ECD, ECF (leiautes de 2019 em diante) | EFD ICMS/IPI, EFD-Contribuições, ECD, ECF (leiautes de 2016–2017), FCI | todas |
| Python | ≥ 3.10 | 3.6 (última versão 1.1.4, 2021) | Java, aplicativo desktop |

O sped-py não substitui o PVA: um arquivo sem ocorrências aqui ainda precisa
passar pelo PVA antes da transmissão. As regras que faltam incluem a tabela
5.1.1 de ajustes por UF e boa parte das validações cruzadas entre blocos.

**Nome do pacote:** o python-sped também instala um pacote de nível superior
chamado `sped`. Com os dois instalados no mesmo ambiente, um sobrescreve o
outro; use ambientes separados.

## Desenvolvimento

```bash
python -m pip install -e '.[test]' pytest pytest-cov hypothesis ruff mypy build
python -m ruff check . && python -m ruff format --check .
python -m mypy
python -m build                  # wheel + sdist (hatchling)
python -m pytest -m "not slow"   # suíte padrão, com cobertura ≥ 95%
python -m pytest -m slow --no-cov # streaming de 1 GB (opt-in, sem gate de cobertura)
```

A garantia de memória constante vale para `read()`/`write()`/`IndexedReader`
(leitura e escrita streaming). Operações offline que precisam ver registros de
vários blocos ao mesmo tempo — `validate`, `diff`, `merge`, `split` e os
auxiliares de apuração — materializam os registros em memória; use
`sped split` por período antes de processar arquivos de vários GB com elas.

A suíte inclui testes de propriedade (`write(read(x))` byte-identical,
idempotência dos totais), vetores válidos/inválidos para cada regra e limites
de memória plana (`tracemalloc`) e vazão no streaming de 1 GB.

## Licença

MIT — Hadagalberto Junior. Ver [LICENSE](LICENSE).
