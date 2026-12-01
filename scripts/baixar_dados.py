"""Baixa o arquivo cache-experiments.csv do pacote de replicacao de
Zheng, Adams e Hassan (2024) no commit fixado no protocolo e confere o SHA-256.

Uso:
    python scripts/baixar_dados.py

O arquivo bruto nao e versionado no repositorio da equipe (o repositorio original
nao declara arquivo LICENSE); este script o obtem diretamente da fonte.
"""
import hashlib
import sys
import urllib.request
from pathlib import Path

COMMIT = "f73c9ad12447f69633a235bab9105c2e9a2dcf19"
URL = (
    f"https://raw.githubusercontent.com/SAILResearch/replication-23-shenyu-bazel_usage/"
    f"{COMMIT}/data/processed/cache-experiments.csv"
)
SHA256_ESPERADO = "b9fc672968bff827a8c9ee9d6e941b8a59dc7fe1bd5031ccd9b54ead04700705"
DESTINO = Path(__file__).resolve().parents[1] / "dados" / "brutos" / "cache-experiments.csv"


def sha256(caminho: Path) -> str:
    h = hashlib.sha256()
    with caminho.open("rb") as f:
        for bloco in iter(lambda: f.read(1 << 20), b""):
            h.update(bloco)
    return h.hexdigest()


def main() -> None:
    DESTINO.parent.mkdir(parents=True, exist_ok=True)
    if not DESTINO.exists():
        print(f"Baixando {URL} ...")
        req = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=60) as resp, DESTINO.open("wb") as out:
            while chunk := resp.read(1 << 20):
                out.write(chunk)
    obtido = sha256(DESTINO)
    if obtido != SHA256_ESPERADO:
        sys.exit(
            f"ERRO: SHA-256 diferente do registrado.\n"
            f"  esperado {SHA256_ESPERADO}\n"
            f"  obtido   {obtido}\n"
            "O arquivo na fonte pode ter mudado; os numeros do artigo podem nao ser reproduzidos."
        )
    print(f"OK: {DESTINO} (SHA-256 confere: {obtido})")


if __name__ == "__main__":
    main()
