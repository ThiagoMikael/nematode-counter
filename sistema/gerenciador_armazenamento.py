"""Regras de retenção para as mídias do cliente e do servidor."""

from datetime import datetime, timedelta
import json
import logging
import os
from pathlib import Path
import shutil
import stat
import sys
import threading
import uuid
from typing import Callable

log = logging.getLogger("feksa.armazenamento")

# Uma trava para o registro de retenção: a janela (limpeza/espaço) e o envio em segundo plano
# gravam no mesmo arquivo. Sem ela, um podia sobrescrever o que o outro acabou de registrar.
_TRAVA_REGISTRO = threading.RLock()


def apagar_arquivo(caminho: Path):
    """Apaga mesmo se o arquivo for somente-leitura (no Windows, unlink falha nesses arquivos)."""
    try:
        caminho.unlink()
    except PermissionError:
        os.chmod(caminho, stat.S_IWRITE | stat.S_IREAD)
        caminho.unlink()


def solicitar_confirmacao_interativa(
    mensagem: str,
    timeout_seg: float = 30.0,
) -> str:
    """
    Lê a confirmação do terminal sem bloquear indefinidamente no Windows.
    Se FEKSA_AUTO_LIMPAR_ESPACO=1 estiver definida, autoriza automaticamente.
    Se o tempo esgotar ou não houver terminal interativo, recusa com segurança ('n').
    """
    auto_limpar = os.getenv("FEKSA_AUTO_LIMPAR_ESPACO", "").strip().lower()
    if auto_limpar in {"1", "true", "s", "sim"}:
        print(f"{mensagem}s (automático via FEKSA_AUTO_LIMPAR_ESPACO)")
        return "s"

    if not sys.stdin or not sys.stdin.isatty():
        print("[AVISO] Terminal não interativo; mantendo arquivos locais com segurança.")
        return "n"

    try:
        import msvcrt
        import time
    except ImportError:
        print("[AVISO] Leitura com timeout indisponível neste sistema; mantendo arquivos locais.")
        return "n"

    sys.stdout.write(mensagem)
    sys.stdout.flush()
    caracteres: list[str] = []
    inicio = time.monotonic()

    while (time.monotonic() - inicio) < timeout_seg:
        if msvcrt.kbhit():
            ch = msvcrt.getwch()
            if ch in {"\r", "\n"}:
                sys.stdout.write("\n")
                sys.stdout.flush()
                return "".join(caracteres)
            if ch == "\x03":  # Ctrl+C
                raise KeyboardInterrupt
            if ch == "\b":
                if caracteres:
                    caracteres.pop()
                    sys.stdout.write("\b \b")
                    sys.stdout.flush()
            else:
                caracteres.append(ch)
                sys.stdout.write(ch)
                sys.stdout.flush()
        time.sleep(0.05)

    sys.stdout.write("\n[AVISO] Tempo de confirmação esgotado; mantendo arquivos locais por enquanto.\n")
    sys.stdout.flush()
    return "n"


def _carregar_registro(caminho_registro: Path) -> dict[str, str]:
    """
    Lê o registro de retenção. Se o arquivo estiver corrompido (editado à mão, disco cheio),
    ele é guardado com outro nome e o registro recomeça vazio: antes, um registro inválido
    travava todo envio, porque cada mídia analisada ia parar em midias_com_erro.
    As mídias que estavam no registro antigo apenas deixam de ser limpas automaticamente.
    """
    if not caminho_registro.exists():
        return {}

    try:
        dados = json.loads(caminho_registro.read_text(encoding="utf-8"))
        if not isinstance(dados, dict):
            raise ValueError("o conteúdo não é um objeto JSON")
        for caminho, processado_em in dados.items():
            if not isinstance(caminho, str) or not isinstance(processado_em, str):
                raise ValueError(f"entrada inválida: {caminho!r}")
            datetime.fromisoformat(processado_em)
    except ValueError as erro:  # inclui json.JSONDecodeError
        copia = caminho_registro.with_name(
            f"{caminho_registro.stem}_corrompido_{datetime.now():%Y%m%d_%H%M%S}{caminho_registro.suffix}"
        )
        caminho_registro.replace(copia)
        log.error("Registro de retenção inválido (%s); guardado em %s e recomeçado vazio.", erro, copia.name)
        return {}

    return dados


def _salvar_registro(caminho_registro: Path, dados: dict[str, str]):
    temporario = caminho_registro.with_name(f"{caminho_registro.name}.{uuid.uuid4().hex[:8]}.tmp")
    temporario.write_text(
        json.dumps(dados, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporario.replace(caminho_registro)


def _resolver_midia_enviada(pasta_enviadas: Path, caminho_relativo: str) -> Path:
    raiz = pasta_enviadas.resolve()
    caminho = Path(caminho_relativo)
    if caminho.is_absolute():
        raise ValueError(f"Caminho absoluto inválido no registro: {caminho_relativo}")

    destino = (raiz / caminho).resolve()
    try:
        destino.relative_to(raiz)
    except ValueError as erro:
        raise ValueError(
            f"Caminho fora da pasta de mídias enviadas: {caminho_relativo}"
        ) from erro
    return destino


def registrar_midia_processada(
    caminho_midia: Path,
    pasta_enviadas: Path,
    caminho_registro: Path,
    processado_em: datetime | None = None,
):
    """Registra a data de sucesso para controlar a retenção local."""
    raiz = pasta_enviadas.resolve()
    caminho = caminho_midia.resolve()
    try:
        relativo = caminho.relative_to(raiz).as_posix()
    except ValueError as erro:
        raise ValueError("A mídia processada precisa estar em midias_enviadas.") from erro

    with _TRAVA_REGISTRO:
        dados = _carregar_registro(caminho_registro)
        dados[relativo] = (processado_em or datetime.now().astimezone()).astimezone().isoformat()
        _salvar_registro(caminho_registro, dados)


def limpar_midias_do_dia_anterior(
    pasta_enviadas: Path,
    caminho_registro: Path,
    agora: datetime | None = None,
) -> int:
    """Remove mídias enviadas com sucesso em dias anteriores ao dia atual."""
    with _TRAVA_REGISTRO:
        dados = _carregar_registro(caminho_registro)
        quantidade_inicial = len(dados)
        data_atual = (agora or datetime.now().astimezone()).astimezone().date()
        removidas = 0

        for relativo, processado_em in list(dados.items()):
            data_processamento = datetime.fromisoformat(processado_em).astimezone().date()
            if data_processamento >= data_atual:
                continue

            # um arquivo travado (aberto em outro programa) não pode impedir a limpeza dos demais
            try:
                midia = _resolver_midia_enviada(pasta_enviadas, relativo)
                if midia.exists():
                    if not midia.is_file():
                        raise ValueError(f"O caminho registrado não é um arquivo: {midia}")
                    apagar_arquivo(midia)
                    removidas += 1
            except (OSError, ValueError) as erro:
                log.warning("Não foi possível remover '%s' agora; nova tentativa depois: %s", relativo, erro)
                continue
            del dados[relativo]

        if removidas or len(dados) != quantidade_inicial:
            _salvar_registro(caminho_registro, dados)

        return removidas


def verificar_espaco_e_solicitar_remocao(
    pasta_enviadas: Path,
    caminho_registro: Path,
    minimo_livre_bytes: int = 100_000_000_000,
    confirmacao: Callable[[str], str] = input,
) -> int:
    """Pede autorização para remover mídias processadas se faltar espaço livre."""
    espaco_livre = shutil.disk_usage(pasta_enviadas).free
    if espaco_livre >= minimo_livre_bytes:
        return 0

    dados = _carregar_registro(caminho_registro)
    candidatos = []
    for relativo, processado_em in dados.items():
        midia = _resolver_midia_enviada(pasta_enviadas, relativo)
        if midia.is_file():
            candidatos.append(
                (datetime.fromisoformat(processado_em).astimezone(), midia, relativo)
            )
    candidatos.sort(key=lambda item: item[0])

    if not candidatos:
        print(
            "[ESPAÇO BAIXO] Há menos de "
            f"{minimo_livre_bytes / 1_000_000_000:.0f} GB livres, "
            "mas não há mídias analisadas disponíveis para remoção."
        )
        return 0

    selecao = []
    bytes_selecionados = 0
    for candidato in candidatos:
        selecao.append(candidato)
        bytes_selecionados += candidato[1].stat().st_size
        if espaco_livre + bytes_selecionados >= minimo_livre_bytes:
            break

    print(
        f"[ESPAÇO BAIXO] Espaço livre: {espaco_livre / 1_000_000_000:.1f} GB. "
        f"A remoção das {len(selecao)} mídia(s) analisada(s) mais antiga(s) "
        f"pode liberar cerca de {bytes_selecionados / 1_000_000_000:.1f} GB."
    )
    try:
        resposta = confirmacao("Deseja remover essas mídias locais? [s/N]: ")
    except EOFError:
        print("[AVISO] Não foi possível pedir confirmação; nenhum arquivo foi removido.")
        return 0

    if resposta.strip().lower() not in {"s", "sim"}:
        print("[INFO] Nenhuma mídia foi removida.")
        return 0

    removidas = 0
    with _TRAVA_REGISTRO:
        # relê o registro: enquanto a pergunta estava na tela, outras mídias podem ter sido registradas
        dados = _carregar_registro(caminho_registro)
        for _, midia, relativo in selecao:
            if relativo not in dados:
                continue
            try:
                if midia.exists():
                    apagar_arquivo(midia)
                    removidas += 1
            except OSError as erro:
                log.warning("Não foi possível remover '%s': %s", relativo, erro)
                continue
            del dados[relativo]
        _salvar_registro(caminho_registro, dados)

    print(f"[INFO] {removidas} mídia(s) analisada(s) removida(s) do computador.")
    return removidas


def limpar_armazenamento_servidor(
    pastas_midias: tuple[Path, ...],
    pasta_resultados: Path,
    retencao: timedelta = timedelta(days=2),
    agora: datetime | None = None,
) -> int:
    """Remove mídias e resultados do servidor que ultrapassaram a retenção."""
    limite_timestamp = (agora or datetime.now().astimezone()).timestamp() - retencao.total_seconds()
    removidos = 0

    for pasta in pastas_midias:
        if not pasta.exists():
            continue
        for midia in pasta.iterdir():
            try:
                if not midia.is_file() or midia.stat().st_mtime > limite_timestamp:
                    continue
                resultado = pasta_resultados / f"{midia.stem}.json"
                apagar_arquivo(midia)
                removidos += 1
                if resultado.exists():
                    apagar_arquivo(resultado)
                    removidos += 1
            except OSError as erro:  # arquivo em uso: fica para a próxima limpeza
                log.warning("Não foi possível remover '%s': %s", midia.name, erro)

    for resultado in pasta_resultados.glob("*.json"):
        try:
            if resultado.is_file() and resultado.stat().st_mtime <= limite_timestamp:
                apagar_arquivo(resultado)
                removidos += 1
        except OSError as erro:
            log.warning("Não foi possível remover '%s': %s", resultado.name, erro)

    return removidos
