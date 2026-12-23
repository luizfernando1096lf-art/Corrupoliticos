"""Inicialização assistida do Corrupoliticos (usada por INICIAR.bat).

Na primeira execução o script:

1. confere a versão do Python;
2. cria o ambiente virtual ``.venv`` do projeto;
3. instala as dependências de ``requirements.txt``;
4. cria o ``.env`` a partir do modelo, se ainda não existir;
5. prepara o MariaDB portátil (baixa na primeira vez);
6. abre o aplicativo.

Nas execuções seguintes tudo isso é apenas verificado, então a abertura é
rápida. Também é possível executar diretamente::

    python tools/bootstrap.py            # aplicativo + MySQL local
    python tools/bootstrap.py demo       # interface com dados fictícios
    python tools/bootstrap.py --preparar # só instala/prepara, sem abrir a janela
    python tools/bootstrap.py --reinstalar
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
VENV = BASE / ".venv"
VENV_PY = VENV / "Scripts" / "python.exe"
REQUISITOS = BASE / "requirements.txt"
CARIMBO = VENV / ".corrupoliticos-deps"
_base_dados = os.environ.get("LOCALAPPDATA") or os.environ.get("APPDATA")
LOG_DIR = (
    Path(_base_dados) / "Corrupoliticos" / "logs"
    if _base_dados
    else Path.home() / ".local" / "share" / "Corrupoliticos" / "logs"
)
RETOMADA = "CORRUPOLITICOS_BOOTSTRAP_RETOMADA"
LOTE = "CORRUPOLITICOS_LAUNCHER"
DETACHED_PROCESS = 0x00000008

VERSAO_MINIMA = (3, 11)
MODOS_DEMO = {"demo", "teste", "test", "--demo", "-d"}


# --------------------------------------------------------------- utilidades
def _ajustar_saida() -> None:
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            pass


def _titulo() -> None:
    print()
    print("=" * 62)
    print("  Corrupoliticos - Transparencia Parlamentar")
    print("=" * 62)
    print(flush=True)


def _passo(numero: int, total: int, texto: str) -> None:
    print(f"[{numero}/{total}] {texto}", flush=True)


def _hash_requisitos() -> str:
    try:
        return hashlib.sha256(REQUISITOS.read_bytes()).hexdigest()[:16]
    except OSError:
        return ""


def _mesmo_python(caminho: Path) -> bool:
    try:
        return Path(sys.executable).resolve() == caminho.resolve()
    except OSError:
        return False


# ------------------------------------------------------------ ambiente venv
def _garantir_venv() -> Path:
    """Cria/reutiliza o .venv do projeto e devolve o python dele."""
    if sys.version_info < VERSAO_MINIMA:
        raise RuntimeError(
            "Python 3.11 ou superior é necessário.\n"
            f"Versão encontrada: {sys.version.split()[0]}.\n"
            "Baixe em https://www.python.org/downloads/ e marque a opção\n"
            '"Add python.exe to PATH" durante a instalação.'
        )

    if VENV_PY.exists():
        return VENV_PY

    print("      criando o ambiente virtual .venv (só na primeira vez)...")
    resultado = subprocess.run(
        [sys.executable, "-m", "venv", str(VENV)],
        cwd=str(BASE),
    )
    if resultado.returncode != 0 or not VENV_PY.exists():
        raise RuntimeError(
            "Não foi possível criar o ambiente virtual em .venv.\n"
            "Verifique o espaço em disco e as permissões da pasta do projeto."
        )
    print("      ambiente virtual criado.")
    return VENV_PY


def _dependencias_ok() -> bool:
    codigo = (
        "import PySide6, mysql.connector, matplotlib, openpyxl, requests, dotenv"
    )
    resultado = subprocess.run(
        [str(VENV_PY), "-c", codigo],
        cwd=str(BASE),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return resultado.returncode == 0


def _garantir_dependencias(*, forcado: bool = False) -> None:
    atual = _hash_requisitos()
    carimbo = ""
    try:
        carimbo = CARIMBO.read_text(encoding="ascii").strip()
    except OSError:
        pass

    if not forcado and carimbo == atual and _dependencias_ok():
        print("      dependências ok.")
        return

    print("      instalando dependências (pode levar alguns minutos)...")
    resultado = subprocess.run(
        [
            str(VENV_PY),
            "-m",
            "pip",
            "install",
            "--disable-pip-version-check",
            "-r",
            str(REQUISITOS),
        ],
        cwd=str(BASE),
    )
    if resultado.returncode != 0:
        raise RuntimeError(
            "A instalação das dependências falhou.\n"
            "Verifique a conexão com a internet e tente novamente.\n"
            "Se o problema persistir, apague a pasta .venv e execute de novo."
        )
    CARIMBO.write_text(atual, encoding="ascii")
    print("      dependências instaladas.")


# ------------------------------------------------------------- configuração
def _garantir_env() -> None:
    if (BASE / ".env").exists():
        return
    print("      criando .env com a configuração padrão...")
    sys.path.insert(0, str(BASE))
    from src.localdb import escrever_env

    escrever_env()


# ------------------------------------------------------------------ banco
def _preparar_banco() -> None:
    sys.path.insert(0, str(BASE))
    from src.localdb import ensure_running

    print("      verificando o MariaDB portátil...")
    try:
        cfg = ensure_running()
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(
            "Não foi possível preparar o banco de dados local.\n\n"
            f"{exc}\n\n"
            "Na primeira vez é necessário internet para baixar o MariaDB (~95 MB).\n"
            "Se a porta 3307 estiver ocupada, feche o outro programa ou defina\n"
            "LOCALDB_PORT antes de iniciar."
        ) from exc
    print(f"      banco pronto em {cfg['host']}:{cfg['port']}/{cfg['database']}")


# ------------------------------------------------------------- aplicativo
def _python_sem_console() -> Path:
    if os.name == "nt":
        caminho = Path(sys.executable).with_name("pythonw.exe")
        if caminho.exists():
            return caminho
    return Path(sys.executable)


def _abrir_aplicativo(demo: bool) -> int | None:
    """Abre o aplicativo.

    Devolve o código de saída quando o processo fica ligado a este console
    (execução manual) ou ``None`` quando ele é aberto em uma janela separada
    (duplo clique no INICIAR.bat).
    """
    comando = [str(BASE / "run.py"), "--demo" if demo else "--local"]
    print()
    print("-" * 62)
    print("  Abrindo o aplicativo...")
    if demo:
        print("  Modo demonstração: dados fictícios, sem banco e sem internet.")
    print("-" * 62)
    print(flush=True)

    if os.environ.get(LOTE) != "1" or os.name != "nt":
        try:
            return subprocess.call([sys.executable, *comando], cwd=str(BASE))
        except KeyboardInterrupt:
            return 130

    # Lançado pelo INICIAR.bat: abre sem console e libera esta janela.
    processo = subprocess.Popen(
        [str(_python_sem_console()), *comando],
        cwd=str(BASE),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=DETACHED_PROCESS,
    )
    time.sleep(3)
    codigo = processo.poll()
    if codigo is not None:
        print("      o aplicativo encerrou logo após abrir.", flush=True)
        return codigo or 1
    print("      aplicativo aberto em uma janela separada.", flush=True)
    print("      esta janela fecha em alguns segundos.", flush=True)
    return None


def _rodape(codigo: int, demo: bool) -> None:
    print()
    if codigo == 0:
        print("=" * 62)
        if demo:
            print("  Demonstração encerrada.")
        else:
            print("  Aplicativo encerrado.")
            print("  O banco local continua ligado para abrir mais rápido.")
            print("  Para desligá-lo, execute ENCERRAR.bat.")
        print("=" * 62)
        return

    print("=" * 62)
    print(f"  O aplicativo terminou com código {codigo}.")
    print("  Detalhes técnicos: " + str(LOG_DIR))
    print("  Se o problema continuar, execute INICIAR.bat novamente.")
    print("=" * 62)


# ------------------------------------------------------------------- main
def main(argv: list[str] | None = None) -> int:
    _ajustar_saida()
    args = list(sys.argv[1:] if argv is None else argv)
    demo = any(a.lower() in MODOS_DEMO for a in args)
    reinstalar = "--reinstalar" in args
    preparar = "--preparar" in args
    retomada = os.environ.get(RETOMADA) == "1"

    if not retomada:
        _titulo()

    total = 4
    try:
        if not retomada:
            _passo(1, total, "Verificando o Python...")
        venv_py = _garantir_venv()

        if not _mesmo_python(venv_py):
            # Reexecuta este mesmo script dentro do .venv do projeto.
            if retomada:
                raise RuntimeError(
                    "O ambiente virtual não pôde ser ativado.\n"
                    "Apague a pasta .venv e execute INICIAR.bat novamente."
                )
            print(f"      Python {sys.version.split()[0]} detectado.")
            print("      usando o ambiente virtual .venv do projeto...", flush=True)
            return subprocess.call(
                [str(venv_py), str(Path(__file__).resolve()), *args],
                env={**os.environ, RETOMADA: "1"},
            )

        if not retomada:
            print(f"      Python {sys.version.split()[0]} pronto.")
        _passo(2, total, "Conferindo as dependências...")
        _garantir_dependencias(forcado=reinstalar)

        _passo(3, total, "Preparando a configuração...")
        _garantir_env()
        if not demo:
            _preparar_banco()
        else:
            print("      modo demonstração: banco não é necessário.")

        if preparar:
            print()
            print("Ambiente pronto. O aplicativo não foi aberto (--preparar).")
            return 0

        _passo(4, total, "Abrindo o Corrupoliticos...")
        resultado = _abrir_aplicativo(demo)
        if resultado is None:
            # Janela separada: o INICIAR.bat fecha este console sozinho.
            return 0
        _rodape(resultado, demo)
        return resultado
    except KeyboardInterrupt:
        print("\nOperação cancelada pelo usuário.")
        return 130
    except Exception as exc:  # noqa: BLE001
        print()
        print("=" * 62)
        print("  NÃO FOI POSSÍVEL INICIAR")
        print("=" * 62)
        print()
        for linha in str(exc).splitlines():
            print("  " + linha)
        print()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
