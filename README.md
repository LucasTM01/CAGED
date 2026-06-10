# CAGED Pipeline

Pipeline de microdados do Novo CAGED (MTE) para DuckDB, pronto para análise.

## Setup

### Pré-requisitos
- Python 3.12+
- [`uv`](https://github.com/astral-sh/uv) instalado

### Instalação

```bash
# Na raiz do projeto
uv sync

# Verificar instalação
uv run caged --help
```

## Comandos

### `backfill` — Carga histórica completa

Baixa e ingere toda a série histórica do zero. Rodar uma vez.

```bash
# Série completa desde jan/2020
uv run caged backfill

# Intervalo específico (recomendado para testes)
uv run caged backfill --inicio 2024-01 --fim 2024-03

# Forçar reprocessamento de tudo
uv run caged backfill --inicio 2024-01 --fim 2024-03 --force
```

O comando é **retomável**: se interrompido, rodar novamente continua de onde parou.

### `update` — Atualização incremental

Reprocessa o ano corrente + janela de lookback, detectando arquivos novos ou revisados.
Use em agendamentos mensais.

```bash
# Padrão: ano corrente + 18 meses de lookback
uv run caged update

# Lookback customizado
uv run caged update --lookback-meses 6

# Ano específico
uv run caged update --ano 2024
```

### `status` — Estado do manifesto

Exibe tabela com todos os meses ingeridos, status e contagens.

```bash
uv run caged status
```

### `build-dims` — Tabelas de lookup

Popula as dimensões município, CNAE e CBO a partir das APIs do IBGE.

```bash
uv run caged build-dims

# Recriar do zero
uv run caged build-dims --force
```

## Query de validação

Após ingestão, conecte ao DuckDB (`data/db/caged.duckdb`) e execute:

```sql
SELECT competencia_mov,
       SUM(saldo_ajustado) AS saldo_mensal,
       SUM(SUM(saldo_ajustado)) OVER (ORDER BY competencia_mov) AS estoque_acumulado
FROM fato_movimentacao
WHERE subclasse = 2711000        -- geração de energia elétrica
  AND municipio = 3550308        -- São Paulo
GROUP BY competencia_mov
ORDER BY competencia_mov;
```

## Agendamento do `update`

### Windows — Agendador de Tarefas

Crie uma tarefa para rodar todo dia 20 do mês (após o MTE publicar os dados):

```
Programa: C:\caminho\para\.venv\Scripts\python.exe
Argumentos: -m caged_pipeline.cli update
Diretório: C:\Users\lucas\PycharmProjects\CAGED
```

Ou via PowerShell:
```powershell
$action = New-ScheduledTaskAction -Execute "uv" -Argument "run caged update" -WorkingDirectory "C:\Users\lucas\PycharmProjects\CAGED"
$trigger = New-ScheduledTaskTrigger -Monthly -DaysOfMonth 20 -At "08:00"
Register-ScheduledTask -TaskName "CAGED Update" -Action $action -Trigger $trigger
```

### Linux/macOS — cron

```cron
# Toda dia 20 às 08:00
0 8 20 * * cd /path/to/caged && uv run caged update >> /var/log/caged.log 2>&1
```

## Estrutura do banco (DuckDB)

| Tabela | Descrição |
|--------|-----------|
| `fato_movimentacao` | Todas as movimentações (MOV + FOR − EXC) |
| `manifesto_ingestao` | Controle de ingestão por (ano, mes, fonte) |
| `dim_municipio` | Códigos IBGE → nome/UF/região |
| `dim_cnae` | Subclasses CNAE 2.0 → descrição hierárquica |
| `dim_cbo` | Códigos CBO → título (popule manualmente) |

### Coluna `saldo_ajustado`

O saldo líquido correto já está pré-calculado: `SUM(saldo_ajustado)` retorna o
resultado oficial sem necessidade de tratar EXC separadamente.

- MOV/FOR: `saldo_ajustado = saldo_movimentacao`
- EXC: `saldo_ajustado = -saldo_movimentacao` (cancela o movimento)
