# Estratégias de Cache de Build no Bazel em CI (Zheng, Adams e Hassan, 2024)

Projeto Final de MCEQ 12576 (PUC-Campinas, 2º semestre de 2026).  
Equipe: Igor Ribeiro Cunha (RA 24004831) e Pedro Pelaes Malinconico (RA 24010009).

## Pergunta de pesquisa

Em projetos open-source com Bazel avaliados no experimento de Zheng, Adams e Hassan (2024), o tempo de build por projeto difere entre as estratégias sem cache (`no_cache`), cache de dependências (`external`), cache local (`local`) e cache remoto (`remote`)?

- **H0:** `Me_sem = Me_dep = Me_local = Me_remoto` (o tempo de build não difere entre as 4 estratégias dentro de cada projeto).
- **H1 (bilateral):** ao menos uma estratégia difere das demais (teste omnibus para $k = 4$).
- **Desenho:** reanálise de experimento publicado em Delineamento em Blocos Completos (projeto = bloco, $n = 69$ blocos completos, $k = 4$ tratamentos), $\alpha = 0{,}05$.
- O protocolo completo registrado antes da análise está em [`protocolo/Protocolo_do_Projeto_Final.pdf`](protocolo/Protocolo_do_Projeto_Final.pdf).

## Dados

| Item | Valor |
|---|---|
| Artigo de origem | Zheng, S.; Adams, B.; Hassan, A. E. *Does using Bazel help speed up continuous integration builds?* Empirical Software Engineering, v. 29, n. 5, art. 110, 2024. DOI: `10.1007/s10664-024-10497-x` |
| Pacote de replicação | [`SAILResearch/replication-23-shenyu-bazel_usage`](https://github.com/SAILResearch/replication-23-shenyu-bazel_usage) |
| Commit fixado | `f73c9ad12447f69633a235bab9105c2e9a2dcf19` |
| Arquivo bruto | `data/processed/cache-experiments.csv` (95.861 linhas) |
| SHA-256 do arquivo | `b9fc672968bff827a8c9ee9d6e941b8a59dc7fe1bd5031ccd9b54ead04700705` |
| Data de acesso | 30/11/2026 |
| Licença / ressalva | O repositório original não possui arquivo `LICENSE`. Por isso, o CSV bruto **não** é versionado neste repositório: `scripts/baixar_dados.py` o baixa da fonte no commit fixado e confere o SHA-256, para uso estritamente acadêmico. |

## Como reexecutar

Requer Python 3.12 ou superior (as versões fixadas em `requirements.txt` não instalam em versões anteriores).

```bash
pip install -r requirements.txt
python scripts/baixar_dados.py   # baixa dados/brutos/cache-experiments.csv e confere o SHA-256
python scripts/analise.py        # gera dados/limpos/ e resultados/
```

A análise é 100% determinística (não há sorteio). Os números impressos no terminal e gravados em `resultados/resultados.json` reproduzem exatamente os do artigo.

## Estrutura

```text
dados/brutos/cache-experiments.csv        arquivo original (baixado pelo script, não versionado)
dados/limpos/blocos_projetos_k4.csv       69 blocos completos × 4 estratégias (s)
dados/limpos/excluidos_projetos.csv       2 projetos sem bloco completo e motivo
resultados/tabela1_descritiva.csv         Tabela 1 do artigo
resultados/tabela2_posthoc.csv            Tabela 2 (pós-teste Wilcoxon + Holm)
resultados/figura1_cache_bazel.{png,pdf}  Figura 1 do artigo (2 painéis)
resultados/resultados.json                testes confirmatórios, sensibilidade e exploratórios
protocolo/Protocolo_do_Projeto_Final.pdf  protocolo registrado antes da análise
scripts/baixar_dados.py                   download e checagem de integridade
scripts/analise.py                        limpeza, testes, tabelas e figura
```

## Regras aplicadas e decisões técnicas

1. **Limpeza:** filtram-se apenas builds bem-sucedidos (`status == 'success'`, `elapsed_time > 0`, excluindo 21.902 falhas = 22,8%), descarta-se o commit inicial `id == 0` (*cold start*/cache vazio) e mantêm-se somente commits com pelo menos uma repetição bem-sucedida em cada um dos 4 níveis (828 commits comuns em 69 projetos; 2 projetos excluídos: `grpc-proto` e `tflite-support`).
2. **Agregação em blocos:** em cada célula `(projeto, commit, estratégia)` toma-se a mediana das repetições bem-sucedidas disponíveis (mínimo 1) e, depois, a mediana por projeto dentro de cada estratégia. O protocolo cita "5 repetições" por commit, mas nem toda célula tem exatamente 5: das 3.312 células dos commits comuns, 59 têm menos de 5 repetições bem-sucedidas e 11 têm mais de 5 (até 10, no cache remoto de `autodiff_autodiff` e `bazelbuild_bazel-toolchains`, que aparecem com execuções extras no arquivo original). Em todos os casos usa-se a mediana das repetições bem-sucedidas existentes.
3. **Teste principal (Friedman + Wilcoxon-Holm):** Friedman nos 69 blocos ($W$ de Kendall). Como $p < 0{,}05$, aplica-se Wilcoxon pareado bilateral sobre as **diferenças logarítmicas** $d_i = \ln(T_{A,i}) - \ln(T_{B,i})$ com `zero_method="wilcox"` (diferenças nulas descartadas) e ajuste step-down de **Holm** para os 6 pares. A razão de tempos de Hodges-Lehmann ($\exp(\text{HL}(d_i))$) e seu IC 95% são calculados pela mediana das médias de Walsh com aproximação normal de Hollander & Wolfe.
4. **Sensibilidade:** ANOVA em blocos sobre $\ln(\text{tempo})$ com teste de esfericidade de Mauchly, correção de Greenhouse-Geisser, $\eta^2_p$ e pós-teste *t* pareado com ajuste de Holm.
