"""MariaDB portátil dentro do projeto — sem instalar nada no Windows.

O servidor oficial (ZIP) é baixado para ``.localdb/``, inicializado e executado
em ``127.0.0.1:3307``. Nenhum serviço do Windows é criado e nenhum arquivo é
gravado fora da pasta do projeto.

Uso:
    python -m src.localdb setup       # baixa e inicializa o servidor
    python -m src.localdb start       # sobe o servidor (inicializa se preciso)
    python -m src.localdb stop        # desliga
    python -m src.localdb status      # mostra o estado
    python -m src.localdb reset       # apaga os dados e reinicializa
    python -m src.localdb shell       # abre o cliente SQL
    python -m src.localdb env         # imprime as variáveis DB_*
    python -m src.localdb write-env   # grava/atualiza o .env do projeto

Ou use ``python run.py --local`` para subir o banco e abrir o aplicativo.
"""
from __future__ import annotations

import os
import re
import shutil
import socket
import subprocess
import sys
import time
import urllib.request
import zipfile
from pathlib import Path

VERSAO = "11.4.13"
URL = (
    f"https://archive.mariadb.org/mariadb-{VERSAO}/winx64-packages/"
    f"mariadb-{VERSAO}-winx64.zip"
)
HOST = "127.0.0.1"
PORTA_PADRAO = 3307
DB_PADRAO = "corrupoliticos"
TAMANHO_MINIMO_ZIP = 50 * 1024 * 1024
CREATE_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
# O servidor precisa sobreviver ao processo que o iniciou (terminal, atalho ou
# job object do sistema). DETACHED_PROCESS + BREAKAWAY evita que o Windows
# encerre o MariaDB junto com o console que rodou ``localdb start``.
DETACHED_PROCESS = 0x00000008 if os.name == "nt" else 0
CREATE_NEW_PROCESS_GROUP = 0x00000200 if os.name == "nt" else 0
CREATE_BREAKAWAY_FROM_JOB = 0x01000000 if os.name == "nt" else 0
_DB_RE = re.compile(r"^[A-Za-z0-9_]{1,64}$")


def _base() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


BASE = _base()
LOCALDB = BASE / ".localdb"
SERVIDOR = LOCALDB / "server"
DADOS = LOCALDB / "data"
DOWNLOAD = LOCALDB / "download"
LOG = LOCALDB / "mysqld.log"
PID = LOCALDB / "mysqld.pid"
INI = LOCALDB / "my.ini"
PORTA = int(os.environ.get("LOCALDB_PORT", str(PORTA_PADRAO)))
DB_NOME = os.environ.get("LOCALDB_DB", DB_PADRAO)


# --------------------------------------------------------------- utilidades
def _exe(*nomes: str) -> Path:
    for nome in nomes:
        caminho = SERVIDOR / "bin" / nome
        if caminho.exists():
            return caminho
    raise FileNotFoundError(
        f"Executável não encontrado em {SERVIDOR / 'bin'} ({', '.join(nomes)}). "
        "Execute: python -m src.localdb setup"
    )


def servidor_exe() -> Path:
    return _exe("mariadbd.exe", "mysqld.exe")


def cliente_exe() -> Path:
    return _exe("mariadb.exe", "mysql.exe")


def admin_exe() -> Path:
    return _exe("mariadb-admin.exe", "mysqladmin.exe")


def instalador_exe() -> Path:
    return _exe("mariadb-install-db.exe", "mysql_install_db.exe")


def _executar(cmd: list[str], **kwargs) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        cwd=str(SERVIDOR),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=CREATE_NO_WINDOW,
        **kwargs,
    )


def porta_aberta(host: str = HOST, porta: int = PORTA, timeout: float = 0.6) -> bool:
    try:
        with socket.create_connection((host, porta), timeout=timeout):
            return True
    except OSError:
        return False


def inicializado() -> bool:
    return (DADOS / "mysql").is_dir()


def _validar_nome_banco() -> None:
    if not _DB_RE.match(DB_NOME):
        raise ValueError(
            f"Nome de banco inválido: {DB_NOME!r}. Use letras, números e sublinhado."
        )


def _conexao():
    import mysql.connector

    return mysql.connector.connect(
        host=HOST,
        port=PORTA,
        user="root",
        password="",
        connection_timeout=5,
        use_pure=True,
        charset="utf8mb4",
    )


def versao_servidor() -> str:
    conn = _conexao()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT VERSION()")
            return str(cur.fetchone()[0])
    finally:
        conn.close()


def _nosso_servidor() -> bool:
    if not porta_aberta():
        return False
    try:
        versao_servidor()
        return True
    except Exception:
        return False


def _criar_banco() -> None:
    _validar_nome_banco()
    conn = _conexao()
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"CREATE DATABASE IF NOT EXISTS `{DB_NOME}` "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
        conn.commit()
    finally:
        conn.close()


def _cauda_log(linhas: int = 25) -> str:
    if not LOG.exists():
        return "(log indisponível)"
    try:
        conteudo = LOG.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(conteudo[-linhas:])
    except OSError:
        return "(não foi possível ler o log)"


# ----------------------------------------------------------------- download
def _baixar(forcado: bool = False) -> Path:
    arquivo = DOWNLOAD / f"mariadb-{VERSAO}-winx64.zip"
    if (
        not forcado
        and arquivo.exists()
        and arquivo.stat().st_size >= TAMANHO_MINIMO_ZIP
    ):
        print(f"Pacote já presente: {arquivo}")
        return arquivo

    DOWNLOAD.mkdir(parents=True, exist_ok=True)
    parcial = arquivo.with_suffix(".part")
    print(f"Baixando MariaDB {VERSAO} (pacote portátil, ~95 MB)…")
    print(f"  {URL}")
    requisicao = urllib.request.Request(
        URL, headers={"User-Agent": f"Corrupoliticos/{VERSAO} localdb"}
    )
    baixado = 0
    proximo_aviso = 0
    try:
        with urllib.request.urlopen(requisicao, timeout=120) as resposta:
            total = int(resposta.headers.get("Content-Length") or 0)
            with parcial.open("wb") as saida:
                while True:
                    bloco = resposta.read(256 * 1024)
                    if not bloco:
                        break
                    saida.write(bloco)
                    baixado += len(bloco)
                    if total:
                        pct = int(baixado * 100 / total)
                        if pct >= proximo_aviso:
                            print(
                                f"  {pct:3d}% "
                                f"({baixado / 1_048_576:.0f}/{total / 1_048_576:.0f} MB)"
                            )
                            proximo_aviso += 10
        if baixado < TAMANHO_MINIMO_ZIP:
            raise RuntimeError(
                f"Download incompleto ({baixado} bytes). Verifique a conexão e tente novamente."
            )
        parcial.replace(arquivo)
    finally:
        if parcial.exists():
            parcial.unlink(missing_ok=True)
    print("Download concluído.")
    return arquivo


def _extrair(arquivo: Path) -> None:
    if SERVIDOR.exists():
        shutil.rmtree(SERVIDOR)
    SERVIDOR.mkdir(parents=True, exist_ok=True)
    print("Extraindo o servidor…")
    with zipfile.ZipFile(arquivo) as z:
        z.extractall(SERVIDOR)

    # O ZIP oficial costuma ter uma pasta raiz (mariadb-...-winx64).
    if not (SERVIDOR / "bin").is_dir():
        for pasta in list(SERVIDOR.iterdir()):
            if pasta.is_dir() and (pasta / "bin").is_dir():
                for filho in list(pasta.iterdir()):
                    shutil.move(str(filho), str(SERVIDOR / filho.name))
                pasta.rmdir()
                break

    if not (SERVIDOR / "bin").is_dir():
        raise RuntimeError("Estrutura inesperada do ZIP: pasta bin/ não encontrada.")


# -------------------------------------------------------------- inicialização
def _escrever_ini() -> None:
    LOCALDB.mkdir(parents=True, exist_ok=True)
    INI.write_text(
        f"""[mysqld]
basedir={SERVIDOR.as_posix()}
datadir={DADOS.as_posix()}
port={PORTA}
bind-address={HOST}
character-set-server=utf8mb4
collation-server=utf8mb4_unicode_ci
max_connections=100
skip-log-bin
log-error={LOG.as_posix()}
pid-file={PID.as_posix()}

[client]
host={HOST}
port={PORTA}
user=root
default-character-set=utf8mb4
""",
        encoding="utf-8",
    )


def _inicializar_dados() -> None:
    if inicializado():
        return
    DADOS.mkdir(parents=True, exist_ok=True)
    _escrever_ini()
    print("Inicializando o diretório de dados (primeira vez)…")
    # O utilitário do ZIP do Windows aceita apenas um subconjunto de opções.
    cmd = [
        str(instalador_exe()),
        f"--datadir={DADOS.as_posix()}",
        f"--port={PORTA}",
        "--password=",
    ]
    resultado = _executar(cmd)
    if resultado.returncode != 0:
        resultado = _executar(
            [
                str(instalador_exe()),
                f"--datadir={DADOS.as_posix()}",
                f"--port={PORTA}",
            ]
        )
    if resultado.returncode != 0 or not inicializado():
        detalhe = (resultado.stdout or "") + (resultado.stderr or "")
        raise RuntimeError(
            "Falha ao inicializar o MariaDB.\n"
            f"Saída do instalador:\n{detalhe.strip()[:4000]}\n\nLog:\n{_cauda_log()}"
        )
    print("Diretório de dados criado.")


def setup(forcado: bool = False) -> None:
    """Baixa, extrai e inicializa o servidor portátil (sem iniciá-lo)."""
    LOCALDB.mkdir(parents=True, exist_ok=True)
    if forcado and LOCALDB.exists():
        if _nosso_servidor():
            raise RuntimeError("Pare o servidor antes de reinstalar: python -m src.localdb stop")
        shutil.rmtree(LOCALDB, ignore_errors=True)
        LOCALDB.mkdir(parents=True, exist_ok=True)

    if servidor_exe_ok() and inicializado():
        print(f"MariaDB local já configurado em {LOCALDB}")
        return

    if not servidor_exe_ok():
        arquivo = _baixar(forcado=forcado)
        _extrair(arquivo)
    _inicializar_dados()
    print(f"MariaDB portátil pronto em {LOCALDB}")


def servidor_exe_ok() -> bool:
    try:
        servidor_exe()
        return True
    except FileNotFoundError:
        return False


# ---------------------------------------------------------------- ciclo de vida
def _iniciar_processo() -> subprocess.Popen:
    _escrever_ini()
    LOG.parent.mkdir(parents=True, exist_ok=True)
    log = LOG.open("ab")
    comando = [
        str(servidor_exe()),
        f"--defaults-file={INI}",
        "--console",
    ]
    try:
        try:
            processo = subprocess.Popen(
                comando,
                cwd=str(SERVIDOR),
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=(
                    DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_BREAKAWAY_FROM_JOB
                ),
            )
        except OSError:
            # Alguns job objects não permitem breakaway. Nesse caso o servidor
            # ainda sobe; só não sobrevive ao encerramento do processo pai.
            processo = subprocess.Popen(
                comando,
                cwd=str(SERVIDOR),
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=CREATE_NO_WINDOW,
            )
    finally:
        log.close()
    return processo


def start(espera: int = 60) -> None:
    """Sobe o servidor local e garante o banco da aplicação."""
    if _nosso_servidor():
        print(f"MySQL local já está em execução em {HOST}:{PORTA}")
        _criar_banco()
        return
    if porta_aberta():
        raise RuntimeError(
            f"A porta {PORTA} já está em uso por outro processo. "
            "Feche-o ou defina LOCALDB_PORT com outra porta."
        )
    if not inicializado() or not servidor_exe_ok():
        setup()
    _validar_nome_banco()
    print(f"Iniciando MariaDB em {HOST}:{PORTA}…")
    processo = _iniciar_processo()

    limite = time.monotonic() + espera
    while time.monotonic() < limite:
        if processo.poll() is not None:
            raise RuntimeError(
                "O MariaDB encerrou durante a inicialização.\n"
                f"Log:\n{_cauda_log()}"
            )
        if porta_aberta():
            break
        time.sleep(0.35)
    else:
        processo.terminate()
        raise RuntimeError(
            f"Tempo esgotado esperando o MariaDB na porta {PORTA}.\n"
            f"Log:\n{_cauda_log()}"
        )

    # Aguarda o handshake/auth ficar disponível.
    ultimo_erro: Exception | None = None
    for _ in range(30):
        try:
            versao = versao_servidor()
            _criar_banco()
            print(f"MariaDB {versao} pronto em {HOST}:{PORTA} (banco '{DB_NOME}').")
            return
        except Exception as exc:  # noqa: BLE001
            ultimo_erro = exc
            time.sleep(0.4)
    raise RuntimeError(
        f"O servidor abriu a porta, mas a conexão falhou: {ultimo_erro}\n"
        f"Log:\n{_cauda_log()}"
    )


def stop() -> None:
    """Desliga o servidor local."""
    if not porta_aberta():
        PID.unlink(missing_ok=True)
        print("O MySQL local não está em execução.")
        return

    print("Desligando o MySQL local…")
    comando = [
        str(admin_exe()),
        f"--host={HOST}",
        f"--port={PORTA}",
        "--user=root",
        "--password=",
        "--protocol=tcp",
        "--connect-timeout=5",
        "shutdown",
    ]
    resultado = _executar(comando)
    if resultado.returncode != 0:
        pid = _ler_pid()
        if pid:
            subprocess.run(
                ["taskkill", "/PID", str(pid), "/F"],
                capture_output=True,
                creationflags=CREATE_NO_WINDOW,
            )

    for _ in range(30):
        if not porta_aberta():
            PID.unlink(missing_ok=True)
            print("MySQL local desligado.")
            return
        time.sleep(0.3)
    raise RuntimeError(f"Não foi possível desligar o servidor na porta {PORTA}.")


def _ler_pid() -> int | None:
    try:
        return int(PID.read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        return None


def reset() -> None:
    """Apaga os dados locais e inicializa novamente."""
    stop()
    if DADOS.exists():
        print("Removendo diretório de dados…")
        shutil.rmtree(DADOS, ignore_errors=True)
    setup()
    print("Dados locais zerados.")


def status() -> int:
    print(f"Pasta local : {LOCALDB}")
    print(f"Servidor    : {SERVIDOR}")
    print(f"Dados       : {DADOS}")
    print(f"Instalado   : {'sim' if servidor_exe_ok() else 'não'}")
    print(f"Inicializado: {'sim' if inicializado() else 'não'}")

    em_execucao = _nosso_servidor()
    print(f"Em execução : {'sim' if em_execucao else 'não'} ({HOST}:{PORTA})")
    if em_execucao:
        try:
            print(f"Versão      : {versao_servidor()}")
            conn = _conexao()
            try:
                with conn.cursor() as cur:
                    cur.execute("SHOW DATABASES")
                    bancos = [linha[0] for linha in cur.fetchall()]
                print(f"Bancos      : {', '.join(bancos)}")
            finally:
                conn.close()
        except Exception as exc:  # noqa: BLE001
            print(f"Aviso       : não foi possível consultar o servidor: {exc}")
    return 0 if em_execucao else 1


def ensure_running() -> dict[str, object]:
    """Garante o servidor no ar e devolve a configuração de conexão."""
    if _nosso_servidor():
        print(f"Usando MySQL local em {HOST}:{PORTA} (banco '{DB_NOME}')")
    else:
        if porta_aberta():
            raise RuntimeError(
                f"A porta {PORTA} está ocupada por outro processo que não aceita "
                "a conexão do projeto. Feche-o ou defina LOCALDB_PORT."
            )
        start()

    return {
        "host": HOST,
        "port": PORTA,
        "user": "root",
        "password": "",
        "database": DB_NOME,
    }


# ------------------------------------------------------------------.env
def _env_linhas() -> dict[str, str]:
    return {
        "DB_HOST": HOST,
        "DB_PORT": str(PORTA),
        "DB_USER": "root",
        "DB_PASSWORD": "",
        "DB_NAME": DB_NOME,
    }


def imprimir_env() -> None:
    for chave, valor in _env_linhas().items():
        print(f"{chave}={valor}")


def escrever_env() -> Path:
    """Grava/atualiza as chaves DB_* no .env do projeto, preservando o resto."""
    destino = BASE / ".env"
    linhas = (
        destino.read_text(encoding="utf-8").splitlines() if destino.exists() else []
    )
    chaves = _env_linhas()
    vistos: set[str] = set()
    saida: list[str] = []
    for linha in linhas:
        nome = linha.split("=", 1)[0].strip()
        if nome in chaves:
            saida.append(f"{nome}={chaves[nome]}")
            vistos.add(nome)
        else:
            saida.append(linha)
    if saida and saida[-1].strip():
        saida.append("")
    for nome, valor in chaves.items():
        if nome not in vistos:
            saida.append(f"{nome}={valor}")
    destino.write_text("\n".join(saida) + "\n", encoding="utf-8")
    print(f"Configuração local gravada em {destino}")
    return destino


# ------------------------------------------------------------------- CLI
def _ajuda() -> None:
    print(
        "Uso: python -m src.localdb <comando>\n\n"
        "  setup      baixa e inicializa o MariaDB portátil\n"
        "  start      sobe o servidor (inicializa se necessário)\n"
        "  stop       desliga o servidor\n"
        "  status     mostra o estado atual\n"
        "  reset      apaga os dados locais e reinicializa\n"
        "  shell      abre o cliente SQL no banco do projeto\n"
        "  env        imprime DB_HOST/DB_PORT/...\n"
        "  write-env  grava essas variáveis no .env do projeto\n"
        "\n"
        "Atalho do aplicativo: python run.py --local"
    )


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    comando = (args[0] if args else "status").lower()
    try:
        if comando in {"setup", "install"}:
            setup(forcado="--force" in args)
        elif comando == "start":
            start()
        elif comando == "stop":
            stop()
        elif comando == "status":
            return status()
        elif comando == "reset":
            reset()
        elif comando == "shell":
            ensure_running()
            return subprocess.call(
                [
                    str(cliente_exe()),
                    f"--host={HOST}",
                    f"--port={PORTA}",
                    "--user=root",
                    DB_NOME,
                ],
                cwd=str(SERVIDOR),
            )
        elif comando == "env":
            imprimir_env()
        elif comando == "write-env":
            escrever_env()
        elif comando in {"-h", "--help", "help"}:
            _ajuda()
        else:
            _ajuda()
            return 2
    except KeyboardInterrupt:
        print("\nCancelado.")
        return 130
    except Exception as exc:  # noqa: BLE001
        print(f"ERRO: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
