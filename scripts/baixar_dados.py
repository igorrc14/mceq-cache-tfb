"""Baixa o arquivo de resultados do TechEmpower Framework Benchmarks (Round 23)
e confere a integridade pelo SHA-256 registrado no protocolo.

Uso:
    python scripts/baixar_dados.py

O arquivo bruto nao e versionado no repositorio (sem licenca propria declarada);
este script o recupera da fonte original.
"""
import hashlib
import sys
import urllib.request
from pathlib import Path

URL = "https://www.techempower.com/benchmarks/results/round23/ph.json"
SHA256_ESPERADO = "9300a12950f64852af228556e342896e971122cf821433382d7f8b6d432c1023"
DESTINO = Path(__file__).resolve().parents[1] / "dados" / "brutos" / "ph.json"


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
        urllib.request.urlretrieve(URL, DESTINO)
    obtido = sha256(DESTINO)
    if obtido != SHA256_ESPERADO:
        sys.exit(
            f"ERRO: SHA-256 diferente do registrado.\n  esperado {SHA256_ESPERADO}\n  obtido   {obtido}\n"
            "O arquivo na fonte pode ter mudado; os numeros do artigo podem nao ser reproduzidos."
        )
    print(f"OK: {DESTINO} (SHA-256 confere)")


if __name__ == "__main__":
    main()
