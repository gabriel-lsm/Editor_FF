"""Pastas internas do aplicativo e utilidades para nomes e caminhos do Windows."""
import os
import re
import sys
import unicodedata
from pathlib import Path


def pasta_dados() -> Path:
    """Banco, miniaturas e logs. Fica fora do OneDrive de propósito: sincronizar um
    SQLite aberto pode corrompê-lo. LARIGAB_DADOS troca o local (usado nos testes)."""
    p = Path(os.environ.get("LARIGAB_DADOS") or Path.home() / ".lari-gab-editor")
    p.mkdir(parents=True, exist_ok=True)
    return p


def subpasta(nome: str) -> Path:
    p = pasta_dados() / nome
    p.mkdir(parents=True, exist_ok=True)
    return p


def recursos() -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / "larigab" / "recursos"


RESERVADOS = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def nome_seguro(texto: str, padrao: str = "sem-nome") -> str:
    """Nome válido no Windows, preservando acentos e espaços."""
    t = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", texto or "").strip(" .")
    t = re.sub(r"\s+", " ", t)[:100].strip(" .")
    if not t:
        return padrao
    if t.split(".")[0].upper() in RESERVADOS:
        t = "_" + t
    return t


def slug(texto: str) -> str:
    """Mesma regra do script original: sem acento, maiúsculas e hífens."""
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Za-z0-9]+", "-", t).strip("-").upper()


def chave(caminho) -> str:
    """Forma única de um caminho, para comparar sem ligar para maiúsculas."""
    return os.path.normcase(os.path.abspath(str(caminho)))


def livre(caminho: Path, ocupados=()) -> Path:
    """Devolve o próprio caminho ou 'nome (2).ext' se já existir. Nunca sobrescreve."""
    caminho = Path(caminho)
    n, atual = 2, caminho
    while atual.exists() or chave(atual) in ocupados:
        atual = caminho.with_name(f"{caminho.stem} ({n}){caminho.suffix}")
        n += 1
    return atual


def dentro(caminho, pasta) -> bool:
    try:
        return os.path.commonpath([chave(caminho), chave(pasta)]) == chave(pasta)
    except ValueError:
        return False
