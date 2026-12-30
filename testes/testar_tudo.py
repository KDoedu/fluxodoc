"""Abre todas as telas com o banco de exemplo e com o sistema vazio. Uso: python testes/testar_tudo.py"""
import os
import shutil
import sqlite3
import sys
import tempfile

from streamlit.testing.v1 import AppTest

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def abrir(com_exemplo):
    pasta = tempfile.mkdtemp()
    for nome in ("app.py", "imagens_pecas.zip", "modelos_3d.zip"):
        shutil.copy(os.path.join(RAIZ, nome), pasta)
    if com_exemplo:
        shutil.copy(os.path.join(RAIZ, "banco_exemplo.db"), os.path.join(pasta, "controle_pro.db"))
    return AppTest.from_file(os.path.join(pasta, "app.py"), default_timeout=120).run(), pasta


def conferir(tela, onde):
    if tela.exception:
        sys.exit(f"ERRO em {onde}: {tela.exception[0].message}")
    print("ok  ", onde)


def telas(tela, nome):
    opcoes = list(tela.sidebar.radio[0].options)
    assert len(opcoes) == 8, opcoes
    for opcao in opcoes:
        pagina = opcao.split(": ")[-1]
        tela.sidebar.radio[0].set_value(pagina).run()
        conferir(tela, f"{nome}: {pagina}")


tela, _ = abrir(True)
conferir(tela, "tela de entrada")
tela.text_input[0].input("demo")
tela.text_input[1].input("demo123")
tela.button[0].click().run()
assert tela.session_state["user"]["nome"] == "Demonstração", "o login de exemplo não entrou"
telas(tela, "exemplo")

tela, pasta = abrir(False)
conferir(tela, "primeiro acesso")
for campo, valor in zip(tela.text_input, ["Teste", "teste", "abc12345", "abc12345"]):
    campo.input(valor)
tela.button[0].click().run()
conferir(tela, "criar administrador")
con = sqlite3.connect(os.path.join(pasta, "controle_pro.db"))
assert con.execute("select count(*) from usuarios").fetchone()[0] == 1, "não criou o administrador"
con.close()
tela.session_state["user"] = {"usuario": "teste", "nome": "Teste", "perfil": "Administrador"}
tela.run()
telas(tela, "vazio")
print("TUDO CERTO")
