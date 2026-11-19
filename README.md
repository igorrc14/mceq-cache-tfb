# Cache em memória × consulta direta ao SGBD em APIs web (TechEmpower Round 23)

Projeto Final de MCEQ 12576 (PUC-Campinas, 2º semestre de 2026).
Equipe: Igor Ribeiro Cunha e Pedro Pelaes Malinconico.

## Pergunta de pesquisa

Em implementações de frameworks web avaliadas sob carga padronizada no TechEmpower Framework
Benchmarks, o acesso a dados via cache em memória está associado a menor latência média por
requisição do que a consulta direta ao SGBD?

- H0: μ_d = 0, com d_i = ln(latência com cache_i) − ln(latência SGBD_i)
- H1 (unilateral): μ_d < 0
- Estudo observacional, desenho pareado (implementação como bloco), α = 0,05.
- O plano completo está em [`protocolo/Protocolo_do_Projeto_Final.pdf`](protocolo/Protocolo_do_Projeto_Final.pdf),
  registrado antes da execução da análise.

## Dados

| Item | Valor |
|---|---|
| Fonte | TechEmpower Framework Benchmarks, Round 23 |
| Arquivo | <https://www.techempower.com/benchmarks/results/round23/ph.json> |
| Execução | "Continuous Benchmarking Run 2025-01-30" (uuid 91a66052-9d86-446c-b31a-eadbd669ed08), 30/01 a 06/02/2025, ambiente Citrine |
| Versão do benchmark | commit `523534bb61450e3522d775a749ad060753e26e3a` de [TechEmpower/FrameworkBenchmarks](https://github.com/TechEmpower/FrameworkBenchmarks) |
| SHA-256 do arquivo | `9300a12950f64852af228556e342896e971122cf821433382d7f8b6d432c1023` |
| Data de acesso | 17/11/2026 |
| Licença | BSD 3-Clause (código do benchmark). O arquivo de resultados não declara licença própria, por isso não é versionado aqui: o script de download o obtém da fonte e confere o SHA-256. |

## Como reexecutar

Requer Python 3.10 ou superior.

```bash
pip install -r requirements.txt
python scripts/baixar_dados.py   # baixa dados/brutos/ph.json e confere o SHA-256
python scripts/analise.py        # gera dados/limpos/ e resultados/
```

A análise é determinística (não há sorteio). Os números impressos no terminal e gravados em
`resultados/resultados.json` são os do artigo.

## Estrutura

```
dados/brutos/ph.json                 arquivo original (baixado pelo script, não versionado)
dados/limpos/pares_n20.csv           111 pares válidos com latências em ms, d_i e razão
dados/limpos/excluidos_n20.csv       10 pares excluídos e o motivo
resultados/tabela1_descritiva.csv    Tabela 1 do artigo
resultados/figura1_dispersao.{png,pdf}  Figura 1 do artigo
resultados/resultados.json           todos os testes, efeitos e ICs
protocolo/                           protocolo registrado antes da análise
scripts/baixar_dados.py              download e checagem de integridade
scripts/analise.py                   limpeza, testes, tabela e figura
```

## Regras aplicadas (conforme o protocolo)

1. Pares: implementações presentes nos testes `query` e `cached-query`, no nível de 20
   consultas/objetos por requisição (512 conexões, 15 s).
2. Exclusão: o par sai se, nesse nível, qualquer um dos dois testes tiver `latencyAvg`
   ausente ou contadores de erro maiores que zero (`connect`, `read`, `write`, `timeout`, `5xx`).
3. Shapiro-Wilk sobre d_i (α = 0,05). Normalidade não rejeitada: t pareado unilateral é o
   teste confirmatório. Rejeitada: Wilcoxon de postos sinalizados unilateral. O outro teste
   é relatado como análise de sensibilidade.
4. Efeito: razão geométrica com IC 95% e d_z (t); estimador de Hodges-Lehmann com IC 95% e
   correlação rank-biserial (Wilcoxon).

Análises fora do protocolo (uma implementação por projeto; níveis de 1, 10 e 20 consultas)
ficam em `resultados.json`, na chave `exploratorias`, e são relatadas como exploratórias.
