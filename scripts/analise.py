"""Analise do Projeto Final MCEQ 12576 - cache em memoria x consulta direta ao SGBD.

Vai do arquivo bruto (dados/brutos/ph.json) aos numeros, tabela e figura do artigo,
seguindo o protocolo registrado (protocolo/Protocolo_do_Projeto_Final.pdf).

Uso:
    python scripts/baixar_dados.py   # obtem e confere o arquivo bruto
    python scripts/analise.py        # gera dados/limpos/ e resultados/

Nao ha sorteio em nenhuma etapa; a execucao e deterministica.
"""
import json
import math
import re
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

RAIZ = Path(__file__).resolve().parents[1]
BRUTO = RAIZ / "dados" / "brutos" / "ph.json"
LIMPOS = RAIZ / "dados" / "limpos"
RES = RAIZ / "resultados"

ALPHA = 0.05            # fixado no protocolo
N_CONFIRMATORIO = 20    # consultas/objetos por requisicao (nivel do protocolo)
CAMPOS_ERRO = ("connect", "read", "write", "timeout", "5xx")


# --------------------------------------------------------------------------- #
# 1. Carga e limpeza
# --------------------------------------------------------------------------- #
def para_ms(valor: str) -> float:
    """Converte '216.45us', '1.17ms' ou '2.1s' para milissegundos."""
    m = re.fullmatch(r"([\d.]+)(us|ms|s)", valor.strip())
    if not m:
        raise ValueError(f"latencia em formato inesperado: {valor!r}")
    v, u = float(m.group(1)), m.group(2)
    return v / 1000 if u == "us" else v * 1000 if u == "s" else v


def motivo_exclusao(entrada: dict) -> str | None:
    if "latencyAvg" not in entrada:
        return "latencyAvg ausente"
    erros = [c for c in CAMPOS_ERRO if entrada.get(c, 0)]
    return "erro: " + ",".join(erros) if erros else None


def montar_pares(d: dict, n_consultas: int) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Retorna (pares validos, pares excluidos com motivo) para um nivel de consultas."""
    q, c = d["rawData"]["query"], d["rawData"]["cached-query"]
    iq = d["queryIntervals"].index(n_consultas)
    ic = d["cachedQueryIntervals"].index(n_consultas)
    meta = {m["name"]: m for m in d["testMetadata"]}
    validos, excluidos = [], []
    for nome in sorted(set(q) & set(c)):
        eq, ec = q[nome][iq], c[nome][ic]
        mq, mc = motivo_exclusao(eq), motivo_exclusao(ec)
        if mq or mc:
            excluidos.append({"implementacao": nome,
                              "motivo_query": mq or "", "motivo_cached": mc or ""})
            continue
        m = meta.get(nome, {})
        validos.append({
            "implementacao": nome,
            "projeto": m.get("project_name", nome),
            "linguagem": m.get("language", ""),
            "banco": m.get("database", ""),
            "lat_sgbd_ms": para_ms(eq["latencyAvg"]),
            "lat_cache_ms": para_ms(ec["latencyAvg"]),
        })
    df = pd.DataFrame(validos)
    df["d"] = np.log(df["lat_cache_ms"]) - np.log(df["lat_sgbd_ms"])
    df["razao"] = df["lat_cache_ms"] / df["lat_sgbd_ms"]
    return df, pd.DataFrame(excluidos)


# --------------------------------------------------------------------------- #
# 2. Estatisticas
# --------------------------------------------------------------------------- #
def teste_t(d: np.ndarray) -> dict:
    n = len(d)
    media, dp = d.mean(), d.std(ddof=1)
    t, p = stats.ttest_1samp(d, 0.0, alternative="less")
    tcrit = stats.t.ppf(0.975, n - 1)
    ep = dp / math.sqrt(n)
    return {
        "teste": "t pareado unilateral (H1: mu_d < 0) sobre d = ln(cache) - ln(SGBD)",
        "n": n, "gl": n - 1, "t": float(t), "p": float(p),
        "media_d": float(media), "dp_d": float(dp),
        "razao_geometrica": math.exp(media),
        "ic95_razao": [math.exp(media - tcrit * ep), math.exp(media + tcrit * ep)],
        "d_z": float(media / dp),
    }


def hodges_lehmann(d: np.ndarray) -> tuple[float, float, float]:
    """Estimador de Hodges-Lehmann (mediana das medias de Walsh) e IC 95%
    pela aproximacao normal da distribuicao de W+ (Hollander & Wolfe)."""
    i, j = np.triu_indices(len(d))
    walsh = np.sort((d[i] + d[j]) / 2)
    n, m = len(d), len(walsh)
    z = stats.norm.ppf(0.975)
    k = int(math.floor(n * (n + 1) / 4 - z * math.sqrt(n * (n + 1) * (2 * n + 1) / 24)))
    k = max(k, 1)
    return float(np.median(walsh)), float(walsh[k - 1]), float(walsh[m - k])


def teste_wilcoxon(d: np.ndarray) -> dict:
    res = stats.wilcoxon(d, alternative="less")
    postos = stats.rankdata(np.abs(d))
    w_mais, w_menos = postos[d > 0].sum(), postos[d < 0].sum()
    hl, lo, hi = hodges_lehmann(d)
    return {
        "teste": "Wilcoxon de postos sinalizados unilateral (H1: pseudomediana de d < 0)",
        "n": len(d), "W": float(res.statistic), "p": float(res.pvalue),
        "hodges_lehmann_d": hl,
        "razao_hl": math.exp(hl), "ic95_razao_hl": [math.exp(lo), math.exp(hi)],
        "rank_biserial": float((w_mais - w_menos) / (w_mais + w_menos)),
    }


def descritiva(df: pd.DataFrame) -> pd.DataFrame:
    linhas = {}
    for col, rotulo in (("lat_sgbd_ms", "Latencia SGBD (ms)"),
                        ("lat_cache_ms", "Latencia cache (ms)"),
                        ("razao", "Razao cache/SGBD")):
        s = df[col]
        linhas[rotulo] = {"n": len(s), "media": s.mean(), "dp": s.std(ddof=1),
                          "q1": s.quantile(.25), "mediana": s.median(),
                          "q3": s.quantile(.75), "min": s.min(), "max": s.max()}
    return pd.DataFrame(linhas).T


# --------------------------------------------------------------------------- #
# 3. Figura
# --------------------------------------------------------------------------- #
def figura(df: pd.DataFrame, caminho_base: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    plt.rcParams.update({"font.size": 8, "axes.spines.top": False,
                         "axes.spines.right": False})
    fig, ax = plt.subplots(figsize=(3.3, 2.9))
    ax.scatter(df["lat_sgbd_ms"], df["lat_cache_ms"], s=14, color="#2a6db0",
               alpha=0.75, edgecolors="white", linewidths=0.4, zorder=3)
    lo = min(df["lat_sgbd_ms"].min(), df["lat_cache_ms"].min()) * 0.7
    hi = max(df["lat_sgbd_ms"].max(), df["lat_cache_ms"].max()) * 1.4
    ax.plot([lo, hi], [lo, hi], color="#555555", lw=1, ls="--", zorder=2)
    ax.text(lo * 1.3, hi / 1.5, "tracejado: y = x\n(sem diferença)", ha="left", va="top",
            fontsize=7, color="#555555")
    ax.text(hi / 1.3, lo * 1.4, "abaixo da reta:\ncache mais rápido", ha="right",
            va="bottom", fontsize=7, color="#555555")
    ax.set_xscale("log"); ax.set_yscale("log")
    ax.set_xlim(lo, hi); ax.set_ylim(lo, hi)
    ax.set_xlabel("Latência média – consulta ao SGBD (ms, escala log)")
    ax.set_ylabel("Latência média – cache (ms, escala log)")
    ax.grid(True, which="major", color="#e6e6e6", lw=0.6, zorder=0)
    fig.tight_layout()
    fig.savefig(caminho_base.with_suffix(".png"), dpi=300)
    fig.savefig(caminho_base.with_suffix(".pdf"))
    plt.close(fig)


# --------------------------------------------------------------------------- #
# 4. Execucao
# --------------------------------------------------------------------------- #
def main() -> None:
    LIMPOS.mkdir(parents=True, exist_ok=True)
    RES.mkdir(parents=True, exist_ok=True)
    d = json.loads(BRUTO.read_text(encoding="utf-8"))

    q, c = d["rawData"]["query"], d["rawData"]["cached-query"]
    contagens = {
        "implementacoes_no_arquivo": len(d["frameworks"]),
        "com_teste_query": len(q),
        "com_teste_cached_query": len(c),
        "com_os_dois_testes": len(set(q) & set(c)),
    }

    # ---------------- Analise confirmatoria (protocolo) ----------------
    df, excl = montar_pares(d, N_CONFIRMATORIO)
    df.to_csv(LIMPOS / f"pares_n{N_CONFIRMATORIO}.csv", index=False)
    excl.to_csv(LIMPOS / f"excluidos_n{N_CONFIRMATORIO}.csv", index=False)
    contagens["excluidos"] = len(excl)
    contagens["pares_validos"] = len(df)

    dv = df["d"].to_numpy()
    sw = stats.shapiro(dv)
    normal = sw.pvalue >= ALPHA
    t = teste_t(dv)
    w = teste_wilcoxon(dv)
    confirmatorio = "t" if normal else "wilcoxon"

    desc = descritiva(df)
    desc.to_csv(RES / "tabela1_descritiva.csv", float_format="%.4f")
    figura(df, RES / "figura1_dispersao")

    # ---------------- Analises exploratorias (fora do protocolo) -------
    explor = {}
    # (a) dependencia entre variantes: uma implementacao por projeto (1a em ordem alfabetica)
    um_por_projeto = df.sort_values("implementacao").groupby("projeto", as_index=False).first()
    d1 = um_por_projeto["d"].to_numpy()
    explor["um_por_projeto"] = {"n": len(d1), "t": teste_t(d1), "wilcoxon": teste_wilcoxon(d1)}
    # (b) razao geometrica por nivel de consultas por requisicao (1, 10, 20)
    explor["por_nivel"] = {}
    for n_c in (1, 10, 20):
        dn, _ = montar_pares(d, n_c)
        tn = teste_t(dn["d"].to_numpy())
        explor["por_nivel"][n_c] = {"n": len(dn), "razao_geometrica": tn["razao_geometrica"],
                                    "ic95_razao": tn["ic95_razao"]}

    resultados = {
        "fonte": {"arquivo": "ph.json", "uuid": d["uuid"], "nome": d["name"],
                  "ambiente": d["environmentDescription"], "commit": d["git"]["commitId"]},
        "contagens": contagens,
        "alpha": ALPHA,
        "shapiro_wilk_d": {"W": float(sw.statistic), "p": float(sw.pvalue),
                           "normalidade_rejeitada": not normal},
        "teste_confirmatorio": confirmatorio,
        "teste_t": t,
        "wilcoxon": w,
        "decisao_H0": "rejeitada" if (t if normal else w)["p"] < ALPHA else "nao rejeitada",
        "exploratorias": explor,
        "n_testes_inferenciais": 1 + 1 + 1 + 2 + 3,  # SW, t, Wilcoxon, 2 por-projeto, 3 por-nivel
    }
    (RES / "resultados.json").write_text(json.dumps(resultados, indent=2, ensure_ascii=False),
                                         encoding="utf-8")

    # ---------------- Resumo no terminal --------------------------------
    print(json.dumps(contagens, indent=2))
    print(f"\nShapiro-Wilk em d: W = {sw.statistic:.4f}, p = {sw.pvalue:.4g} "
          f"-> teste confirmatorio: {confirmatorio}")
    print(f"t({t['gl']}) = {t['t']:.3f}, p = {t['p']:.3g}; razao geometrica = "
          f"{t['razao_geometrica']:.4f} [IC95% {t['ic95_razao'][0]:.4f}; {t['ic95_razao'][1]:.4f}]; "
          f"d_z = {t['d_z']:.3f}")
    print(f"Wilcoxon W = {w['W']:.1f}, p = {w['p']:.3g}; razao HL = {w['razao_hl']:.4f} "
          f"[IC95% {w['ic95_razao_hl'][0]:.4f}; {w['ic95_razao_hl'][1]:.4f}]; "
          f"r_rb = {w['rank_biserial']:.3f}")
    print(f"Decisao sobre H0 (alpha = {ALPHA}): {resultados['decisao_H0']}")
    print("\nTabela 1 (descritiva):\n", desc.round(3).to_string())


if __name__ == "__main__":
    main()
