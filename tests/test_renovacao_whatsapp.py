"""Testes de renovação, planilha atualizada e WhatsApp."""
import tempfile
import unittest
import zipfile
from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook

from vencimentos.core import Situacao, analisar, ler_planilha
from vencimentos.planilha_xlsx import gravar_planilha_atualizada
from vencimentos.renovacoes import (ArmazemRenovacoes, Renovacao, aplicar, somar_meses,
                                    sugerir_vencimento)
from vencimentos.whatsapp import (formatar_telefone, link_whatsapp, montar_mensagem,
                                  normalizar_telefone)

HOJE = date(2026, 11, 28)


def _planilha(caminho: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "TOYOTA"
    ws.append(["M", "PLACA", "MOTORISTAS", "CPF", "CONTATO", "EMPRESA", "PROPRIETÁRIO",
               "CONTATO", "ASO", "CRLV", "DIAS P/ VENCER"])
    ws.append(["1°", "ABC1D23", "JOÃO DA SILVA", "1", "19 99740-1425", "X", "Maria Dona",
               "11 99989-4357", datetime(2026, 11, 20), "31/11/2026", "=I2-TODAY()"])
    ws.append(["2°", None, "PEDRO SOUZA", "2", "(11) 98185-2313", "X", None, None,
               datetime(2027, 6, 1), "31/11/2026", "=I3-TODAY()"])
    ws.merge_cells("B2:B3")
    ws.merge_cells("G2:G3")
    ws.merge_cells("H2:H3")
    ws["I2"].number_format = "DD/MM/YYYY"
    ws["I3"].number_format = "DD/MM/YYYY"
    wb.save(caminho)


class TestWhatsApp(unittest.TestCase):
    def test_telefones(self):
        self.assertEqual(normalizar_telefone("19 99740-1425"), "5519997401425")
        self.assertEqual(normalizar_telefone("(11) 98185-2313"), "5511981852313")
        self.assertEqual(normalizar_telefone("19989338147"), "5519989338147")
        self.assertEqual(normalizar_telefone("19 3333-4444"), "551933334444")
        self.assertEqual(normalizar_telefone("+55 19 99740-1425"), "5519997401425")
        self.assertEqual(normalizar_telefone("19 99999-0000 / 19 98888-1111"), "5519999990000")
        for ruim in ("", "99740-1425", "Joao", None):
            self.assertIsNone(normalizar_telefone(ruim))
        self.assertEqual(formatar_telefone("5519997401425"), "(19) 99740-1425")

    def test_mensagem_e_link(self):
        reg = ler_planilha(self.arquivo).registros[0]
        alerta = analisar([reg], HOJE)[0]
        msg = montar_mensagem(alerta.pendencias, reg.nome, reg.placa, reg.nome)
        self.assertIn("Olá, João!", msg)
        self.assertIn("ASO: vencido desde 20/11/2026", msg)
        self.assertIn("CRLV: vence em 2 dias (30/11/2026)", msg)
        amanha = montar_mensagem(analisar([reg], date(2026, 11, 29))[0].pendencias, reg.nome)
        self.assertIn("CRLV: vence amanhã (30/11/2026)", amanha)
        msg_dono = montar_mensagem(alerta.pendencias, reg.nome, reg.placa, reg.proprietario,
                                   para_proprietario=True)
        self.assertIn("Olá, Maria!", msg_dono)
        self.assertIn("motorista João da Silva (placa ABC1D23)", msg_dono)
        self.assertTrue(link_whatsapp("5519997401425", "a b").endswith("?text=a%20b"))

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.arquivo = Path(cls.tmp.name) / "base.xlsx"
        _planilha(cls.arquivo)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()


class TestRenovacao(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self.tmp.name)
        self.arquivo = self.pasta / "base.xlsx"
        _planilha(self.arquivo)
        self.leitura = ler_planilha(self.arquivo)

    def tearDown(self):
        self.tmp.cleanup()

    def _ren(self, reg, chave, novo):
        return Renovacao(reg.operacao, reg.linha, reg.celulas[chave], chave, reg.nome,
                         reg.placa, reg.originais.get(chave, ""), novo, HOJE)

    def test_contatos_e_celulas(self):
        joao, pedro = self.leitura.registros
        self.assertEqual(joao.contato, "19 99740-1425")
        self.assertEqual(joao.contato_proprietario, "11 99989-4357")
        self.assertEqual(pedro.contato_proprietario, "11 99989-4357")  # célula mesclada
        self.assertEqual(joao.celulas["aso"], "I2")
        self.assertEqual(joao.cpf, "1")
        self.assertEqual(joao.originais["crlv"], "31/11/2026")

    def test_sugestoes(self):
        self.assertEqual(somar_meses(date(2024, 1, 31), 1), date(2024, 2, 29))
        self.assertEqual(sugerir_vencimento("toxicologico", date(2026, 11, 28)),
                         date(2029, 5, 28))
        self.assertEqual(sugerir_vencimento("crono", date(2026, 11, 28)), date(2028, 11, 28))

    def test_aplicar_tira_do_alerta(self):
        joao = self.leitura.registros[0]
        ren = self._ren(joao, "aso", date(2027, 11, 28))
        pend, concl, perd = aplicar(self.leitura.registros, [ren])
        self.assertEqual((len(pend), len(concl), len(perd)), (1, 0, 0))
        docs = [p.documento for a in analisar(self.leitura.registros, HOJE) for p in a.pendencias
                if a.registro is joao]
        self.assertNotIn("ASO", docs)

    def test_linha_que_mudou_de_lugar_e_reencontrada(self):
        pedro = self.leitura.registros[1]
        ren = self._ren(pedro, "aso", date(2028, 1, 1))
        ren.linha, ren.celula = 99, "I99"
        pend, _, perd = aplicar(self.leitura.registros, [ren])
        self.assertEqual((len(pend), len(perd)), (1, 0))
        self.assertEqual((ren.linha, ren.celula), (3, "I3"))

    def test_planilha_atualizada_e_encerramento(self):
        joao, pedro = self.leitura.registros
        rens = [self._ren(joao, "aso", date(2027, 11, 28)),
                self._ren(joao, "crlv", date(2027, 11, 30)),
                self._ren(pedro, "crlv", date(2027, 11, 30))]
        destino = self.pasta / "atualizada.xlsx"
        self.assertEqual(gravar_planilha_atualizada(self.arquivo, destino, rens), (3, 0))

        antes, depois = load_workbook(self.arquivo)["TOYOTA"], load_workbook(destino)["TOYOTA"]
        diferentes = {c.coordinate for row in antes.iter_rows() for c in row
                      if c.value != depois[c.coordinate].value}
        self.assertEqual(diferentes, {"I2", "J2", "J3"})
        self.assertEqual(depois["I2"].value, datetime(2027, 11, 28))
        self.assertEqual(depois["J2"].value, datetime(2027, 11, 30))  # era texto
        self.assertTrue(depois["J2"].is_date)
        self.assertEqual(depois["K2"].value, "=I2-TODAY()")             # fórmula intacta
        self.assertIn("B2:B3", {str(r) for r in depois.merged_cells.ranges})

        za, zb = zipfile.ZipFile(self.arquivo), zipfile.ZipFile(destino)
        self.assertEqual(za.namelist(), zb.namelist())
        mudaram = [n for n in za.namelist() if za.read(n) != zb.read(n)]
        self.assertEqual(mudaram, ["xl/worksheets/sheet1.xml"])

        # Abrindo a planilha atualizada, as renovações viram "concluídas".
        nova = ler_planilha(destino)
        pend, concl, _ = aplicar(nova.registros, [Renovacao.de_dict(r.para_dict()) for r in rens])
        self.assertEqual((len(pend), len(concl)), (0, 3))
        self.assertFalse([a for a in analisar(nova.registros, HOJE)
                          if a.pior.situacao is Situacao.VENCIDO and a.registro.nome == "JOÃO DA SILVA"])

    def test_armazem(self):
        arm = ArmazemRenovacoes(self.pasta / "r.json")
        ren = self._ren(self.leitura.registros[0], "aso", date(2027, 11, 28))
        arm.salvar(self.arquivo, [ren])
        lidas = ArmazemRenovacoes(self.pasta / "r.json").listar(self.arquivo)
        self.assertEqual(lidas, [ren])
        arm.salvar(self.arquivo, [])
        self.assertEqual(ArmazemRenovacoes(self.pasta / "r.json").listar(self.arquivo), [])



class TestNotas(unittest.TestCase):
    def setUp(self):
        from openpyxl.comments import Comment
        self.tmp = tempfile.TemporaryDirectory()
        self.pasta = Path(self.tmp.name)
        self.arquivo = self.pasta / "base.xlsx"
        _planilha(self.arquivo)
        # Segunda aba já com uma nota feita no Excel, como na planilha real.
        wb = load_workbook(self.arquivo)
        ws = wb.create_sheet("VALEO")
        ws.append(["PLACA", "MOTORISTAS", "CPF", "ASO"])
        ws.append(["XYZ9K87", "ANA LIMA", "123.456.789-00", datetime(2026, 11, 1)])
        ws["D2"].comment = Comment("Rayna:\navisado dia 11/11", "Rayna")
        wb.save(self.arquivo)

    def tearDown(self):
        self.tmp.cleanup()

    def test_armazem_de_notas_por_documento(self):
        from vencimentos.notas import ArmazemNotas
        reg = ler_planilha(self.arquivo).registros[0]
        arm = ArmazemNotas(self.pasta / "n.json")
        arm.definir(reg, "toxicologico", "  vai renovar semana que vem ")
        arm.definir(reg, "crlv", "pago, aguardando Detran")
        outra = ArmazemNotas(self.pasta / "n.json")
        self.assertEqual(outra.obter(reg, "toxicologico").texto, "vai renovar semana que vem")
        self.assertEqual(outra.obter(reg, "crlv").texto, "pago, aguardando Detran")
        self.assertIsNone(outra.obter(reg, "aso"))           # cada documento tem a sua
        self.assertEqual(set(outra.do_registro(reg)), {"toxicologico", "crlv"})
        reg.linha = 50                       # a linha mudou de lugar: a nota continua
        self.assertIsNotNone(outra.obter(reg, "crlv"))
        outra.definir(reg, "crlv", "")
        self.assertIsNone(ArmazemNotas(self.pasta / "n.json").obter(reg, "crlv"))

    def test_formato_antigo_e_ignorado(self):
        from vencimentos.notas import ArmazemNotas
        arquivo = self.pasta / "antigo.json"
        arquivo.write_text('{"TOYOTA|joao|ABC": {"texto": "x", "aba": "TOYOTA", '
                           '"nome": "JOAO", "placa": "ABC", "atualizado_em": "2026-11-30"}}',
                           encoding="utf-8")
        self.assertEqual(ArmazemNotas(arquivo).notas, {})

    def test_notas_viram_anotacoes_do_excel(self):
        destino = self.pasta / "com_notas.xlsx"
        notas = {("TOYOTA", "I2"): "vai renovar semana que vem",
                 ("TOYOTA", "J2"): "CRLV <pago> & aguardando",
                 ("VALEO", "D2"): "agendou para 05/12"}
        self.assertEqual(gravar_planilha_atualizada(self.arquivo, destino, [], notas), (0, 3))
        wb = load_workbook(destino)
        self.assertEqual(wb["TOYOTA"]["I2"].comment.text,
                         "Controle de Vencimentos:\nvai renovar semana que vem")
        self.assertIn("CRLV <pago> & aguardando", wb["TOYOTA"]["J2"].comment.text)
        valeo = wb["VALEO"]["D2"].comment.text
        self.assertTrue(valeo.startswith("Rayna:\navisado dia 11/11"))   # nota antiga mantida
        self.assertTrue(valeo.endswith("Controle de Vencimentos:\nagendou para 05/12"))
        self.assertEqual(wb["TOYOTA"]["K2"].value, "=I2-TODAY()")

        # Baixar de novo a partir da planilha já atualizada não duplica a nota.
        de_novo = self.pasta / "de_novo.xlsx"
        gravar_planilha_atualizada(destino, de_novo, [], {("VALEO", "D2"): "agendou para 05/12"})
        self.assertEqual(load_workbook(de_novo)["VALEO"]["D2"].comment.text.count("agendou"), 1)


if __name__ == "__main__":
    unittest.main()
