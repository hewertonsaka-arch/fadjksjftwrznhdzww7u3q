import io
import unittest
from datetime import time

import visit_detail_analyzer as vda


class NamedBytesIO(io.BytesIO):
    def __init__(self, data: bytes, name: str):
        super().__init__(data)
        self.name = name


SAMPLE_CSV = """ID_VISITA|COD_CLIENTE|Status Visita|Gestor Atualizado|Nome Vendedor|Hora_Inicio_Tarefa|Hora_Final_Tarefa|Tempo em Visita
C036889_03/12/2026_518|C036889|VISITA REALIZADA|CAMPINAS VAGA|ALVARO SILVA|12/3/2026 9:10:00 AM|12/3/2026 9:25:00 AM|0 hora(s) e 15 minuto(s)
C036765_03/12/2026_518|C036765|NAO REALIZADA|CAMPINAS VAGA|ALVARO SILVA|||
C036766_03/12/2026_518|C036766|NÃO REALIZADA|CAMPINAS VAGA|ALVARO SILVA|||
C036767_03/12/2026_518|C036767|NAO REALIZADA|CAMPINAS VAGA|ALVARO SILVA|||
C031709_03/12/2026_518|C031709|VISITA REALIZADA|CAMPINAS VAGA|BRUNO SOUZA|12/3/2026 8:30:00 AM|12/3/2026 8:34:00 AM|0 hora(s) e 4 minuto(s)
C029112_03/12/2026_518|C029112|VISITA REALIZADA|CAMPINAS VAGA|BRUNO SOUZA|12/3/2026 8:40:00 AM|12/3/2026 11:00:00 AM|2 hora(s) e 20 minuto(s)
C038779_03/12/2026_518|C038779|VISITA REALIZADA|SEBASTIAO DOS SANTOS|FABIO LIMA|12/3/2026 8:15:00 AM|12/3/2026 1:07:00 PM|4 hora(s) e 52 minuto(s)
C038780_03/12/2026_518|C038780|VISITA REALIZADA|SEBASTIAO DOS SANTOS|FABIO LIMA|12/3/2026 4:16:00 PM|12/3/2026 5:24:00 PM|1 hora(s) e 8 minuto(s)
C038781_03/12/2026_518|C038781|VISITA REALIZADA|SEBASTIAO DOS SANTOS|FABIO LIMA|12/4/2026 8:10:00 AM|12/4/2026 8:30:00 AM|0 hora(s) e 20 minuto(s)
C030198_03/12/2026_518|C030198|VISITA REALIZADA|SEBASTIAO DOS SANTOS|WELLINGTON COSTA|12/3/2026 8:00:00 AM|12/3/2026 1:00:00 PM|5 hora(s) e 0 minuto(s)
C030199_03/12/2026_518|C030199|NAO REALIZADA|SEBASTIAO DOS SANTOS|WELLINGTON COSTA|||
""".encode("utf-8")


class TestVisitDetailAnalyzer(unittest.TestCase):
    def test_load_and_analyze_rules(self):
        buf = NamedBytesIO(SAMPLE_CSV, "visitas_detalhe.csv")
        df = vda.load_visitas_detalhe(buf)
        self.assertEqual(len(df), 11)

        res = vda.analisar_visitas_detalhe(
            df,
            min_visita_min=7,
            max_visita_min=120,
            max_intervalo_min=30,
            hora_inicio_esperada=time(8, 30),
            hora_fim_esperada=time(17, 0),
        )
        self.assertEqual(res.total_vendedores, 4)

        by_name = {v.primeiro_nome: v for v in res.vendedores}

        # ALVARO: iniciou 09:10 (> 08:30) e deixou 3 clientes sem atendimento
        alvaro = by_name["ALVARO"]
        self.assertTrue(alvaro.iniciou_fora_horario)
        self.assertEqual(alvaro.total_nao_realizadas, 3)
        self.assertEqual(alvaro.clientes_nao_visitados, ["C036765", "C036766", "C036767"])
        msg_alvaro = vda.gerar_mensagem_vendedor(alvaro)
        self.assertIn("ALVARO - Iniciou os atendimentos fora do horário inicial (09h10), deixando 3 clientes sem atendimento.", msg_alvaro)

        # BRUNO: 1 visita < 7min (4min) e 1 visita > 120min (140min)
        bruno = by_name["BRUNO"]
        self.assertEqual(len(bruno.visitas_abaixo_min), 1)
        self.assertEqual(bruno.visitas_abaixo_min[0].cod_cliente, "C031709")
        self.assertEqual(len(bruno.visitas_acima_max), 1)
        self.assertEqual(bruno.visitas_acima_max[0].cod_cliente, "C029112")
        msg_bruno = vda.gerar_mensagem_vendedor(bruno)
        self.assertIn("tempo de permanência abaixo do esperado", msg_bruno)
        self.assertIn("tempo de permanência acima do máximo esperado", msg_bruno)

        # FABIO: intervalo 13h07 -> 16h16 (3h09min) no mesmo dia 12/03, SEM falso intervalo entre 12/03 e 12/04
        fabio = by_name["FABIO"]
        self.assertEqual(len(fabio.intervalos_acima_max), 1)
        iv = fabio.intervalos_acima_max[0]
        self.assertEqual(vda.formatar_hora_br(iv.inicio), "13h07")
        self.assertEqual(vda.formatar_hora_br(iv.fim), "16h16")
        self.assertEqual(vda.formatar_duracao_br(iv.duracao_min), "3h09min")
        msg_fabio = vda.gerar_mensagem_vendedor(fabio)
        self.assertTrue(msg_fabio.startswith("FABIO - "))
        self.assertIn("Intervalo entre visitas: das 13h07 às 16h16 — 3h09min.", msg_fabio)

        # WELLINGTON: finalizou 13h (< 17h) e deixou 1 cliente sem atendimento
        wellington = by_name["WELLINGTON"]
        self.assertTrue(wellington.finalizou_antes_horario)
        self.assertEqual(wellington.total_nao_realizadas, 1)
        msg_wellington = vda.gerar_mensagem_vendedor(wellington, incluir_tempo_total=True)
        self.assertIn("Finalizou as visitas 13h deixando 1 cliente sem atendimento.", msg_wellington)
        self.assertIn("Tempo em atendimento: 5h", msg_wellington)

    def test_gestor_filter(self):
        buf = NamedBytesIO(SAMPLE_CSV, "visitas_detalhe.csv")
        df = vda.load_visitas_detalhe(buf)
        res = vda.analisar_visitas_detalhe(df, gestor="CAMPINAS VAGA")
        self.assertEqual(res.total_vendedores, 2)
        nomes = sorted(v.primeiro_nome for v in res.vendedores)
        self.assertEqual(nomes, ["ALVARO", "BRUNO"])


if __name__ == "__main__":
    unittest.main()
