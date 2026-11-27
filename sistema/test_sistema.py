"""Testes automatizados do sistema de envio, análise e retenção de mídias."""

import asyncio
from datetime import datetime, timedelta
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

import cliente_laboratorio
import gerenciador_armazenamento
import servidor_feksa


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

            # Cria 300 mídias antigas (+300 JSONs) e 100 mídias recentes (+100 JSONs)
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
                # 1) Resposta de exemplo (analise_concluida = False) -> grava JSON/CSV e move para midias_com_erro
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

                # 2) Resposta confirmada (analise_concluida = True) com mesmo nome -> não sobrescreve JSON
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
                for p in (fotos, videos, resultados):
                    p.mkdir(parents=True, exist_ok=True)

                with (
                    patch.object(servidor_feksa, "PASTA_FOTOS_RECEBIDAS", fotos),
                    patch.object(servidor_feksa, "PASTA_VIDEOS_RECEBIDOS", videos),
                    patch.object(servidor_feksa, "PASTA_RESULTADOS", resultados),
                    patch.object(servidor_feksa, "API_KEY_ESPERADA", None),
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

        asyncio.run(executar())


if __name__ == "__main__":
    unittest.main()
