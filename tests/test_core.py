"""Testes do leitor e da análise.  Rodar:  python -m unittest discover tests"""
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook

from vencimentos.core import (SEG_MOTORISTA, SEG_VEICULO, Situacao, analisar,
                              ler_planilha, para_data)

HOJE = date(2026, 11, 27)


def _planilha(caminho: Path) -> None:
    """Imita a estrutura da base real: título, blocos, seções e cabeçalho repetido."""
    wb = Workbook()
    ws = wb.active
    ws.title = "OPERAÇÃO X"
    ws["B1"] = "OPERAÇÃO X"
    ws["B2"] = "ITU"
    ws["F2"] = "DOCUMENTOS MOTORISTA"
    ws["K2"] = "DOCUMENTOS VEÍCULO"
    cab = ["M", "PLACA", "MOTORISTAS", "CPF", None, "SEGURADORA NRISK", "ASO",
           "TOXICOLÓGICO", "CNH", None, "SEGURADORA", "CRLV", "OPACIDADE E RUÍDO", "CRONO"]
    ws.append(cab)
    ws.append(["1°", "ABC1D23", "JOÃO DA SILVA", "1", None, datetime(2026, 11, 20),
               datetime(2027, 5, 1), "-", datetime(2026, 11, 27), None,
               datetime(2027, 1, 1), "31/11/2026", "TERCEIRO", "09/09/208"])
    ws.append(["2°", None, "PEDRO SOUZA", "2", None, datetime(2027, 6, 1),
               datetime(2026, 12, 12), datetime(2026, 12, 13), datetime(2030, 1, 1), None,
               datetime(2027, 1, 1), "30/11/2026", None, None])
    ws.merge_cells("B4:B5")
    ws.append([])
    ws.append([None, "SOROCABA"])
    ws.append(cab)
    ws.append(["1°", "XYZ9K87", "MARIA TUDO EM DIA", "3", None, datetime(2028, 1, 1),
               datetime(2028, 1, 1), datetime(2028, 1, 1), datetime(2028, 1, 1), None,
               datetime(2028, 1, 1), datetime(2028, 1, 1), datetime(2028, 1, 1),
               datetime(2028, 1, 1)])
    outra = wb.create_sheet("VEÍCULOS FROTA")
    outra.append(["CAVALO", "CARRETA", "SEGURADORA", "CRLV", "CRONO"])
    outra.append(["RUN7H44", "CAVALO", datetime(2026, 11, 28), "31/06/2027", None])
    wb.create_sheet("RESUMO").append(["TOTAL", 10])
    wb.save(caminho)


class TestDatas(unittest.TestCase):
    def test_formatos(self):
        self.assertEqual(para_data(datetime(2026, 1, 2, 10, 0)), (date(2026, 1, 2), False))
        self.assertEqual(para_data("05/03/2027"), (date(2027, 3, 5), False))
        self.assertEqual(para_data("\t09/04/2027"), (date(2027, 4, 9), False))
        self.assertEqual(para_data("2027-03-05"), (date(2027, 3, 5), False))
        self.assertEqual(para_data(46000), (date(2025, 12, 9), False))
        self.assertEqual(para_data("10/2026"), (date(2026, 10, 31), False))

    def test_dia_inexistente_vira_fim_do_mes(self):
        self.assertEqual(para_data("31/09/2027"), (date(2027, 9, 30), True))
        self.assertEqual(para_data("30/02/2026"), (date(2026, 2, 28), True))

    def test_nao_datas(self):
        for v in (None, "", "-", "APTO", "TERCEIRO", "09/09/208", True, 2018, "?"):
            self.assertIsNone(para_data(v), v)


class TestPlanilha(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.arquivo = Path(cls.tmp.name) / "base.xlsx"
        _planilha(cls.arquivo)
        cls.leitura = ler_planilha(cls.arquivo)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_abas_e_secoes(self):
        regs = self.leitura.registros
        self.assertEqual(self.leitura.abas_ignoradas, ["RESUMO"])
        self.assertEqual([r.nome for r in regs[:3]],
                         ["JOÃO DA SILVA", "PEDRO SOUZA", "MARIA TUDO EM DIA"])
        self.assertEqual([r.secao for r in regs[:3]], ["ITU", "ITU", "SOROCABA"])

    def test_placa_mesclada_repete_para_segundo_motorista(self):
        self.assertEqual(self.leitura.registros[1].placa, "ABC1D23")

    def test_seguradora_ambigua_pelo_bloco(self):
        cab = self.leitura.cabecalhos[0]
        self.assertEqual(cab.titulos[SEG_MOTORISTA], "SEGURADORA NRISK")
        self.assertEqual(cab.titulos[SEG_VEICULO], "SEGURADORA")
        frota = [c for c in self.leitura.cabecalhos if c.aba == "VEÍCULOS FROTA"][0]
        self.assertIn(SEG_VEICULO, frota.titulos)

    def test_analise(self):
        alertas = {a.rotulo: a for a in analisar(self.leitura.registros, HOJE, 15)}
        self.assertNotIn("MARIA TUDO EM DIA", alertas)

        joao = {p.documento: p for p in alertas["JOÃO DA SILVA"].pendencias}
        self.assertEqual(joao["Seguradora do motorista"].situacao, Situacao.VENCIDO)
        self.assertEqual(joao["CNH"].situacao, Situacao.HOJE)
        self.assertEqual(joao["CRLV"].dias, 3)           # 31/11 -> 30/11
        self.assertTrue(joao["CRLV"].observacao)
        self.assertNotIn("ASO", joao)
        self.assertEqual(self.leitura.registros[0].ilegiveis, {"crono": "09/09/208"})

        pedro = {p.documento: p for p in alertas["PEDRO SOUZA"].pendencias}
        self.assertEqual(pedro["ASO"].dias, 15)          # limite incluído
        self.assertNotIn("Exame toxicológico", pedro)   # 16 dias: fora

        veiculo = alertas["Veículo RUN7H44"]
        self.assertEqual(veiculo.pior.documento, "Seguradora do veículo")
        self.assertEqual(veiculo.pior.situacao, Situacao.PROXIMO)

    def test_ordem_mais_urgente_primeiro(self):
        alertas = analisar(self.leitura.registros, HOJE, 15)
        dias = [a.pior.dias for a in alertas]
        self.assertEqual(dias, sorted(dias))


if __name__ == "__main__":
    unittest.main()
