"""Gera o executável portátil e o instalador do Windows (Inno Setup).

Uso (com o .venv do projeto ativo ou via ``build_instalador.bat``)::

    python tools/build_instalador.py
    python tools/build_instalador.py --apenas-exe
    python tools/build_instalador.py --apenas-instalador

O executável é gerado em ``dist/Corrupoliticos/`` (PyInstaller, onedir,
windowed). O instalador é gravado em ``dist/instalador/`` com o nome
``Corrupoliticos-Setup-<versão>.exe``, junto com ``SHA256SUMS.txt``.

Para compilar o instalador é necessário o Inno Setup 6 (``ISCC.exe`` no PATH,
em ``%LOCALAPPDATA%\\Programs\\Inno\\`` ou em ``Arquivos de Programas``).
O GitHub Actions instala o Inno Setup automaticamente no workflow de release.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
if str(BASE) not in sys.path:
    sys.path.insert(0, str(BASE))

from src.config import APP_NAME, APP_VERSION  # noqa: E402

DIST = BASE / "dist"
PASTA_EXE = DIST / APP_NAME
PASTA_INSTALADOR = DIST / "instalador"
SCRIPT_ISS = BASE / "installer" / "Corrupoliticos.iss"


def _rodar(cmd: list[str]) -> None:
    print("+", " ".join(cmd), flush=True)
    resultado = subprocess.run(cmd, cwd=str(BASE))
    if resultado.returncode != 0:
        raise RuntimeError(
            f"O comando falhou com código {resultado.returncode}: {cmd[0]}"
        )


def _gerar_executavel() -> Path:
    icone = BASE / "assets" / "icon.ico"
    if not icone.exists():
        raise RuntimeError(
            "assets/icon.ico não encontrado. Rode: python tools/make_icon.py"
        )
    print(f"[1/2] Empacotando {APP_NAME} com PyInstaller...", flush=True)
    _rodar(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            "--windowed",
            "--name",
            APP_NAME,
            "--icon",
            str(icone),
            "--add-data",
            f"schema.sql{os.pathsep}.",
            "--add-data",
            f"assets{os.pathsep}assets",
            "--add-data",
            f"web{os.pathsep}web",
            "--collect-submodules",
            "mysql.connector",
            "--collect-all",
            "matplotlib",
            "--hidden-import",
            "matplotlib.backends.backend_qtagg",
            str(BASE / "run.py"),
        ]
    )
    executavel = PASTA_EXE / f"{APP_NAME}.exe"
    if not executavel.exists():
        raise RuntimeError(f"Executável não foi encontrado em {executavel}")
    print(f"      executável pronto: {executavel.relative_to(BASE)}", flush=True)
    return executavel


def _achar_iscc() -> Path:
    candidatos: list[Path] = []
    env = os.environ.get("ISCC")
    if env:
        candidatos.append(Path(env))
    for nome in ("ISCC.exe", "iscc"):
        achado = shutil.which(nome)
        if achado:
            candidatos.append(Path(achado))
    local = os.environ.get("LOCALAPPDATA")
    if local:
        programas = Path(local) / "Programs"
        candidatos.extend(
            [
                programas / "Inno" / "ISCC.exe",
                programas / "Inno Setup 6" / "ISCC.exe",
                programas / "Inno Setup 7" / "ISCC.exe",
            ]
        )
    for chave in ("ProgramFiles(x86)", "ProgramFiles"):
        base = os.environ.get(chave)
        if base:
            candidatos.append(Path(base) / "Inno Setup 6" / "ISCC.exe")
            candidatos.append(Path(base) / "Inno Setup 7" / "ISCC.exe")
    for candidato in candidatos:
        if candidato.is_file():
            return candidato
    raise RuntimeError(
        "Inno Setup 6 (ISCC.exe) não foi encontrado.\n"
        "Instale o Inno Setup 6 (https://jrsoftware.org/isdl.php) ou defina a\n"
        "variável de ambiente ISCC com o caminho completo do ISCC.exe.\n"
        "No GitHub Actions, o workflow de release instala essa ferramenta."
    )


def _sha256(arquivo: Path) -> str:
    digest = hashlib.sha256()
    with arquivo.open("rb") as fluxo:
        for bloco in iter(lambda: fluxo.read(1024 * 1024), b""):
            digest.update(bloco)
    return digest.hexdigest()


def _gerar_instalador() -> Path:
    executavel = PASTA_EXE / f"{APP_NAME}.exe"
    if not executavel.exists():
        raise RuntimeError(
            f"Executável ausente em {executavel}. Rode sem --apenas-instalador."
        )
    if not SCRIPT_ISS.exists():
        raise RuntimeError(f"Script do Inno Setup não encontrado: {SCRIPT_ISS}")
    iscc = _achar_iscc()
    print(f"[2/2] Compilando o instalador com {iscc}...", flush=True)
    PASTA_INSTALADOR.mkdir(parents=True, exist_ok=True)
    _rodar([str(iscc), f"/DAppVersion={APP_VERSION}", str(SCRIPT_ISS)])

    instalador = PASTA_INSTALADOR / f"{APP_NAME}-Setup-{APP_VERSION}.exe"
    if not instalador.exists():
        raise RuntimeError(f"Instalador não foi gerado em {instalador}")

    soma = PASTA_INSTALADOR / "SHA256SUMS.txt"
    soma.write_text(
        f"{_sha256(instalador)}  {instalador.name}\n",
        encoding="ascii",
    )
    tamanho = instalador.stat().st_size / (1024 * 1024)
    print()
    print(f"Instalador pronto: {instalador.relative_to(BASE)} ({tamanho:.1f} MB)")
    print(f"SHA-256: {_sha256(instalador)}")
    print(f"Lista de hashes: {soma.relative_to(BASE)}")
    return instalador


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Gera o executável portátil e o instalador do Corrupoliticos."
    )
    parser.add_argument(
        "--apenas-exe",
        action="store_true",
        help="gera somente o pacote do PyInstaller (dist/Corrupoliticos)",
    )
    parser.add_argument(
        "--apenas-instalador",
        action="store_true",
        help="reaproveita o executável existente e gera só o instalador",
    )
    args = parser.parse_args(argv)
    if args.apenas_exe and args.apenas_instalador:
        parser.error("escolha apenas uma opção: --apenas-exe ou --apenas-instalador")
    try:
        if not args.apenas_instalador:
            _gerar_executavel()
        if not args.apenas_exe:
            _gerar_instalador()
    except RuntimeError as exc:
        print(f"\nERRO: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
