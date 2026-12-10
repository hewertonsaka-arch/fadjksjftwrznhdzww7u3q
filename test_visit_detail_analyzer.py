import io
import unittest
from datetime import date, time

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

        # ALVARO: iniciou 09:10 (> 08:30), encerrou 09:25 (< 17:00) e deixou 3 clientes sem atendimento
        alvaro = by_name["ALVARO"]
        self.assertTrue(alvaro.iniciou_fora_horario)
        self.assertTrue(alvaro.finalizou_antes_horario)
        self.assertEqual(alvaro.total_nao_realizadas, 3)
        self.assertEqual(alvaro.clientes_nao_visitados, ["C036765", "C036766", "C036767"])
        msg_alvaro = vda.gerar_mensagem_vendedor(alvaro)
        self.assertEqual(
            msg_alvaro,
            "ALVARO - Começou os atendimentos por volta das 09h10 e encerrou às 09h25, ficando 3 clientes sem atendimento.",
        )
        msg_alvaro_ini = vda.gerar_mensagem_vendedor(alvaro, incluir_horario_fim=False)
        self.assertEqual(
            msg_alvaro_ini,
            "ALVARO - Começou os atendimentos às 09h10 e ficaram 3 clientes sem visita.",
        )

        # BRUNO: 1 visita < 7min (4min) e 1 visita > 120min (140min) -> nenhuma dentro da faixa, tempo total = 0
        bruno = by_name["BRUNO"]
        self.assertEqual(len(bruno.visitas_abaixo_min), 1)
        self.assertEqual(bruno.visitas_abaixo_min[0].cod_cliente, "C031709")
        self.assertEqual(len(bruno.visitas_acima_max), 1)
        self.assertEqual(bruno.visitas_acima_max[0].cod_cliente, "C029112")
        self.assertEqual(bruno.tempo_total_atendimento_min, 0.0)
        msg_bruno = vda.gerar_mensagem_vendedor(bruno)
        self.assertEqual(
            msg_bruno,
            "BRUNO - Encerrou os atendimentos mais cedo (às 11h). Além disso, teve 1 visita com tempo mais curto e 1 visita com duração mais longa que o habitual.",
        )
        msg_bruno_dur = vda.gerar_mensagem_vendedor(bruno, incluir_horario_fim=False)
        self.assertEqual(
            msg_bruno_dur,
            "BRUNO - Teve 1 visita com tempo mais curto e 1 visita com duração mais longa que o habitual.",
        )

        # FABIO: intervalo 13h07 -> 16h16 (3h09min) no mesmo dia 12/03, SEM falso intervalo entre 12/03 e 12/04
        fabio = by_name["FABIO"]
        self.assertEqual(len(fabio.intervalos_acima_max), 1)
        iv = fabio.intervalos_acima_max[0]
        self.assertEqual(vda.formatar_hora_br(iv.inicio), "13h07")
        self.assertEqual(vda.formatar_hora_br(iv.fim), "16h16")
        self.assertEqual(vda.formatar_duracao_br(iv.duracao_min), "3h09min")
        msg_fabio = vda.gerar_mensagem_vendedor(fabio)
        self.assertTrue(msg_fabio.startswith("FABIO - "))
        self.assertIn("um intervalo maior entre visitas das 13h07 às 16h16 (3h09min)", msg_fabio)

        # Modo direto ainda disponível
        msg_fabio_direto = vda.gerar_mensagem_vendedor(fabio, tom="direto")
        self.assertIn("Intervalo entre visitas: das 13h07 às 16h16 — 3h09min.", msg_fabio_direto)

        # WELLINGTON: finalizou 13h (< 17h), 1 cliente sem atendimento e 1 visita de 5h (> 120min, excluída do tempo total)
        wellington = by_name["WELLINGTON"]
        self.assertTrue(wellington.finalizou_antes_horario)
        self.assertEqual(wellington.total_nao_realizadas, 1)
        self.assertEqual(wellington.tempo_total_atendimento_min, 0.0)
        msg_wellington = vda.gerar_mensagem_vendedor(wellington, incluir_tempo_total=True)
        self.assertIn("Encerrou a rota por volta das 13h, ficando 1 cliente sem atendimento.", msg_wellington)
        self.assertIn("Tempo total em atendimento: 0min.", msg_wellington)

    def test_tolerancia_horario(self):
        buf = NamedBytesIO(SAMPLE_CSV, "visitas_detalhe.csv")
        df = vda.load_visitas_detalhe(buf)
        res = vda.analisar_visitas_detalhe(
            df,
            hora_inicio_esperada=time(8, 30),
            hora_fim_esperada=time(17, 0),
            tolerancia_horario_min=45,
        )
        by_name = {v.primeiro_nome: v for v in res.vendedores}
        # ALVARO iniciou 09:10 -> com tolerância de 45min (até 09:15), não sinaliza atraso
        self.assertFalse(by_name["ALVARO"].iniciou_fora_horario)
        msg = vda.gerar_mensagem_vendedor(by_name["ALVARO"], incluir_horario_fim=False)
        self.assertEqual(msg, "ALVARO - Ficaram 3 clientes pendentes de atendimento.")

    def test_gestor_filter(self):
        buf = NamedBytesIO(SAMPLE_CSV, "visitas_detalhe.csv")
        df = vda.load_visitas_detalhe(buf)
        res = vda.analisar_visitas_detalhe(df, gestor="CAMPINAS VAGA")
        self.assertEqual(res.total_vendedores, 2)
        nomes = sorted(v.primeiro_nome for v in res.vendedores)
        self.assertEqual(nomes, ["ALVARO", "BRUNO"])

    def test_filtro_range_datas(self):
        buf = NamedBytesIO(SAMPLE_CSV, "visitas_detalhe.csv")
        df = vda.load_visitas_detalhe(buf)
        # Filtra apenas 04/12/2026 (somente FABIO tem visita nessa data)
        res = vda.analisar_visitas_detalhe(
            df,
            data_inicio=date(2026, 12, 4),
            data_fim=date(2026, 12, 4),
        )
        self.assertEqual(res.total_vendedores, 1)
        self.assertEqual(res.vendedores[0].primeiro_nome, "FABIO")
        self.assertEqual(res.total_visitas, 1)

    def test_gerar_excel_resumo_diario(self):
        import pandas as pd

        buf = NamedBytesIO(SAMPLE_CSV, "visitas_detalhe.csv")
        df = vda.load_visitas_detalhe(buf)
        xlsx_bytes = vda.gerar_excel_resumo_diario(df)
        df_excel = pd.read_excel(io.BytesIO(xlsx_bytes), sheet_name="Resumo Diário")

        self.assertEqual(
            list(df_excel.columns),
            ["Data", "Coordenador", "Vendedor", "Realizadas", "1º Início", "Último Fim", "Tempo em Atendimento"],
        )
        # FABIO tem 2 dias (03/12 e 04/12), os outros 3 têm 1 dia cada = 5 linhas
        self.assertEqual(len(df_excel), 5)
        self.assertEqual(sorted(df_excel["Coordenador"].unique().tolist()), ["CAMPINAS VAGA", "SEBASTIAO DOS SANTOS"])


if __name__ == "__main__":
    unittest.main()
