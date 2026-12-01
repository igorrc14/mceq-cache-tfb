"""Analise do Projeto Final MCEQ 12576 - estrategias de cache de build no Bazel.

Vai do arquivo bruto (dados/brutos/cache-experiments.csv) aos numeros,
tabelas e figura do artigo, seguindo o protocolo registrado
(protocolo/Protocolo_do_Projeto_Final.pdf).

Uso:
    python scripts/baixar_dados.py   # obtem e confere o arquivo bruto
    python scripts/analise.py        # gera dados/limpos/ e resultados/

Nao ha sorteio em nenhuma etapa; a execucao e deterministica.
"""
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

RAIZ = Path(__file__).resolve().parents[1]
BRUTO = RAIZ / "dados" / "brutos" / "cache-experiments.csv"
LIMPOS = RAIZ / "dados" / "limpos"
RES = RAIZ / "resultados"

ALPHA = 0.05
NIVEIS = ("no_cache", "external", "local", "remote")
ROTULOS = {
    "no_cache": "Sem cache",
    "external": "Dependências",
    "local": "Local",
    "remote": "Remoto",
}
PARES = [
    ("external", "no_cache"),
    ("local", "no_cache"),
    ("remote", "no_cache"),
    ("local", "external"),
    ("remote", "external"),
    ("remote", "local"),
]


# --------------------------------------------------------------------------- #
# 1. Carga, limpeza e agregacao em blocos (commit -> projeto)
# --------------------------------------------------------------------------- #
def carregar_e_limpar() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict]:
    raw = pd.read_csv(BRUTO)
    total_linhas = int(len(raw))
    projetos_brutos = sorted(raw["project"].unique().tolist())

    por_tipo = {
        ct: {
            "total": int((raw["cache_type"] == ct).sum()),
            "sucesso": int(((raw["cache_type"] == ct) & (raw["status"] == "success")).sum()),
            "falha": int(((raw["cache_type"] == ct) & (raw["status"] != "success")).sum()),
        }
        for ct in NIVEIS
    }

    falhas = raw[raw["status"] != "success"]
    sucesso = raw[
        (raw["status"] == "success")
        & raw["elapsed_time"].notna()
        & (raw["elapsed_time"] > 0)
    ].copy()
    id0_removidos = int((sucesso["id"] == 0).sum())
    apos_warmup = sucesso[sucesso["id"] > 0].copy()

    # Mediana das repeticoes bem-sucedidas por (project, commit, cache_type)
    por_commit = (
        apos_warmup[apos_warmup["cache_type"].isin(NIVEIS)]
        .groupby(["project", "commit", "cache_type"], as_index=False)
        .agg(mediana_s=("elapsed_time", "median"), n_reps=("elapsed_time", "size"))
    )

    piv_commits = por_commit.pivot(
        index=["project", "commit"], columns="cache_type", values="mediana_s"
    )
    piv_reps = por_commit.pivot(
        index=["project", "commit"], columns="cache_type", values="n_reps"
    )

    commits_comuns = piv_commits.dropna(subset=list(NIVEIS)).copy()
    reps_comuns = piv_reps.loc[commits_comuns.index, list(NIVEIS)]
    celulas_comuns = int(reps_comuns.size)
    celulas_menos_5_reps = int((reps_comuns < 5).sum().sum())

    commits_df = commits_comuns.reset_index()

    # Mediana por projeto sobre os commits comuns bem-sucedidos
    blocos = (
        commits_df.groupby("project", as_index=False)
        .agg(
            n_commits=("commit", "size"),
            no_cache=("no_cache", "median"),
            external=("external", "median"),
            local=("local", "median"),
            remote=("remote", "median"),
        )
        .sort_values("project")
        .reset_index(drop=True)
    )

    projetos_validos = set(blocos["project"].tolist())
    excluidos = []
    for p in projetos_brutos:
        if p in projetos_validos:
            continue
        sub = raw[(raw["project"] == p) & (raw["id"] > 0)]
        sub_s = sub[sub["status"] == "success"]
        if len(sub_s) == 0:
            motivo = "nenhum build bem-sucedido apos id > 0"
        else:
            faltantes = [ct for ct in NIVEIS if (sub_s["cache_type"] == ct).sum() == 0]
            if faltantes:
                motivo = f"sem build bem-sucedido em: {', '.join(faltantes)}"
            else:
                motivo = "sem commit comum com build bem-sucedido nos 4 niveis"
        excluidos.append({"project": p, "motivo": motivo})
    excl_df = pd.DataFrame(excluidos)

    contagens = {
        "linhas_brutas": total_linhas,
        "projetos_no_arquivo": len(projetos_brutos),
        "builds_com_falha": int(len(falhas)),
        "pct_falha": float(100.0 * len(falhas) / total_linhas),
        "builds_sucesso": int(len(sucesso)),
        "builds_id0_removidos": id0_removidos,
        "builds_sucesso_pos_warmup": int(len(apos_warmup)),
        "por_cache_type": por_tipo,
        "commits_comuns_k4": int(len(commits_df)),
        "celulas_commit_nivel_comuns": celulas_comuns,
        "celulas_com_menos_de_5_reps": celulas_menos_5_reps,
        "projetos_excluidos": int(len(excl_df)),
        "blocos_projetos_completos": int(len(blocos)),
    }
    return blocos, excl_df, commits_df, contagens


# --------------------------------------------------------------------------- #
# 2. Funcoes estatisticas
# --------------------------------------------------------------------------- #
def holm_adjust(p_values: list[float]) -> list[float]:
    """Ajuste step-down de Holm mantendo monotonicidade."""
    m = len(p_values)
    order = sorted(range(m), key=lambda idx: p_values[idx])
    adjusted = [0.0] * m
    prev = 0.0
    for rank, idx in enumerate(order):
        val = min((m - rank) * p_values[idx], 1.0)
        val = max(val, prev)
        adjusted[idx] = float(val)
        prev = val
    return adjusted


def hodges_lehmann(d: np.ndarray) -> tuple[float, float, float]:
    """Estimador de Hodges-Lehmann (mediana das medias de Walsh) e IC 95%
    pela aproximacao normal da distribuicao de W+ (Hollander & Wolfe)."""
    i, j = np.triu_indices(len(d))
    walsh = np.sort((d[i] + d[j]) / 2.0)
    n, m = len(d), len(walsh)
    z = stats.norm.ppf(0.975)
    k = int(math.floor(n * (n + 1) / 4.0 - z * math.sqrt(n * (n + 1) * (2 * n + 1) / 24.0)))
    k = max(k, 1)
    return float(np.median(walsh)), float(walsh[k - 1]), float(walsh[m - k])


def friedman_e_posthoc(df: pd.DataFrame) -> dict:
    """Friedman nos 4 niveis e Wilcoxon pareado bilateral sobre ln(tempo) + Holm."""
    n = len(df)
    k = len(NIVEIS)
    res_f = stats.friedmanchisquare(*(df[col].to_numpy() for col in NIVEIS))
    chi2_f = float(res_f.statistic)
    p_f = float(res_f.pvalue)
    kendall_w = float(chi2_f / (n * (k - 1)))

    pares_res = []
    if p_f < ALPHA:
        p_brutos = []
        for a, b in PARES:
            d = np.log(df[a].to_numpy()) - np.log(df[b].to_numpy())
            n_zeros = int((d == 0).sum())
            w_res = stats.wilcoxon(d, alternative="two-sided", zero_method="wilcox")
            d_nz = d[d != 0]
            postos = stats.rankdata(np.abs(d_nz))
            w_mais = float(postos[d_nz > 0].sum())
            w_menos = float(postos[d_nz < 0].sum())
            r_rb = float((w_mais - w_menos) / (w_mais + w_menos))
            hl_d, lo_d, hi_d = hodges_lehmann(d)
            p_b = float(w_res.pvalue)
            p_brutos.append(p_b)
            pares_res.append({
                "par": f"{a} vs {b}",
                "a": a,
                "b": b,
                "n": n,
                "n_zeros": n_zeros,
                "W": float(w_res.statistic),
                "p_bruto": p_b,
                "hodges_lehmann_d": hl_d,
                "razao_hl": math.exp(hl_d),
                "ic95_razao_hl": [math.exp(lo_d), math.exp(hi_d)],
                "rank_biserial": r_rb,
            })
        p_holms = holm_adjust(p_brutos)
        for item, ph in zip(pares_res, p_holms):
            item["p_holm"] = ph
            item["significativo_holm"] = ph < ALPHA

    return {
        "teste": "Friedman para blocos completos (projeto = bloco)",
        "n_blocos": n,
        "k": k,
        "gl": k - 1,
        "chi2_F": chi2_f,
        "p": p_f,
        "kendall_W": kendall_w,
        "decisao_H0": "rejeitada" if p_f < ALPHA else "nao rejeitada",
        "posthoc_wilcoxon_holm": pares_res,
    }


def helmert_ortonormal(k: int) -> np.ndarray:
    """Matriz de contrastes Helmert ortonormalizada (k-1 x k)."""
    c = np.zeros((k - 1, k))
    for i in range(k - 1):
        m = k - i - 1
        c[i, i] = m
        c[i, i + 1 :] = -1.0
        c[i] /= np.linalg.norm(c[i])
    return c


def anova_blocos_sensibilidade(df: pd.DataFrame) -> dict:
    """ANOVA em blocos sobre ln(tempo), Mauchly, Greenhouse-Geisser e t pareado + Holm."""
    y = np.log(df[list(NIVEIS)].to_numpy())
    n, k = y.shape
    grand = y.mean()
    row_m = y.mean(axis=1, keepdims=True)
    col_m = y.mean(axis=0, keepdims=True)

    ss_trat = float(n * np.sum((col_m - grand) ** 2))
    ss_bloco = float(k * np.sum((row_m - grand) ** 2))
    ss_tot = float(np.sum((y - grand) ** 2))
    ss_erro = float(ss_tot - ss_trat - ss_bloco)

    df_trat = k - 1
    df_bloco = n - 1
    df_erro = (n - 1) * (k - 1)
    ms_trat = ss_trat / df_trat
    ms_erro = ss_erro / df_erro
    f_val = float(ms_trat / ms_erro)
    p_anova = float(stats.f.sf(f_val, df_trat, df_erro))
    eta2_p = float(ss_trat / (ss_trat + ss_erro))

    # Residuos da ANOVA em blocos
    resid = (y - row_m - col_m + grand).ravel()
    sw_resid = stats.shapiro(resid)

    # Esfericidade de Mauchly e epsilon de Greenhouse-Geisser
    c_mat = helmert_ortonormal(k)
    s_cov = np.cov(y, rowvar=False, ddof=1)
    s_c = c_mat @ s_cov @ c_mat.T
    p_dim = k - 1
    tr_sc = float(np.trace(s_c))
    det_sc = float(np.linalg.det(s_c))
    w_mauchly = float(det_sc / ((tr_sc / p_dim) ** p_dim))
    f_mauchly = (2 * p_dim**2 + p_dim + 2) / (6.0 * p_dim * (n - 1))
    chi2_mauchly = float(-(n - 1) * (1.0 - f_mauchly) * math.log(w_mauchly))
    df_mauchly = p_dim * (p_dim + 1) // 2 - 1
    p_mauchly = float(stats.chi2.sf(chi2_mauchly, df_mauchly))

    eps_gg = float((tr_sc**2) / (p_dim * np.trace(s_c @ s_c)))
    eps_gg = max(1.0 / p_dim, min(eps_gg, 1.0))
    p_gg = float(stats.f.sf(f_val, eps_gg * df_trat, eps_gg * df_erro))

    # Pos-teste t pareado bilateral com ajuste de Holm
    tcrit = stats.t.ppf(0.975, n - 1)
    p_brutos = []
    pares_t = []
    for a, b in PARES:
        d = np.log(df[a].to_numpy()) - np.log(df[b].to_numpy())
        mean_d = float(d.mean())
        dp_d = float(d.std(ddof=1))
        ep_d = dp_d / math.sqrt(n)
        t_stat, p_val = stats.ttest_1samp(d, 0.0, alternative="two-sided")
        p_b = float(p_val)
        p_brutos.append(p_b)
        pares_t.append({
            "par": f"{a} vs {b}",
            "t": float(t_stat),
            "gl": n - 1,
            "p_bruto": p_b,
            "media_d": mean_d,
            "dp_d": dp_d,
            "razao_geometrica": math.exp(mean_d),
            "ic95_razao": [math.exp(mean_d - tcrit * ep_d), math.exp(mean_d + tcrit * ep_d)],
            "d_z": float(mean_d / dp_d),
        })
    for item, ph in zip(pares_t, holm_adjust(p_brutos)):
        item["p_holm"] = ph
        item["significativo_holm"] = ph < ALPHA

    return {
        "teste": "ANOVA em blocos completos sobre ln(tempo)",
        "n_blocos": n,
        "k": k,
        "df_trat": df_trat,
        "df_bloco": df_bloco,
        "df_erro": df_erro,
        "F": f_val,
        "p_nao_corrigido": p_anova,
        "eta2_parcial": eta2_p,
        "shapiro_wilk_residuos": {"W": float(sw_resid.statistic), "p": float(sw_resid.pvalue)},
        "mauchly": {
            "W": w_mauchly,
            "chi2": chi2_mauchly,
            "gl": df_mauchly,
            "p": p_mauchly,
            "esfericidade_violada": p_mauchly < ALPHA,
        },
        "greenhouse_geisser": {
            "epsilon": eps_gg,
            "df1_corrigido": float(eps_gg * df_trat),
            "df2_corrigido": float(eps_gg * df_erro),
            "p_corrigido": p_gg,
        },
        "posthoc_t_holm": pares_t,
    }


def descritiva(df: pd.DataFrame) -> pd.DataFrame:
    linhas = {}
    for col in NIVEIS:
        s = df[col]
        linhas[col] = {
            "estrategia": ROTULOS[col],
            "n": int(len(s)),
            "media_s": float(s.mean()),
            "dp_s": float(s.std(ddof=1)),
            "q1_s": float(s.quantile(0.25)),
            "mediana_s": float(s.median()),
            "q3_s": float(s.quantile(0.75)),
            "min_s": float(s.min()),
            "max_s": float(s.max()),
        }
    return pd.DataFrame(linhas).T


# --------------------------------------------------------------------------- #
# 3. Figura 1 em dois paineis (distribuicao + dispersao log-log)
# --------------------------------------------------------------------------- #
def gerar_figura1(df: pd.DataFrame, caminho_base: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({
        "font.size": 8.5,
        "axes.spines.top": False,
        "axes.spines.right": False,
    })

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(7.0, 3.0))

    # Painel (a): Distribuicao nos 4 niveis com linhas pareadas por projeto
    posicoes = np.arange(1, len(NIVEIS) + 1)
    dados_mat = df[list(NIVEIS)].to_numpy()
    cores_niveis = ["#6c757d", "#e69f00", "#0072b2", "#009e73"]

    for linha in dados_mat:
        ax1.plot(posicoes, linha, color="#9aa5b1", lw=0.55, alpha=0.22, zorder=1)

    bp = ax1.boxplot(
        [df[c].to_numpy() for c in NIVEIS],
        positions=posicoes,
        widths=0.46,
        patch_artist=True,
        showfliers=False,
        medianprops={"color": "#111111", "linewidth": 1.6},
        whiskerprops={"color": "#444444", "linewidth": 0.9},
        capprops={"color": "#444444", "linewidth": 0.9},
        zorder=3,
    )
    for patch, cor in zip(bp["boxes"], cores_niveis):
        patch.set_facecolor(cor)
        patch.set_alpha(0.65)
        patch.set_edgecolor("#222222")
        patch.set_linewidth(0.8)

    # Pontos com leve deslocamento deterministico para transparencia da dispersao
    offsets = np.linspace(-0.10, 0.10, len(df))
    for idx, (col, cor) in enumerate(zip(NIVEIS, cores_niveis), start=1):
        ax1.scatter(
            np.full(len(df), idx) + offsets,
            df[col].to_numpy(),
            s=8,
            color=cor,
            alpha=0.55,
            edgecolors="none",
            zorder=2,
        )

    ax1.set_yscale("log")
    ax1.set_xticks(posicoes)
    ax1.set_xticklabels(["Sem cache", "Dep.\n(external)", "Local", "Remoto"], fontsize=8)
    ax1.set_ylabel("Tempo de build por projeto (s, escala log)")
    ax1.set_title("(a) Distribuição entre estratégias (n = 69)", fontsize=9, fontweight="bold", pad=6)
    ax1.grid(True, axis="y", which="major", color="#e6e6e6", lw=0.6, zorder=0)

    # Painel (b): Scatter plot log-log (Sem cache vs. estrategias com cache)
    x_base = df["no_cache"].to_numpy()
    estilo_cache = [
        ("external", "Dependências (external)", "#e69f00", "^"),
        ("local", "Cache local (local)", "#0072b2", "o"),
        ("remote", "Cache remoto (remote)", "#009e73", "s"),
    ]
    for col, rotulo, cor, marker in estilo_cache:
        ax2.scatter(
            x_base,
            df[col].to_numpy(),
            s=14,
            color=cor,
            marker=marker,
            alpha=0.72,
            edgecolors="white",
            linewidths=0.35,
            label=rotulo,
            zorder=3,
        )

    all_vals = df[list(NIVEIS)].to_numpy().ravel()
    lo = float(all_vals.min()) * 0.72
    hi = float(all_vals.max()) * 1.38
    ax2.plot([lo, hi], [lo, hi], color="#444444", lw=1.0, ls="--", zorder=2)
    ax2.text(
        hi * 0.85,
        lo * 1.45,
        "abaixo da reta (y = x):\ncache mais rápido",
        ha="right",
        va="bottom",
        fontsize=7.3,
        color="#444444",
    )
    ax2.set_xscale("log")
    ax2.set_yscale("log")
    ax2.set_xlim(lo, hi)
    ax2.set_ylim(lo, hi)
    ax2.set_xlabel("Tempo sem cache (s, escala log)")
    ax2.set_ylabel("Tempo com cache (s, escala log)")
    ax2.set_title("(b) Dispersão pareada vs. sem cache", fontsize=9, fontweight="bold", pad=6)
    ax2.grid(True, which="major", color="#e6e6e6", lw=0.6, zorder=0)
    ax2.legend(loc="upper left", frameon=True, framealpha=0.92, fontsize=7.2, borderpad=0.35)

    fig.tight_layout(w_pad=1.6)
    fig.savefig(caminho_base.with_suffix(".png"), dpi=300)
    fig.savefig(caminho_base.with_suffix(".pdf"))
    plt.close(fig)


# --------------------------------------------------------------------------- #
# 4. Execucao principal
# --------------------------------------------------------------------------- #
def main() -> None:
    LIMPOS.mkdir(parents=True, exist_ok=True)
    RES.mkdir(parents=True, exist_ok=True)

    blocos, excl_df, commits_df, contagens = carregar_e_limpar()
    blocos.to_csv(LIMPOS / "blocos_projetos_k4.csv", index=False, float_format="%.4f")
    excl_df.to_csv(LIMPOS / "excluidos_projetos.csv", index=False)

    desc = descritiva(blocos)
    desc.to_csv(RES / "tabela1_descritiva.csv", float_format="%.4f")

    confirmatorio = friedman_e_posthoc(blocos)
    sensibilidade = anova_blocos_sensibilidade(blocos)

    # Tabela 2 com o pos-teste Wilcoxon-Holm
    pd.DataFrame(confirmatorio["posthoc_wilcoxon_holm"]).to_csv(
        RES / "tabela2_posthoc.csv", index=False, float_format="%.6f"
    )

    gerar_figura1(blocos, RES / "figura1_cache_bazel")

    # Analises exploratorias (fora do protocolo)
    explor = {}

    # (a) Taxa de projetos mais rapidos / mais lentos em cada par
    taxas_pares = []
    for a, b in PARES:
        diff = blocos[a] - blocos[b]
        n_rap = int((diff < 0).sum())
        n_len = int((diff > 0).sum())
        n_eq = int((diff == 0).sum())
        taxas_pares.append({
            "par": f"{a} vs {b}",
            "n_a_mais_rapido": n_rap,
            "n_a_mais_lento": n_len,
            "n_empates": n_eq,
            "pct_a_mais_rapido": float(100.0 * n_rap / len(blocos)),
        })
    explor["taxas_pareadas"] = taxas_pares

    # (b) Estratificacao por duracao base (builds curtos vs builds longos pela mediana de no_cache)
    mediana_base = float(blocos["no_cache"].median())
    curtos = blocos[blocos["no_cache"] < mediana_base].reset_index(drop=True)
    longos = blocos[blocos["no_cache"] >= mediana_base].reset_index(drop=True)
    explor["estratificacao_duracao"] = {
        "corte_mediana_no_cache_s": mediana_base,
        "builds_curtos": friedman_e_posthoc(curtos),
        "builds_longos": friedman_e_posthoc(longos),
    }

    # (c) Robustez no nivel dos 828 commits comuns (apenas Friedman + Kendall W + medianas)
    f_comm = stats.friedmanchisquare(*(commits_df[c].to_numpy() for c in NIVEIS))
    explor["nivel_commits"] = {
        "n_commits": int(len(commits_df)),
        "chi2_F": float(f_comm.statistic),
        "p": float(f_comm.pvalue),
        "kendall_W": float(f_comm.statistic / (len(commits_df) * (len(NIVEIS) - 1))),
        "medianas_s": {c: float(commits_df[c].median()) for c in NIVEIS},
    }

    # Contagem total de testes inferenciais realizados
    n_testes_conf = 1 + len(confirmatorio["posthoc_wilcoxon_holm"])
    n_testes_sens = 1 + 1 + 1 + len(sensibilidade["posthoc_t_holm"])  # ANOVA + Mauchly + SW_resid + 6 t
    n_testes_expl = (
        1 + len(explor["estratificacao_duracao"]["builds_curtos"]["posthoc_wilcoxon_holm"])
        + 1 + len(explor["estratificacao_duracao"]["builds_longos"]["posthoc_wilcoxon_holm"])
        + 1
    )

    resultados = {
        "fonte": {
            "artigo": "Zheng, Adams e Hassan (2024), Empirical Software Engineering, DOI 10.1007/s10664-024-10497-x",
            "repositorio": "SAILResearch/replication-23-shenyu-bazel_usage",
            "commit": "f73c9ad12447f69633a235bab9105c2e9a2dcf19",
            "arquivo": "data/processed/cache-experiments.csv",
        },
        "contagens": contagens,
        "alpha": ALPHA,
        "descritiva": desc.to_dict(orient="index"),
        "confirmatorio_friedman": confirmatorio,
        "sensibilidade_anova_blocos": sensibilidade,
        "exploratorias": explor,
        "n_testes_inferenciais": {
            "confirmatorios": n_testes_conf,
            "sensibilidade": n_testes_sens,
            "exploratorios": n_testes_expl,
            "total": n_testes_conf + n_testes_sens + n_testes_expl,
        },
    }
    (RES / "resultados.json").write_text(
        json.dumps(resultados, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    # Resumo no terminal
    print("CONTAGENS:", json.dumps(contagens, indent=2, ensure_ascii=False))
    print("\nTABELA 1 (DESCRITIVA):\n", desc.to_string())
    print(
        f"\nFRIEDMAN: chi2({confirmatorio['gl']}) = {confirmatorio['chi2_F']:.3f}, "
        f"p = {confirmatorio['p']:.4g}, W_Kendall = {confirmatorio['kendall_W']:.4f}"
    )
    print("\nPOS-TESTE WILCOXON + HOLM (sobre ln(tempo)):")
    for p in confirmatorio["posthoc_wilcoxon_holm"]:
        print(
            f"  {p['par']:22s} | HL={p['razao_hl']:.3f} [{p['ic95_razao_hl'][0]:.3f}; {p['ic95_razao_hl'][1]:.3f}] "
            f"| r_rb={p['rank_biserial']:.3f} | p_holm={p['p_holm']:.4g} | zeros={p['n_zeros']}"
        )
    print(
        f"\nANOVA SENSIBILIDADE (ln): F({sensibilidade['df_trat']}, {sensibilidade['df_erro']}) = "
        f"{sensibilidade['F']:.3f}, p = {sensibilidade['p_nao_corrigido']:.4g}, "
        f"eta2_p = {sensibilidade['eta2_parcial']:.4f}"
    )
    print(
        f"  Mauchly W = {sensibilidade['mauchly']['W']:.4f}, p = {sensibilidade['mauchly']['p']:.4g} | "
        f"GG eps = {sensibilidade['greenhouse_geisser']['epsilon']:.4f}, "
        f"p_GG = {sensibilidade['greenhouse_geisser']['p_corrigido']:.4g}"
    )


if __name__ == "__main__":
    main()
