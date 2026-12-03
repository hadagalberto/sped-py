# Desempenho do leitor e do `validate`

Item P2-7 da auditoria de 2026-12 (ver [IMPROVEMENTS-2026-12.md](IMPROVEMENTS-2026-12.md)).

## O que mudou

Antes, `parse_record` validava e convertia todos os campos de todas as linhas
assim que a linha era lida: cerca de 3,8 milhões de chamadas a
`validate_field` e `FieldDef.coerce` para um arquivo de 150 mil linhas,
mesmo quando o código só queria contar registros ou copiar o arquivo.

Agora:

1. **Registros preguiçosos.** O `Record` devolvido pelo leitor guarda os
   valores crus da linha. Um campo só é convertido quando é lido
   (`get`, `values`, `fields`); `raw_get` e `raw_values` não convertem nada.
   `Record(line_no, code, fields, raw)` continua construindo um registro a
   partir de `Field` prontos, e registros preguiçosos e construídos à mão são
   iguais (`==`, `hash`, `repr`, `pickle`) quando têm o mesmo conteúdo.
2. **Validadores compilados.** Cada registro do leiaute vira, uma única vez,
   uma expressão regular para a linha inteira. Cada campo só aceita valores que
   `validate_field` também aceita, de modo que uma linha que casa é válida sem
   mais verificações (datas de calendário são conferidas à parte, com cache).
   Uma linha que não casa passa por `validate_field` campo a campo: as
   mensagens e a ordem delas são as mesmas de antes
   (`tests/test_lazy_records.py` compara as duas implementações para cada
   forma de campo de todos os leiautes embarcados).
3. **`read(..., validate_fields=False)`** pula a validação campo a campo, para
   quem só precisa ler. Registros desconhecidos e linhas com número de campos
   errado continuam sendo relatados.
4. Regras do `validate` que percorriam todos os campos de cada linha (CNPJ/CPF)
   passaram a usar as posições calculadas uma vez por registro.

Correção que veio junto: `str.isdigit()` aceita caracteres como `²`, que o
leitor deixava passar e depois quebrava ao converter (`int("²")`). Campos
numéricos agora aceitam só `0`–`9`.

## Números medidos

Arquivo do plano: EFD ICMS/IPI 019 sintética com o grupo C100/C170/C190
repetido 50.000 vezes (150.064 linhas, 23,1 MB, `tests/test_performance.py`
gera o mesmo arquivo). Windows 11, AMD Ryzen (família 25), CPython 3.15.2,
melhor de duas execuções, sem cobertura.

| Operação | Antes (6f26aba) | Depois | Ganho |
|---|---:|---:|---:|
| `read(p, strict=False)` (com validação de campos) | 23,1 mil linhas/s (3,6 MB/s) | 163–194 mil linhas/s (25–30 MB/s) | 7–8× |
| `read(p, validate_fields=False)` | — | 325–406 mil linhas/s (50–62 MB/s) | 14–17× sobre o leitor antigo |
| `validate(p)` | 11,4–11,9 mil linhas/s | 39–51 mil linhas/s | 3,3–4,3× |

As faixas mostram a variação entre execuções na mesma máquina. O teto do
leitor é a leitura e o corte das linhas (`iter_lines` + `split_line`), cerca de
590 mil linhas/s nessa máquina.

## Como o teste mede

Tempos absolutos variam de máquina para máquina, então
`test_lazy_reader_and_validate_speedup` compara razões dentro do mesmo
processo: ele roda uma cópia do leitor ansioso anterior ao P2-7 sobre as
primeiras 30 mil linhas do arquivo e exige

- `read(..., validate_fields=False)` pelo menos 5× mais rápido por linha;
- `validate()` pelo menos 2× mais rápido que o `validate()` antigo. O tempo
  antigo é estimado por baixo como "leitor ansioso + regras atuais", porque as
  regras atuais não são mais lentas que as antigas.

A cobertura de código instrumenta cada linha e distorce as razões; por isso o
teste se pula sob cobertura e o CI o roda de novo com `--no-cov` em todos os
sistemas e versões de Python. O teste de memória plana (`tracemalloc`) e o de
1 GB (`-m slow`) continuam valendo.

## Reproduzir

```bash
python -m pytest tests/test_performance.py -m "not slow" --no-cov -v
```
