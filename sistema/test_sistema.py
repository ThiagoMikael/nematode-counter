import asyncio
from datetime import datetime, timedelta
import io
import json
import os
import sys
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

import cliente_laboratorio
import gerenciador_armazenamento
import servidor_feksa

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))


def criar_pasta(caminho: Path) -> Path:
    caminho.mkdir(parents=True, exist_ok=True)
    return caminho


class TestGerenciadorArmazenamento(unittest.TestCase):
    def test_confirmacao_sem_tty_nao_bloqueia_e_recusa(self):
        falso_stdin = MagicMock()
        falso_stdin.isatty.return_value = False
        with (
            patch.dict(os.environ, {"FEKSA_AUTO_LIMPAR_ESPACO": ""}, clear=False),
            patch.object(gerenciador_armazenamento.sys, "stdin", falso_stdin),
            patch("builtins.input", side_effect=AssertionError("input() não deveria ser chamado")),
        ):
            resposta = gerenciador_armazenamento.solicitar_confirmacao_interativa("Confirmar? ")
            self.assertEqual(resposta, "n")

    def test_confirmacao_auto_limpar_via_variavel_ambiente(self):
        with patch.dict(os.environ, {"FEKSA_AUTO_LIMPAR_ESPACO": "1"}, clear=False):
            resposta = gerenciador_armazenamento.solicitar_confirmacao_interativa("Confirmar? ")
            self.assertEqual(resposta, "s")

    def test_limpeza_servidor_com_muitos_arquivos(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            pasta_fotos = base / "fotos_recebidas"
            pasta_videos = base / "videos_recebidos"
            pasta_resultados = base / "resultados"
            for p in (pasta_fotos, pasta_videos, pasta_resultados):
                p.mkdir(parents=True, exist_ok=True)

            agora = datetime(2026, 11, 17, 12, 0, 0).astimezone()
            ts_antigo = (agora - timedelta(hours=50)).timestamp()
            ts_recente = (agora - timedelta(hours=10)).timestamp()

            for i in range(300):
                pasta = pasta_fotos if i % 2 == 0 else pasta_videos
                ext = ".jpg" if i % 2 == 0 else ".mp4"
                midia = pasta / f"antiga_{i}{ext}"
                midia.write_bytes(b"dados")
                res = pasta_resultados / f"antiga_{i}.json"
                res.write_text("{}", encoding="utf-8")
                os.utime(midia, (ts_antigo, ts_antigo))
                os.utime(res, (ts_antigo, ts_antigo))

            for i in range(100):
                midia = pasta_fotos / f"recente_{i}.jpg"
                midia.write_bytes(b"dados")
                res = pasta_resultados / f"recente_{i}.json"
                res.write_text("{}", encoding="utf-8")
                os.utime(midia, (ts_recente, ts_recente))
                os.utime(res, (ts_recente, ts_recente))

            removidos = gerenciador_armazenamento.limpar_armazenamento_servidor(
                (pasta_fotos, pasta_videos),
                pasta_resultados,
                agora=agora,
            )

            self.assertEqual(removidos, 600)
            self.assertEqual(len(list(pasta_fotos.iterdir())), 100)
            self.assertEqual(len(list(pasta_videos.iterdir())), 0)
            self.assertEqual(len(list(pasta_resultados.iterdir())), 100)

    def test_retencao_cliente_dia_anterior_e_espaco_baixo(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            pasta_enviadas = base / "midias_enviadas"
            pasta_fotos = pasta_enviadas / "fotos"
            pasta_fotos.mkdir(parents=True)
            registro = base / "controle_retencao_midias.json"

            ontem = datetime(2026, 11, 16, 15, 0, 0).astimezone()
            hoje = datetime(2026, 11, 17, 10, 0, 0).astimezone()

            arq_ontem = pasta_fotos / "ontem.jpg"
            arq_hoje = pasta_fotos / "hoje.jpg"
            arq_ontem.write_bytes(b"12345")
            arq_hoje.write_bytes(b"1234567890")

            gerenciador_armazenamento.registrar_midia_processada(
                arq_ontem, pasta_enviadas, registro, processado_em=ontem
            )
            gerenciador_armazenamento.registrar_midia_processada(
                arq_hoje, pasta_enviadas, registro, processado_em=hoje
            )

            removidas = gerenciador_armazenamento.limpar_midias_do_dia_anterior(
                pasta_enviadas, registro, agora=hoje
            )
            self.assertEqual(removidas, 1)
            self.assertFalse(arq_ontem.exists())
            self.assertTrue(arq_hoje.exists())


class TestClienteEServidor(unittest.TestCase):
    def test_enviar_midia_registra_json_e_csv_com_e_sem_confirmacao(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            entrada_fotos = base / "midias_para_enviar" / "fotos"
            enviadas = base / "midias_enviadas"
            enviadas_fotos = enviadas / "fotos"
            erros_fotos = base / "midias_com_erro" / "fotos"
            resultados = base / "resultados_recebidos"
            for p in (entrada_fotos, enviadas_fotos, erros_fotos, resultados):
                p.mkdir(parents=True, exist_ok=True)

            csv_log = resultados / "historico_analises.csv"
            retencao = resultados / "controle_retencao_midias.json"

            with (
                patch.object(cliente_laboratorio, "PASTA_ENTRADA_FOTOS", entrada_fotos),
                patch.object(cliente_laboratorio, "PASTA_ENVIADAS", enviadas),
                patch.object(cliente_laboratorio, "PASTA_ENVIADAS_FOTOS", enviadas_fotos),
                patch.object(cliente_laboratorio, "PASTA_ERROS_FOTOS", erros_fotos),
                patch.object(cliente_laboratorio, "PASTA_RESULTADOS", resultados),
                patch.object(cliente_laboratorio, "ARQUIVO_CSV_LOG", csv_log),
                patch.object(cliente_laboratorio, "ARQUIVO_CONTROLE_RETENCAO", retencao),
            ):
                foto1 = entrada_fotos / "amostra.jpg"
                foto1.write_bytes(b"conteudo_foto_1")
                resp_falsa = MagicMock()
                resp_falsa.json.return_value = {
                    "status": "sucesso",
                    "tipo_midia": "foto",
                    "arquivo_original": "amostra.jpg",
                    "arquivo_servidor": "2026_amostra.jpg",
                    "resultado_ia": {
                        "classe_predita": "exemplo",
                        "confianca": 0.0,
                        "contagem_detectada": 0,
                        "analise_concluida": False,
                    },
                }
                with patch("cliente_laboratorio.requests.post", return_value=resp_falsa):
                    ok1 = cliente_laboratorio.enviar_midia(foto1)

                self.assertFalse(ok1)
                self.assertTrue((erros_fotos / "amostra.jpg").exists())
                self.assertTrue((resultados / "amostra_resultado.json").exists())
                self.assertTrue(csv_log.exists())

                foto2 = entrada_fotos / "amostra.jpg"
                foto2.write_bytes(b"conteudo_foto_2")
                resp_ok = MagicMock()
                resp_ok.json.return_value = {
                    "status": "sucesso",
                    "tipo_midia": "foto",
                    "arquivo_original": "amostra.jpg",
                    "arquivo_servidor": "2026_amostra_2.jpg",
                    "resultado_ia": {
                        "classe_predita": "Meloidogyne",
                        "confianca": 0.98,
                        "contagem_detectada": 3,
                        "analise_concluida": True,
                    },
                }
                with patch("cliente_laboratorio.requests.post", return_value=resp_ok):
                    ok2 = cliente_laboratorio.enviar_midia(foto2)

                self.assertTrue(ok2)
                self.assertTrue((enviadas_fotos / "amostra.jpg").exists())
                self.assertTrue((resultados / "amostra_resultado_1.json").exists())
                dados_retencao = json.loads(retencao.read_text(encoding="utf-8"))
                self.assertIn("fotos/amostra.jpg", dados_retencao)

    def test_servidor_lifespan_e_analise_assincrona(self):
        async def executar():
            with tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                fotos = base / "fotos"
                videos = base / "videos"
                resultados = base / "resultados"
                marcadas = base / "marcadas"
                for p in (fotos, videos, resultados, marcadas):
                    p.mkdir(parents=True, exist_ok=True)

                modelo_falso = MagicMock()
                modelo_falso.names = {0: "nematoide"}
                analise_falsa = {
                    "classe_predita": "nematoide",
                    "confianca": 0.9,
                    "contagem_detectada": 2,
                    "contagem_por_classe": {"nematoide": 2},
                    "analise_concluida": True,
                }

                with (
                    patch.object(servidor_feksa, "PASTA_FOTOS_RECEBIDAS", fotos),
                    patch.object(servidor_feksa, "PASTA_VIDEOS_RECEBIDOS", videos),
                    patch.object(servidor_feksa, "PASTA_RESULTADOS", resultados),
                    patch.object(servidor_feksa, "PASTA_MARCADAS", marcadas),
                    patch.object(servidor_feksa, "API_KEY_ESPERADA", None),
                    patch.dict(os.environ, {"FEKSA_SEM_CHAVE": "1"}),
                    patch.object(servidor_feksa, "PASTA_INDICE", criar_pasta(base / "indice")),
                    patch.object(servidor_feksa, "PASTA_LOTES", criar_pasta(base / "lotes")),
                    patch.object(servidor_feksa, "PASTA_DETECCOES", criar_pasta(base / "deteccoes")),
                    patch.object(servidor_feksa, "carregar_modelo", return_value=modelo_falso),
                    patch.object(servidor_feksa, "executar_ia_foto", return_value=analise_falsa) as ia_foto,
                ):
                    async with servidor_feksa.lifespan(servidor_feksa.app):
                        saude = servidor_feksa.verificar_saude()
                        self.assertEqual(saude["status"], "online")
                        self.assertTrue(saude["modelo_carregado"])

                        upload = servidor_feksa.UploadFile(
                            filename="teste.jpg",
                            file=io.BytesIO(b"imagem_teste"),
                        )
                        resposta = await servidor_feksa.receber_e_analisar_midia(
                            arquivo=upload,
                            x_api_key=None,
                        )
                        self.assertEqual(resposta.status_code, 200)
                        corpo = json.loads(resposta.body.decode("utf-8"))
                        self.assertEqual(corpo["status"], "sucesso")
                        self.assertEqual(len(list(fotos.iterdir())), 1)
                        self.assertEqual(len(list(resultados.iterdir())), 1)
                        self.assertTrue(corpo["resultado_ia"]["analise_concluida"])
                        self.assertIsNone(ia_foto.call_args.args[1])

        asyncio.run(executar())

    def test_servidor_sem_modelo_recusa_com_503_e_mantem_fila(self):
        async def executar():
            with tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                pastas = [base / n for n in ("fotos", "videos", "resultados", "marcadas")]
                for p in pastas:
                    p.mkdir()
                with (
                    patch.object(servidor_feksa, "PASTA_FOTOS_RECEBIDAS", pastas[0]),
                    patch.object(servidor_feksa, "PASTA_VIDEOS_RECEBIDOS", pastas[1]),
                    patch.object(servidor_feksa, "PASTA_RESULTADOS", pastas[2]),
                    patch.object(servidor_feksa, "PASTA_MARCADAS", pastas[3]),
                    patch.object(servidor_feksa, "API_KEY_ESPERADA", None),
                    patch.dict(os.environ, {"FEKSA_SEM_CHAVE": "1"}),
                    patch.object(servidor_feksa, "PASTA_INDICE", criar_pasta(base / "indice")),
                    patch.object(servidor_feksa, "PASTA_LOTES", criar_pasta(base / "lotes")),
                    patch.object(servidor_feksa, "PASTA_DETECCOES", criar_pasta(base / "deteccoes")),
                    patch.object(servidor_feksa, "CAMINHO_MODELO", base / "nao_existe.pt"),
                ):
                    async with servidor_feksa.lifespan(servidor_feksa.app):
                        saude = servidor_feksa.verificar_saude()
                        self.assertFalse(saude["modelo_carregado"])
                        self.assertIn("não encontrado", saude["erro_modelo"])
                        upload = servidor_feksa.UploadFile(filename="x.jpg", file=io.BytesIO(b"x"))
                        with self.assertRaises(servidor_feksa.HTTPException) as ctx:
                            await servidor_feksa.receber_e_analisar_midia(arquivo=upload, x_api_key=None)
                        self.assertEqual(ctx.exception.status_code, 503)
                        self.assertEqual(list(pastas[0].iterdir()), [])

        asyncio.run(executar())

    def test_imagem_marcada_bloqueia_caminho_fora_da_pasta(self):
        with tempfile.TemporaryDirectory() as tmp:
            marcadas = Path(tmp)
            (marcadas / "ok.jpg").write_bytes(b"jpg")
            with (
                patch.object(servidor_feksa, "PASTA_MARCADAS", marcadas),
                patch.object(servidor_feksa, "API_KEY_ESPERADA", "segredo"),
            ):
                with self.assertRaises(servidor_feksa.HTTPException) as ctx:
                    servidor_feksa.baixar_imagem_marcada("ok.jpg", x_api_key="errada")
                self.assertEqual(ctx.exception.status_code, 401)
                with self.assertRaises(servidor_feksa.HTTPException) as ctx:
                    servidor_feksa.baixar_imagem_marcada("../ok.jpg", x_api_key="segredo")
                self.assertEqual(ctx.exception.status_code, 404)
                resposta = servidor_feksa.baixar_imagem_marcada("ok.jpg", x_api_key="segredo")
                self.assertEqual(Path(resposta.path), marcadas / "ok.jpg")

    def test_cliente_baixa_imagem_marcada_e_envia_confianca(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            entrada = base / "entrada"
            enviadas = base / "enviadas"
            resultados = base / "resultados"
            for p in (entrada, enviadas / "fotos", resultados):
                p.mkdir(parents=True)
            foto = entrada / "lamina.jpg"
            foto.write_bytes(b"foto")
            resp_post = MagicMock()
            resp_post.json.return_value = {
                "status": "sucesso", "tipo_midia": "foto", "arquivo_original": "lamina.jpg",
                "arquivo_servidor": "srv_lamina.jpg",
                "resultado_ia": {"contagem_detectada": 4, "analise_concluida": True,
                                 "imagem_marcada": "srv_lamina.jpg"},
            }
            resp_get = MagicMock(content=b"imagem-marcada")
            with (
                patch.object(cliente_laboratorio, "SERVIDOR_FEKSA_URL", "http://srv:8000/analisar"),
                patch.object(cliente_laboratorio, "PASTA_ENVIADAS", enviadas),
                patch.object(cliente_laboratorio, "PASTA_ENVIADAS_FOTOS", enviadas / "fotos"),
                patch.object(cliente_laboratorio, "PASTA_RESULTADOS", resultados),
                patch.object(cliente_laboratorio, "ARQUIVO_CSV_LOG", resultados / "h.csv"),
                patch.object(cliente_laboratorio, "ARQUIVO_CONTROLE_RETENCAO", resultados / "r.json"),
                patch("cliente_laboratorio.requests.post", return_value=resp_post) as post,
                patch("cliente_laboratorio.requests.get", return_value=resp_get) as get,
            ):
                status, dados, _ = cliente_laboratorio.enviar_midia_detalhado(foto, conf=0.5)

            self.assertEqual(status, "ok")
            self.assertEqual(post.call_args.kwargs["data"], {"conf": "0.5"})
            self.assertEqual(get.call_args.args[0], "http://srv:8000/imagem/srv_lamina.jpg")
            local = resultados / dados["resultado_ia"]["imagem_marcada_local"]
            self.assertEqual(local.read_bytes(), b"imagem-marcada")
            self.assertTrue((enviadas / "fotos" / "lamina.jpg").exists())


class AmbienteCliente:

    def __init__(self, tmp):
        b = Path(tmp)
        self.entrada = criar_pasta(b / "entrada" / "fotos")
        self.enviadas = criar_pasta(b / "enviadas")
        criar_pasta(self.enviadas / "fotos")
        self.erros = criar_pasta(b / "erros" / "fotos")
        self.resultados = criar_pasta(b / "resultados")
        self.csv = self.resultados / "historico_analises.csv"
        self.raiz_entrada = b / "entrada"
        self._patches = [
            patch.object(cliente_laboratorio, "PASTA_ENTRADA", self.raiz_entrada),
            patch.object(cliente_laboratorio, "PASTA_ENTRADA_FOTOS", self.entrada),
            patch.object(cliente_laboratorio, "PASTA_ENTRADA_VIDEOS", criar_pasta(b / "entrada" / "videos")),
            patch.object(cliente_laboratorio, "PASTA_ENVIADAS", self.enviadas),
            patch.object(cliente_laboratorio, "PASTA_ENVIADAS_FOTOS", self.enviadas / "fotos"),
            patch.object(cliente_laboratorio, "PASTA_ERROS", self.erros.parent),
            patch.object(cliente_laboratorio, "PASTA_ERROS_FOTOS", self.erros),
            patch.object(cliente_laboratorio, "PASTA_ERROS_VIDEOS", criar_pasta(b / "erros" / "videos")),
            patch.object(cliente_laboratorio, "PASTA_ENVIADAS_VIDEOS", criar_pasta(b / "enviadas" / "videos")),
            patch.object(cliente_laboratorio, "PASTA_RESULTADOS", self.resultados),
            patch.object(cliente_laboratorio, "ARQUIVO_CSV_LOG", self.csv),
            patch.object(cliente_laboratorio, "ARQUIVO_CONTROLE_RETENCAO", self.resultados / "r.json"),
        ]

    def __enter__(self):
        for p in self._patches:
            p.start()
        return self

    def __exit__(self, *_):
        for p in self._patches:
            p.stop()

    def foto(self, nome="a.jpg", conteudo=b"foto"):
        caminho = self.entrada / nome
        caminho.write_bytes(conteudo)
        return caminho


def resposta_http(codigo, detalhe="erro"):
    r = MagicMock()
    r.status_code = codigo
    r.json.return_value = {"detail": detalhe}
    return r


def resposta_ok(nome="a.jpg", contagem=3):
    r = MagicMock()
    r.status_code = 200
    r.json.return_value = {
        "status": "sucesso", "tipo_midia": "foto", "arquivo_original": nome, "arquivo_servidor": "s_" + nome,
        "resultado_ia": {"contagem_detectada": contagem, "analise_concluida": True},
    }
    return r


class TestCorrecoesCliente(unittest.TestCase):

    def test_planilha_aberta_no_excel_nao_causa_reenvio(self):
        with tempfile.TemporaryDirectory() as tmp, AmbienteCliente(tmp) as amb:
            foto = amb.foto()
            original = cliente_laboratorio._escrever_no_csv
            with (
                patch("cliente_laboratorio.requests.post", return_value=resposta_ok()) as post,
                patch.object(cliente_laboratorio, "_escrever_no_csv", side_effect=PermissionError("em uso")),
            ):
                status, _, _ = cliente_laboratorio.enviar_midia_detalhado(foto)
            self.assertEqual(status, cliente_laboratorio.OK)
            self.assertEqual(post.call_count, 1)
            self.assertFalse(foto.exists())
            self.assertTrue((amb.enviadas / "fotos" / "a.jpg").exists())
            pendentes = amb.resultados / "historico_pendente.jsonl"
            self.assertEqual(len(pendentes.read_text(encoding="utf-8").splitlines()), 1)

            foto2 = amb.foto("b.jpg")
            with patch("cliente_laboratorio.requests.post", return_value=resposta_ok("b.jpg")), \
                 patch.object(cliente_laboratorio, "_escrever_no_csv", side_effect=original):
                cliente_laboratorio.enviar_midia_detalhado(foto2)
            linhas = amb.csv.read_text(encoding="utf-8-sig").splitlines()
            self.assertEqual(len(linhas), 3)
            self.assertFalse(pendentes.exists())

    def test_foto_que_o_servidor_nao_consegue_ler_desiste_apos_tentativas(self):
        with tempfile.TemporaryDirectory() as tmp, AmbienteCliente(tmp) as amb:
            foto = amb.foto("corrompida.jpg", b"lixo")
            with patch("cliente_laboratorio.requests.post", return_value=resposta_http(500)) as post:
                status = [cliente_laboratorio.enviar_midia_detalhado(foto)[0] for _ in range(3)]
            self.assertEqual(status, ["repetir", "repetir", "erro"])
            self.assertEqual(post.call_count, 3)
            self.assertTrue((amb.erros / "corrompida.jpg").exists())
            self.assertEqual(json.loads((amb.resultados / "tentativas_envio.json").read_text()), {})

    def test_cada_erro_http_tem_o_destino_certo(self):
        casos = {413: ("erro", False), 400: ("erro", False), 503: ("rede", True), 507: ("rede", True),
                 502: ("rede", True), 401: ("configuracao", True)}
        for codigo, (esperado, fica_na_fila) in casos.items():
            with self.subTest(codigo=codigo), tempfile.TemporaryDirectory() as tmp, AmbienteCliente(tmp) as amb:
                foto = amb.foto()
                with patch("cliente_laboratorio.requests.post", return_value=resposta_http(codigo)):
                    status, _, _ = cliente_laboratorio.enviar_midia_detalhado(foto)
                self.assertEqual(status, esperado)
                self.assertEqual(foto.exists(), fica_na_fila)

    def test_analise_nao_confirmada_fica_marcada_no_historico(self):
        with tempfile.TemporaryDirectory() as tmp, AmbienteCliente(tmp) as amb:
            foto = amb.foto()
            r = resposta_ok()
            r.json.return_value["resultado_ia"]["analise_concluida"] = False
            with patch("cliente_laboratorio.requests.post", return_value=r):
                status, _, _ = cliente_laboratorio.enviar_midia_detalhado(foto)
            self.assertEqual(status, "nao_concluida")
            import csv as _csv
            with amb.csv.open(encoding="utf-8-sig") as f:
                linha = list(_csv.DictReader(f, delimiter=";"))[0]
            self.assertEqual(linha["situacao"], "nao_confirmada")

    def test_historico_no_formato_antigo_e_guardado_a_parte(self):
        with tempfile.TemporaryDirectory() as tmp, AmbienteCliente(tmp) as amb:
            amb.csv.write_text("data_hora_local;tipo_midia\nx;y\n", encoding="utf-8-sig")
            cliente_laboratorio.registrar_csv(resposta_ok().json.return_value)
            self.assertTrue(any(amb.resultados.glob("historico_analises_ate_*.csv")))
            self.assertIn("situacao", amb.csv.read_text(encoding="utf-8-sig").splitlines()[0])

    def test_monitor_continua_depois_de_erro_inesperado(self):
        with tempfile.TemporaryDirectory() as tmp, AmbienteCliente(tmp) as amb:
            amb.foto()
            sonos = []

            def dormir(segundos):
                sonos.append(segundos)
                if len(sonos) >= 2:
                    raise KeyboardInterrupt

            with (
                patch.object(cliente_laboratorio, "preparar_pastas"),
                patch.object(cliente_laboratorio, "configurar_log"),
                patch.object(cliente_laboratorio, "aguardar_arquivo_estavel", return_value=True),
                patch.object(cliente_laboratorio, "enviar_midia_detalhado",
                             side_effect=[OSError("disco de rede caiu"), ("ok", None, None)]) as enviar,
                patch.object(cliente_laboratorio.time, "sleep", side_effect=dormir),
            ):
                cliente_laboratorio.monitorar_pasta()
            self.assertEqual(enviar.call_count, 2)

    def test_servidor_fora_aumenta_a_espera(self):
        with tempfile.TemporaryDirectory() as tmp, AmbienteCliente(tmp) as amb:
            amb.foto()
            sonos = []

            def dormir(segundos):
                sonos.append(segundos)
                if len(sonos) >= 4:
                    raise KeyboardInterrupt

            with (
                patch.object(cliente_laboratorio, "preparar_pastas"),
                patch.object(cliente_laboratorio, "configurar_log"),
                patch.object(cliente_laboratorio, "aguardar_arquivo_estavel", return_value=True),
                patch.object(cliente_laboratorio, "enviar_midia_detalhado", return_value=("rede", None, "")),
                patch.object(cliente_laboratorio.time, "sleep", side_effect=dormir),
            ):
                cliente_laboratorio.monitorar_pasta()
            self.assertEqual(sonos, [4.0, 8.0, 16.0, 32.0])

    def test_arquivo_somente_leitura_e_enviado(self):
        with tempfile.TemporaryDirectory() as tmp:
            foto = Path(tmp) / "pendrive.jpg"
            foto.write_bytes(b"foto")
            antigo = time.time() - 60
            os.utime(foto, (antigo, antigo))
            os.chmod(foto, 0o444)
            try:
                self.assertTrue(cliente_laboratorio.aguardar_arquivo_estavel(foto))
            finally:
                os.chmod(foto, 0o644)


class TestCorrecoesArmazenamento(unittest.TestCase):
    def test_registro_corrompido_nao_trava_o_sistema(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            registro = base / "controle.json"
            registro.write_text("{isto não é json", encoding="utf-8")
            enviadas = criar_pasta(base / "enviadas")
            self.assertEqual(gerenciador_armazenamento.limpar_midias_do_dia_anterior(enviadas, registro), 0)
            self.assertTrue(any(base.glob("controle_corrompido_*.json")))
            foto = enviadas / "nova.jpg"
            foto.write_bytes(b"x")
            gerenciador_armazenamento.registrar_midia_processada(foto, enviadas, registro)
            self.assertIn("nova.jpg", json.loads(registro.read_text(encoding="utf-8")))

    def test_arquivo_travado_nao_impede_limpeza_dos_outros(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            enviadas = criar_pasta(base / "enviadas")
            registro = base / "r.json"
            ontem = datetime(2026, 11, 16, 15, 0).astimezone()
            hoje = datetime(2026, 11, 17, 10, 0).astimezone()
            for nome in ("travada.jpg", "livre.jpg"):
                (enviadas / nome).write_bytes(b"x")
                gerenciador_armazenamento.registrar_midia_processada(enviadas / nome, enviadas, registro, ontem)
            unlink_real = Path.unlink

            def unlink(self, *a, **k):
                if self.name == "travada.jpg":
                    raise PermissionError("aberta em outro programa")
                return unlink_real(self, *a, **k)

            with patch.object(Path, "unlink", unlink):
                removidas = gerenciador_armazenamento.limpar_midias_do_dia_anterior(enviadas, registro, hoje)
            self.assertEqual(removidas, 1)
            self.assertFalse((enviadas / "livre.jpg").exists())
            self.assertEqual(list(json.loads(registro.read_text(encoding="utf-8"))), ["travada.jpg"])


class TestCorrecoesServidor(unittest.TestCase):
    def _pastas(self, base):
        nomes = ("PASTA_FOTOS_RECEBIDAS", "PASTA_VIDEOS_RECEBIDOS", "PASTA_RESULTADOS", "PASTA_MARCADAS",
                 "PASTA_INDICE", "PASTA_LOTES", "PASTA_DETECCOES")
        return [patch.object(servidor_feksa, n, criar_pasta(base / n.lower())) for n in nomes]

    def test_servidor_recusa_subir_sem_chave(self):
        async def executar():
            with (
                patch.object(servidor_feksa, "API_KEY_ESPERADA", None),
                patch.dict(os.environ, {"FEKSA_SEM_CHAVE": ""}),
            ):
                with self.assertRaises(RuntimeError):
                    async with servidor_feksa.lifespan(servidor_feksa.app):
                        pass

        asyncio.run(executar())

    def test_mesmo_arquivo_e_analisado_uma_vez_so(self):
        async def executar():
            with tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                modelo = MagicMock()
                modelo.names = {0: "J2"}
                analise = {"contagem_detectada": 2, "analise_concluida": True}

                def ia_lenta(*_):
                    time.sleep(0.3)
                    return dict(analise)

                patches = self._pastas(base) + [
                    patch.object(servidor_feksa, "API_KEY_ESPERADA", "chave"),
                    patch.object(servidor_feksa, "MODELO_IA", modelo),
                    patch.object(servidor_feksa, "executar_ia_foto", side_effect=ia_lenta),
                ]
                for p in patches:
                    p.start()
                try:
                    def envio():
                        upload = servidor_feksa.UploadFile(filename="f.jpg", file=io.BytesIO(b"mesma foto"))
                        return servidor_feksa.receber_e_analisar_midia(arquivo=upload, x_api_key="chave", lote="L1")

                    r1, r2 = await asyncio.gather(envio(), envio())
                    r3 = await envio()
                    self.assertEqual(servidor_feksa.executar_ia_foto.call_count, 1)
                    corpos = [json.loads(r.body) for r in (r1, r2, r3)]
                    self.assertEqual(len({c["arquivo_servidor"] for c in corpos}), 1)
                    self.assertTrue(corpos[2]["reaproveitada"])
                    self.assertEqual(len(list((base / "pasta_fotos_recebidas").iterdir())), 1)
                    lote = json.loads((base / "pasta_lotes" / "L1.json").read_text(encoding="utf-8"))
                    self.assertEqual(len(lote), 1)
                finally:
                    for p in patches:
                        p.stop()

        asyncio.run(executar())

    def test_chave_errada_e_arquivo_grande_demais(self):
        async def executar():
            with tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                modelo = MagicMock()
                modelo.names = {0: "J2"}
                patches = self._pastas(base) + [
                    patch.object(servidor_feksa, "API_KEY_ESPERADA", "chave"),
                    patch.object(servidor_feksa, "MODELO_IA", modelo),
                    patch.object(servidor_feksa, "LIMITE_UPLOAD_BYTES", 10),
                ]
                for p in patches:
                    p.start()
                try:
                    up = servidor_feksa.UploadFile(filename="f.jpg", file=io.BytesIO(b"x" * 20))
                    with self.assertRaises(servidor_feksa.HTTPException) as ctx:
                        await servidor_feksa.receber_e_analisar_midia(arquivo=up, x_api_key="errada")
                    self.assertEqual(ctx.exception.status_code, 401)
                    up = servidor_feksa.UploadFile(filename="f.jpg", file=io.BytesIO(b"x" * 20))
                    with self.assertRaises(servidor_feksa.HTTPException) as ctx:
                        await servidor_feksa.receber_e_analisar_midia(arquivo=up, x_api_key="chave")
                    self.assertEqual(ctx.exception.status_code, 413)
                    self.assertEqual(list((base / "pasta_fotos_recebidas").iterdir()), [])
                finally:
                    for p in patches:
                        p.stop()

        asyncio.run(executar())

    def test_saude_nao_expoe_caminhos_do_servidor(self):
        saude = servidor_feksa.verificar_saude()
        self.assertNotIn("pasta_fotos", saude)
        self.assertNotIn("pasta_videos", saude)


class TestEnvioDaPasta(unittest.TestCase):

    def test_foto_com_erro_nao_interrompe_o_lote(self):
        try:
            import envio_lote
        except ImportError:
            self.skipTest("PySide6 não instalado")
        with tempfile.TemporaryDirectory() as tmp, AmbienteCliente(tmp) as amb:
            pasta = criar_pasta(Path(tmp) / "lamina")
            for nome in ("a.jpg", "b.jpg", "c.jpg"):
                (pasta / nome).write_bytes(nome.encode())
            respostas = [
                ("ok", resposta_ok("a.jpg").json.return_value, None),
                ("erro", None, "imagem corrompida"),
                ("ok", resposta_ok("c.jpg").json.return_value, None),
            ]
            with (
                patch.object(envio_lote, "PASTA_RELATORIOS", criar_pasta(Path(tmp) / "relatorios")),
                patch.object(cliente_laboratorio, "enviar_midia_detalhado", side_effect=respostas) as enviar,
                patch.object(cliente_laboratorio, "montar_quadrante", return_value={"contagem_detectada": 5}) as quad,
            ):
                envio = envio_lote.EnvioLote(pasta)
                envio.run()
            rel = json.loads((envio.destino / "relatorio.json").read_text(encoding="utf-8"))
            self.assertEqual(enviar.call_count, 3)
            self.assertEqual([e["status"] for e in rel["itens"]], ["ok", "erro", "ok"])
            self.assertEqual(rel["aviso"], "")
            quad.assert_called_once()
            self.assertEqual(enviar.call_args.kwargs["tentativas_maximas"], 1)

    def test_servidor_fora_interrompe_o_lote(self):
        try:
            import envio_lote
        except ImportError:
            self.skipTest("PySide6 não instalado")
        with tempfile.TemporaryDirectory() as tmp, AmbienteCliente(tmp) as amb:
            pasta = criar_pasta(Path(tmp) / "lamina")
            for nome in ("a.jpg", "b.jpg"):
                (pasta / nome).write_bytes(nome.encode())
            with (
                patch.object(envio_lote, "PASTA_RELATORIOS", criar_pasta(Path(tmp) / "relatorios")),
                patch.object(cliente_laboratorio, "enviar_midia_detalhado", return_value=("rede", None, "sem conexão")),
                patch.object(cliente_laboratorio, "montar_quadrante") as quad,
            ):
                envio = envio_lote.EnvioLote(pasta)
                envio.run()
            rel = json.loads((envio.destino / "relatorio.json").read_text(encoding="utf-8"))
            self.assertEqual(len(rel["itens"]), 1)
            self.assertIn("indisponível", rel["aviso"])
            quad.assert_not_called()
            self.assertEqual(list(amb.entrada.iterdir()), [])
            fila = amb.raiz_entrada / "interface_temporaria"
            self.assertEqual(list(fila.iterdir()) if fila.exists() else [], [])


class TestRevisaoIndependente(unittest.TestCase):

    def test_01_planilha_regravada_pelo_excel_nao_vira_erro(self):
        with tempfile.TemporaryDirectory() as tmp, AmbienteCliente(tmp) as amb:
            amb.csv.write_bytes("data_hora_local;arquivo\nx;lâmina 1.jpg\n".encode("cp1252"))
            foto = amb.foto()
            with patch("cliente_laboratorio.requests.post", return_value=resposta_ok()):
                status, _, _ = cliente_laboratorio.enviar_midia_detalhado(foto)
            self.assertEqual(status, "ok")
            self.assertTrue(any(amb.resultados.glob("historico_analises_ate_*.csv")))
            self.assertEqual(len(amb.csv.read_text(encoding="utf-8-sig").splitlines()), 2)

    def test_01_qualquer_falha_do_csv_nao_muda_o_resultado(self):
        with tempfile.TemporaryDirectory() as tmp, AmbienteCliente(tmp) as amb:
            foto = amb.foto()
            with (
                patch("cliente_laboratorio.requests.post", return_value=resposta_ok()),
                patch.object(cliente_laboratorio, "_escrever_no_csv", side_effect=UnicodeDecodeError("x", b"", 0, 1, "y")),
            ):
                status, _, _ = cliente_laboratorio.enviar_midia_detalhado(foto)
            self.assertEqual(status, "ok")
            self.assertTrue((amb.resultados / "historico_pendente.jsonl").exists())

    def test_02_ovo_dentro_da_caixa_de_um_j2_de_outra_foto_nao_some(self):
        import quadrante
        fotos = [
            {"classe": "ovo", "confianca": 0.90, "caixa": [610, 300, 630, 320], "foto": 0},
            {"classe": "ovo", "confianca": 0.88, "caixa": [610, 300, 630, 320], "foto": 1},
            {"classe": "J2", "confianca": 0.60, "caixa": [560, 250, 700, 400], "foto": 0},
        ]
        mantidas = []
        for det in sorted(fotos, key=lambda d: -d["confianca"]):
            for m in mantidas:
                if m["foto"] == det["foto"]:
                    continue
                if det["classe"] == m["classe"]:
                    if quadrante._sobreposicao_relativa(m["caixa"], det["caixa"]) > quadrante.LIMITE_SOBREPOSICAO:
                        break
                elif quadrante._iou(m["caixa"], det["caixa"]) > quadrante.LIMITE_IOU_OUTRA_CLASSE:
                    break
            else:
                mantidas.append(det)
        self.assertEqual(sorted(d["classe"] for d in mantidas), ["J2", "ovo"])

    def test_03_video_truncado_nao_vira_contagem_definitiva(self):
        import cv2
        import numpy as np
        from ultralytics import YOLO
        from contagem import analisar_video
        with tempfile.TemporaryDirectory() as tmp:
            caminho = Path(tmp) / "v.avi"
            out = cv2.VideoWriter(str(caminho), cv2.VideoWriter_fourcc(*"MJPG"), 30, (320, 240))
            for i in range(60):
                quadro = np.full((240, 320, 3), 40, np.uint8)
                cv2.circle(quadro, (20 + i * 4, 120), 10, (255, 255, 255), -1)
                out.write(quadro)
            out.release()
            dados = caminho.read_bytes()
            caminho.write_bytes(dados[: len(dados) // 4])
            modelo = YOLO("yolo11n.yaml")
            with self.assertRaises(RuntimeError) as ctx:
                analisar_video(modelo, caminho, 0.35, "cpu")
            self.assertIn("incompleto", str(ctx.exception))

    def test_05_trocar_de_pasta_durante_miniaturas_lentas_nao_derruba(self):
        try:
            os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
            from PySide6.QtCore import QSettings, QSize
            from PySide6.QtGui import QImage
            from PySide6.QtWidgets import QApplication
            import interface_laboratorio as il
        except ImportError:
            self.skipTest("PySide6 não instalado")
        app = QApplication.instance() or QApplication([])

        class LeitorLento:
            def __init__(self, _): pass
            def setAutoTransform(self, _): pass
            def size(self): return QSize()
            def read(self):
                time.sleep(1.5)
                return QImage(4, 4, QImage.Format_RGB32)

        with tempfile.TemporaryDirectory() as tmp, AmbienteCliente(tmp):
            a, b = criar_pasta(Path(tmp) / "a"), criar_pasta(Path(tmp) / "b")
            (a / "grande.tif").write_bytes(b"x")
            (b / "f1.jpg").write_bytes(b"x")
            with (
                patch.object(il, "QImageReader", LeitorLento),
                patch.object(il, "QSettings", lambda *_: QSettings(str(Path(tmp) / "s.ini"), QSettings.IniFormat)),
                patch.object(il, "PASTA_RELATORIOS", criar_pasta(Path(tmp) / "rel")),
                patch.object(il.cl, "configurar_log"),
            ):
                j = il.JanelaLaboratorio()
                j._definir_pasta(a)
                time.sleep(0.2)
                j._definir_pasta(b)
                self.assertEqual(len(j._carregadores_antigos), 1)
                fim = time.time() + 6
                while time.time() < fim and j._carregadores_antigos:
                    app.processEvents()
                    time.sleep(0.05)
                self.assertEqual(j._carregadores_antigos, [])
                self.assertEqual(j.lista_miniaturas.count(), 1)
                j.close()

    def test_06_14_18_lote_quadrante_antes_dos_videos_com_fotos_aceitas_e_nome_original(self):
        try:
            import envio_lote
        except ImportError:
            self.skipTest("PySide6 não instalado")
        with tempfile.TemporaryDirectory() as tmp, AmbienteCliente(tmp) as amb:
            pasta = criar_pasta(Path(tmp) / "lamina")
            for nome in ("a.jpg", "b.jpg", "longo.mp4"):
                (pasta / nome).write_bytes(nome.encode())
            fila = criar_pasta(amb.raiz_entrada / "interface_temporaria")
            (fila / "a.jpg").write_bytes(b"sobra")
            enviados = []

            def enviar(copia, **kw):
                enviados.append((copia.parent.name, kw["nome_envio"]))
                if copia.suffix == ".mp4":
                    return "rede", None, "Read timed out"
                if copia.name.startswith("b"):
                    return "erro", None, "corrompida"
                return "ok", resposta_ok(copia.name).json.return_value, None

            with (
                patch.object(envio_lote, "PASTA_RELATORIOS", criar_pasta(Path(tmp) / "relatorios")),
                patch.object(cliente_laboratorio, "enviar_midia_detalhado", side_effect=enviar),
                patch.object(cliente_laboratorio, "montar_quadrante", return_value={"contagem_detectada": 4}) as quad,
            ):
                envio = envio_lote.EnvioLote(pasta)
                envio.run()
            rel = json.loads((envio.destino / "relatorio.json").read_text(encoding="utf-8"))
            self.assertEqual(rel["quadrante"], {"contagem_detectada": 4})
            self.assertEqual(quad.call_args.args[2], ["s_a.jpg"])
            self.assertEqual([n for _, n in enviados], ["a.jpg", "b.jpg", "longo.mp4"])
            self.assertEqual({p for p, _ in enviados}, {"interface_temporaria"})
            self.assertEqual(list(fila.iterdir()), [])

    def test_07_registro_feito_durante_a_pergunta_de_espaco_nao_se_perde(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            enviadas = criar_pasta(base / "enviadas")
            registro = base / "r.json"
            velha = enviadas / "velha.jpg"
            velha.write_bytes(b"x" * 10)
            gerenciador_armazenamento.registrar_midia_processada(velha, enviadas, registro)

            def pergunta(_):
                nova = enviadas / "nova.jpg"
                nova.write_bytes(b"x")
                gerenciador_armazenamento.registrar_midia_processada(nova, enviadas, registro)
                return "s"

            livre = MagicMock(free=0)
            with patch.object(gerenciador_armazenamento.shutil, "disk_usage", return_value=livre):
                gerenciador_armazenamento.verificar_espaco_e_solicitar_remocao(enviadas, registro, 100, pergunta)
            dados = json.loads(registro.read_text(encoding="utf-8"))
            self.assertIn("nova.jpg", dados)
            self.assertNotIn("velha.jpg", dados)

    def test_08_arquivo_somente_leitura_e_apagado(self):
        with tempfile.TemporaryDirectory() as tmp:
            arquivo = Path(tmp) / "ro.jpg"
            arquivo.write_bytes(b"x")
            os.chmod(arquivo, 0o444)
            unlink_real = Path.unlink
            chamadas = []

            def unlink_windows(self, *a, **k):
                chamadas.append(1)
                if not os.access(self, os.W_OK):
                    raise PermissionError("somente-leitura")
                return unlink_real(self, *a, **k)

            with patch.object(Path, "unlink", unlink_windows):
                gerenciador_armazenamento.apagar_arquivo(arquivo)
            self.assertFalse(arquivo.exists())
            self.assertEqual(len(chamadas), 2)

    def test_09_costura_por_candidatos_acha_as_mesmas_posicoes(self):
        import cv2
        import numpy as np
        import quadrante
        rng = np.random.default_rng(5)
        lamina = np.full((1300, 1700, 3), 200, np.uint8)
        for _ in range(2500):
            c = (int(rng.integers(0, 1700)), int(rng.integers(0, 1300)))
            cv2.circle(lamina, c, int(rng.integers(3, 14)), tuple(int(x) for x in rng.integers(40, 180, 3)), -1)
        with tempfile.TemporaryDirectory() as tmp:
            fotos, verdade = [], {}
            for r in range(3):
                for c in range(3):
                    nome = f"t{r}{c}.jpg"
                    cv2.imwrite(str(Path(tmp) / nome), lamina[r * 380:r * 380 + 560, c * 480:c * 480 + 700])
                    verdade[nome] = (c * 480, r * 380)
                    fotos.append({"caminho": Path(tmp) / nome, "nome": nome, "deteccoes": []})
            with patch.object(quadrante, "TODOS_OS_PARES_ATE", 4), patch.object(quadrante, "CANDIDATOS_POR_FOTO", 4):
                r = quadrante.montar_quadrante(fotos, ["J2"], Path(tmp) / "q.jpg")
            self.assertEqual(r["fotos_encaixadas"], 9)
            for nome, (x, y) in verdade.items():
                self.assertAlmostEqual(r["posicoes"][nome][0], x, delta=3)
                self.assertAlmostEqual(r["posicoes"][nome][1], y, delta=3)

    def test_10_nome_com_cerquilha_chega_inteiro_ao_servidor(self):
        import requests
        with tempfile.TemporaryDirectory() as tmp, AmbienteCliente(tmp):
            with (
                patch.object(cliente_laboratorio, "SERVIDOR_FEKSA_URL", "http://srv:8000/analisar"),
                patch("cliente_laboratorio.requests.get", return_value=MagicMock(content=b"x")) as get,
            ):
                cliente_laboratorio.baixar_imagem_marcada("2026_lamina #3.jpg", "lamina #3")
            caminho = requests.Request("GET", get.call_args.args[0]).prepare().path_url
            self.assertEqual(caminho, "/imagem/2026_lamina%20%233.jpg")

    def test_11_12_15_cache_usa_nome_atual_respeita_modelo_e_renova_prazo(self):
        async def executar():
            with tempfile.TemporaryDirectory() as tmp:
                base = Path(tmp)
                modelo = MagicMock()
                modelo.names = {0: "J2"}
                ia = MagicMock(side_effect=lambda *_: {"contagem_detectada": 1, "analise_concluida": True})
                pastas = {n: criar_pasta(base / n.lower()) for n in (
                    "PASTA_FOTOS_RECEBIDAS", "PASTA_VIDEOS_RECEBIDOS", "PASTA_RESULTADOS", "PASTA_MARCADAS",
                    "PASTA_INDICE", "PASTA_LOTES", "PASTA_DETECCOES")}
                patches = [patch.object(servidor_feksa, n, v) for n, v in pastas.items()] + [
                    patch.object(servidor_feksa, "API_KEY_ESPERADA", "k"),
                    patch.object(servidor_feksa, "MODELO_IA", modelo),
                    patch.object(servidor_feksa, "executar_ia_foto", ia),
                    patch.object(servidor_feksa, "IDENTIDADE_MODELO", "modeloA"),
                ]
                for p in patches:
                    p.start()
                try:
                    async def envio(nome):
                        up = servidor_feksa.UploadFile(filename=nome, file=io.BytesIO(b"mesmo conteudo"))
                        r = await servidor_feksa.receber_e_analisar_midia(arquivo=up, x_api_key="k")
                        return json.loads(r.body)

                    await envio("lamina_A.jpg")
                    foto = next(pastas["PASTA_FOTOS_RECEBIDAS"].iterdir())
                    antigo = time.time() - 40 * 3600
                    os.utime(foto, (antigo, antigo))
                    segundo = await envio("lamina_B.jpg")
                    self.assertEqual(segundo["arquivo_original"], "lamina_B.jpg")
                    self.assertTrue(segundo["reaproveitada"])
                    self.assertGreater(foto.stat().st_mtime, time.time() - 60)
                    self.assertEqual(ia.call_count, 1)
                    with patch.object(servidor_feksa, "IDENTIDADE_MODELO", "modeloB"):
                        terceiro = await envio("lamina_A.jpg")
                    self.assertNotIn("reaproveitada", terceiro)
                    self.assertEqual(ia.call_count, 2)
                finally:
                    for p in patches:
                        p.stop()

        asyncio.run(executar())

    def test_13_midia_aberta_em_outro_programa_nao_deixa_nada_pela_metade(self):
        with tempfile.TemporaryDirectory() as tmp, AmbienteCliente(tmp) as amb:
            foto = amb.foto()
            with (
                patch("cliente_laboratorio.requests.post", return_value=resposta_ok()),
                patch.object(cliente_laboratorio.os, "replace", side_effect=PermissionError("aberta no visualizador")),
            ):
                status, _, _ = cliente_laboratorio.enviar_midia_detalhado(foto)
            self.assertEqual(status, "em_uso")
            self.assertTrue(foto.exists())
            self.assertEqual(list((amb.enviadas / "fotos").iterdir()), [])
            self.assertEqual(list(amb.resultados.glob("*_resultado.json")), [])
            self.assertFalse(amb.csv.exists())

    def test_14_quadrante_so_com_as_fotos_indicadas(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            fotos = criar_pasta(base / "fotos")
            lotes = criar_pasta(base / "lotes")
            det = criar_pasta(base / "det")
            itens = []
            for nome in ("s1.jpg", "s2.jpg"):
                (fotos / nome).write_bytes(b"x")
                (det / f"{Path(nome).stem}.json").write_text("[]", encoding="utf-8")
                itens.append({"arquivo_original": nome, "arquivo_servidor": nome, "tipo_midia": "foto"})
            (lotes / "L.json").write_text(json.dumps(itens), encoding="utf-8")
            recebidas = {}

            def falso(fotos_q, nomes, destino):
                recebidas["nomes"] = [f["nome"] for f in fotos_q]
                return {"contagem_detectada": 0}

            with (
                patch.object(servidor_feksa, "PASTA_FOTOS_RECEBIDAS", fotos),
                patch.object(servidor_feksa, "PASTA_LOTES", lotes),
                patch.object(servidor_feksa, "PASTA_DETECCOES", det),
                patch.object(servidor_feksa, "PASTA_MARCADAS", criar_pasta(base / "m")),
                patch("quadrante.montar_quadrante", side_effect=falso),
            ):
                servidor_feksa.executar_quadrante("L", ["s2.jpg"])
            self.assertEqual(recebidas["nomes"], ["s2.jpg"])

    def test_16_sucesso_zera_falhas_anteriores(self):
        with tempfile.TemporaryDirectory() as tmp, AmbienteCliente(tmp) as amb:
            foto = amb.foto()
            with patch("cliente_laboratorio.requests.post", return_value=resposta_http(500)):
                cliente_laboratorio.enviar_midia_detalhado(foto)
                cliente_laboratorio.enviar_midia_detalhado(foto)
            with patch("cliente_laboratorio.requests.post", return_value=resposta_ok()):
                self.assertEqual(cliente_laboratorio.enviar_midia_detalhado(foto)[0], "ok")
            self.assertEqual(json.loads((amb.resultados / "tentativas_envio.json").read_text()), {})


class TestRelatoriosDoLaboratorio(unittest.TestCase):

    def _relatorio(self, base, amostra="Soja T3", contagem=6):
        import envio_lote
        pasta = criar_pasta(base / "relatorios" / f"20261127_100000_{amostra.replace(' ', '_')}")
        rel = {
            "lote": pasta.name, "pasta_origem": str(base / "lamina"), "amostra": amostra,
            "observacoes": "coleta 20/11", "criado_em": "2026-11-27T10:00:00", "confianca_minima": 0.35,
            "itens": [
                {"arquivo": "a.jpg", "tipo": "foto", "status": "ok", "mensagem": "", "arquivo_servidor": "s_a.jpg",
                 "contagem_detectada": 4, "contagem_por_classe": {"J2": 3, "ovo": 1}, "resultado_ia": {}, "imagem": None},
                {"arquivo": "b.jpg", "tipo": "foto", "status": "erro", "mensagem": "corrompida", "arquivo_servidor": None,
                 "contagem_detectada": None, "contagem_por_classe": {}, "resultado_ia": {}, "imagem": None},
            ],
            "quadrante": {"contagem_detectada": contagem, "contagem_por_classe": {"J2": contagem - 1, "ovo": 1},
                          "fotos_encaixadas": 1, "fotos_total": 1, "repetidas_removidas": 0},
            "aviso": "",
        }
        envio_lote.salvar_relatorio(pasta, rel)
        return pasta

    def test_amostra_e_observacoes_vao_para_o_relatorio(self):
        try:
            import envio_lote
        except ImportError:
            self.skipTest("PySide6 não instalado")
        with tempfile.TemporaryDirectory() as tmp, AmbienteCliente(tmp):
            pasta = criar_pasta(Path(tmp) / "lamina")
            (pasta / "a.jpg").write_bytes(b"a")
            with (
                patch.object(envio_lote, "PASTA_RELATORIOS", criar_pasta(Path(tmp) / "relatorios")),
                patch.object(cliente_laboratorio, "enviar_midia_detalhado",
                             return_value=("ok", resposta_ok().json.return_value, None)),
                patch.object(cliente_laboratorio, "montar_quadrante", return_value={"contagem_detectada": 3}),
            ):
                envio = envio_lote.EnvioLote(pasta, "  Soja talhão 3  ", "solo argiloso")
                envio.run()
            rel = json.loads((envio.destino / "relatorio.json").read_text(encoding="utf-8"))
            self.assertEqual((rel["amostra"], rel["observacoes"]), ("Soja talhão 3", "solo argiloso"))
            self.assertIn("Soja talhão 3", (envio.destino / "relatorio.csv").read_text(encoding="utf-8-sig"))
            self.assertEqual(envio_lote.EnvioLote(pasta).amostra, "lamina")

    def test_conferencia_do_tecnico_e_salva_e_pode_ser_atualizada(self):
        try:
            import envio_lote
        except ImportError:
            self.skipTest("PySide6 não instalado")
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            with patch.object(envio_lote, "PASTA_RELATORIOS", base / "relatorios"):
                pasta = self._relatorio(base)
                envio_lote.salvar_conferencia(pasta, 7, "contei 7 no microscópio")
                rel = envio_lote.ler_relatorio(pasta)
                self.assertEqual(rel["conferencia"]["contagem"], 7)
                self.assertNotIn("_pasta", json.loads((pasta / "relatorio.json").read_text(encoding="utf-8")))
                self.assertIn("NEMATOIDES CONFERIDOS", (pasta / "relatorio.csv").read_text(encoding="utf-8-sig"))
                envio_lote.salvar_conferencia(pasta, 8)
                self.assertEqual(envio_lote.ler_relatorio(pasta)["conferencia"]["contagem"], 8)

    def test_planilha_geral_tem_uma_linha_por_amostra_com_diferenca(self):
        try:
            import envio_lote
        except ImportError:
            self.skipTest("PySide6 não instalado")
        import csv as _csv
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            with patch.object(envio_lote, "PASTA_RELATORIOS", base / "relatorios"):
                p1 = self._relatorio(base, "Soja T3", 6)
                p2 = self._relatorio(base, "Milho T1", 10)
                envio_lote.salvar_conferencia(p1, 7)
                rels = [envio_lote.ler_relatorio(p) for p in (p1, p2)]
                destino = envio_lote.exportar_planilha_geral(rels, base / "geral.csv")
            with destino.open(encoding="utf-8-sig") as f:
                linhas = list(_csv.DictReader(f, delimiter=";"))
            self.assertEqual([l["Amostra"] for l in linhas], ["Soja T3", "Milho T1"])
            # A conferência compara com os nematoides; os ovos ficam em coluna separada.
            self.assertEqual(linhas[0]["Nematoides conferidos"], "7")
            self.assertEqual(linhas[0]["Diferenca (conferida - IA)"], "2")
            self.assertEqual(linhas[1]["Nematoides conferidos"], "")
            self.assertEqual(linhas[0]["Nematoides (IA)"], "5")
            self.assertEqual(linhas[0]["Ovos (IA)"], "1")
            self.assertEqual(linhas[0]["Arquivos com erro"], "1")

    def test_excluir_so_apaga_dentro_da_pasta_de_relatorios(self):
        try:
            import envio_lote
        except ImportError:
            self.skipTest("PySide6 não instalado")
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            fora = criar_pasta(base / "fotos_do_tecnico")
            with patch.object(envio_lote, "PASTA_RELATORIOS", base / "relatorios"):
                pasta = self._relatorio(base)
                with self.assertRaises(ValueError):
                    envio_lote.excluir_relatorio(fora)
                with self.assertRaises(ValueError):
                    envio_lote.excluir_relatorio(base / "relatorios")
                envio_lote.excluir_relatorio(pasta)
            self.assertFalse(pasta.exists())
            self.assertTrue(fora.exists())

    def test_laudo_pdf_e_gerado_com_os_dados_da_amostra(self):
        try:
            os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
            from PySide6.QtWidgets import QApplication
            from PySide6.QtPdf import QPdfDocument
            import envio_lote
            from laudo import gerar_laudo_pdf
        except ImportError:
            self.skipTest("PySide6 não instalado")
        QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            with patch.object(envio_lote, "PASTA_RELATORIOS", base / "relatorios"):
                pasta = self._relatorio(base)
                envio_lote.salvar_conferencia(pasta, 7, "ok")
                rel = {k: v for k, v in envio_lote.ler_relatorio(pasta).items() if not k.startswith("_")}
            destino = gerar_laudo_pdf(rel, pasta, base / "laudo.pdf")
            doc = QPdfDocument()
            doc.load(str(destino))
            self.assertGreaterEqual(doc.pageCount(), 1)
            texto = doc.getAllText(0).text()
            for esperado in ("Soja T3", "Conferência do técnico", "nematoides", "ovos", "diferença de +2", "b.jpg"):
                self.assertIn(esperado, texto)


class TestQuadrante(unittest.TestCase):

    def test_costura_recupera_posicoes_e_remove_repetidos(self):
        import cv2
        import numpy as np
        from quadrante import montar_quadrante

        rng = np.random.default_rng(1)
        lamina = np.full((1400, 2000, 3), 200, np.uint8)
        for _ in range(900):
            centro = (int(rng.integers(0, 2000)), int(rng.integers(0, 1400)))
            cor = tuple(int(c) for c in rng.integers(40, 180, 3))
            cv2.circle(lamina, centro, int(rng.integers(3, 18)), cor, -1)
        lamina = cv2.GaussianBlur(lamina, (3, 3), 0)

        largura, altura, passo_x, passo_y = 800, 700, 600, 500
        with tempfile.TemporaryDirectory() as tmp:
            fotos, verdade = [], {}
            for linha in range(2):
                for coluna in range(3):
                    x, y = coluna * passo_x, linha * passo_y
                    nome = f"q_{linha}{coluna}.jpg"
                    cv2.imwrite(str(Path(tmp) / nome), lamina[y:y + altura, x:x + largura])
                    verdade[nome] = (x, y)
                    fotos.append({"caminho": Path(tmp) / nome, "nome": nome, "deteccoes": []})

            fotos[0]["deteccoes"] = [
                {"classe": "J2", "confianca": 0.9, "caixa": [650, 300, 720, 330]},
                {"classe": "ovo", "confianca": 0.8, "caixa": [100, 100, 160, 140]},
            ]
            fotos[1]["deteccoes"] = [{"classe": "J2", "confianca": 0.7, "caixa": [52, 302, 120, 331]}]

            destino = Path(tmp) / "quadrante.jpg"
            r = montar_quadrante(fotos, ["J2", "ovo"], destino)

            self.assertEqual(r["fotos_encaixadas"], 6)
            self.assertEqual(r["soma_das_fotos"], 3)
            self.assertEqual(r["contagem_detectada"], 2)
            self.assertEqual(r["contagem_por_classe"], {"J2": 1, "ovo": 1})
            for nome, (x, y) in verdade.items():
                px, py = r["posicoes"][nome]
                self.assertAlmostEqual(px, x, delta=3, msg=nome)
                self.assertAlmostEqual(py, y, delta=3, msg=nome)
            self.assertTrue(destino.exists())

    def test_foto_sem_sobreposicao_fica_fora_do_quadrante(self):
        import cv2
        import numpy as np
        from quadrante import montar_quadrante

        rng = np.random.default_rng(2)
        with tempfile.TemporaryDirectory() as tmp:
            fotos = []
            for i in range(2):
                img = rng.integers(0, 255, (300, 400, 3), dtype=np.uint8)
                caminho = Path(tmp) / f"solta_{i}.jpg"
                cv2.imwrite(str(caminho), img)
                fotos.append({"caminho": caminho, "nome": caminho.name, "deteccoes": []})
            r = montar_quadrante(fotos, ["J2"], Path(tmp) / "q.jpg")
            self.assertEqual(r["fotos_encaixadas"], 1)
            self.assertEqual(len(r["fotos_fora_do_quadrante"]), 1)


@unittest.skipUnless(os.getenv("FEKSA_MODELO_TESTE"), "defina FEKSA_MODELO_TESTE=<caminho .pt> para testar a IA real")
class TestIAReal(unittest.TestCase):
    def test_foto_e_video_com_modelo_real(self):
        import cv2
        import ultralytics
        from contagem import analisar_imagem, analisar_video, carregar_modelo

        modelo = carregar_modelo(os.environ["FEKSA_MODELO_TESTE"])
        foto = Path(ultralytics.__file__).parent / "assets" / "bus.jpg"
        with tempfile.TemporaryDirectory() as tmp:
            marcada = Path(tmp) / "marcada.jpg"
            r = analisar_imagem(modelo, foto, 0.35, "cpu", salvar_marcada=marcada)
            self.assertGreater(r["contagem_detectada"], 0)
            self.assertEqual(sum(r["contagem_por_classe"].values()), r["contagem_detectada"])
            self.assertTrue(marcada.exists())

            img = cv2.imread(str(foto))
            h, w = img.shape[:2]
            video = Path(tmp) / "v.mp4"
            out = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), 10, (w, h))
            for i in range(30):
                m = cv2.warpAffine(img, __import__("numpy").float32([[1, 0, i * 2], [0, 1, 0]]), (w, h))
                out.write(m)
            out.release()
            rv = analisar_video(modelo, video, 0.35, "cpu", salvar_quadro=Path(tmp) / "q.jpg")
            self.assertEqual(rv["frames_analisados"], 30)
            self.assertLessEqual(rv["contagem_detectada"], rv["maximo_em_um_quadro"] + 2)
            self.assertGreater(rv["contagem_detectada"], 0)


if __name__ == "__main__":
    unittest.main()
