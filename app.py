"""FluxoDoc - rotinas administrativas. Rodar: streamlit run app.py
Dados ficam em controle_pro.db e os arquivos das notas na pasta arquivos_notas (ao lado do app.py).
Uma cópia do banco é guardada por dia na pasta copias_seguranca.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import html
import os
import re
import sqlite3
import time
import unicodedata
import zipfile
import uuid
from contextlib import closing, contextmanager
from datetime import date, datetime, timedelta

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

LOGO_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
    '<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#60a5fa"/>'
    '<stop offset="1" stop-color="#1d4ed8"/></linearGradient></defs>'
    '<rect x="2" y="2" width="60" height="60" rx="14" fill="url(#g)" stroke="#fff" stroke-width="3"/>'
    '<path d="M20 12h17l10 10v27a3 3 0 0 1-3 3H20a3 3 0 0 1-3-3V15a3 3 0 0 1 3-3z" fill="#fff"/>'
    '<path d="M37 12v10h10z" fill="#bfdbfe"/>'
    '<path d="M22 27h13M22 34h10" stroke="#2563eb" stroke-width="3" stroke-linecap="round"/>'
    '<circle cx="42" cy="42" r="10" fill="#2563eb" stroke="#fff" stroke-width="2"/>'
    '<path d="M37 42l4 4 7-8" stroke="#fff" stroke-width="3" fill="none" stroke-linecap="round"/>'
    '</svg>'
)
st.set_page_config(page_title="FluxoDoc", page_icon=LOGO_SVG, layout="wide")

RAIZ = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(RAIZ, "controle_pro.db")
PASTA = os.path.join(RAIZ, "arquivos_notas")
PASTA_FOTOS = os.path.join(RAIZ, "fotos_materiais")
ARQ_IMAGENS = os.path.join(RAIZ, "imagens_pecas.zip")  # ilustrações de cada tipo de peça
ARQ_MODELOS = os.path.join(RAIZ, "modelos_3d.zip")  # modelos 3D e o visualizador (three.js), sem precisar de internet
PASTA_COPIAS = os.path.join(RAIZ, "copias_seguranca")
COPIAS_GUARDADAS = 30
VERSAO_BANCO = 2
# A opção de largura mudou de nome nas versões novas do Streamlit
LARGURA = ({"width": "stretch"} if tuple(int(p) for p in re.findall(r"\d+", st.__version__)[:2]) >= (1, 52)
           else {"use_container_width": True})
SLOGAN = "Tudo registrado. Nada perdido."
TIPOS_ARQUIVO = ["pdf", "png", "jpg", "jpeg"]
LIMITE_MB = 20
VALOR_MAX = 999_999_999.0
OUTRO_FORN = "Outro fornecedor"
MAX_ERROS_SENHA, PAUSA_SENHA = 5, 30

AZUL, VERDE, LARANJA, ROXO, VERMELHO, CINZA = "#3b82f6", "#10b981", "#f59e0b", "#8b5cf6", "#ef4444", "#94a3b8"
MESES = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]
CATEGORIAS = ["Materiais", "Serviços", "Logística", "Pessoal", "Outros"]
STATUS = ["Aguardando aprovação", "Aprovada", "Recusada", "Paga"]
COR_STATUS = dict(zip(STATUS, [LARANJA, VERDE, VERMELHO, AZUL]))
COLUNAS = ["id", "nf", "tipo", "fornecedor", "categoria", "emissao", "recebimento", "vencimento", "valor", "status"]
DATAS = ["emissao", "recebimento", "vencimento"]
FORNECEDORES = {
    "Alfa Materiais": "Materiais", "Beta Serviços": "Serviços", "Gama Logística": "Logística",
    "Delta Pessoal": "Pessoal", "Ômega Diversos": "Outros", "Sigma Insumos": "Materiais",
    "Kappa Transportes": "Logística", "Teta Consultoria": "Serviços",
}

ARQ_VAZIO = pd.DataFrame(columns=["id", "nf", "recebimento", "arquivo", "nota_id"])
USR_VAZIO = pd.DataFrame(columns=["usuario", "nome", "perfil", "salt", "hash"])
MOV_VAZIO = pd.DataFrame(columns=[
    "id", "data", "material", "movimento", "qtd", "custo_unitario", "pessoa",
    "os_setor", "obs", "registrado_por", "saldo_apos", "estornado",
    "custo_antes",
])
FOTOS_VAZIO = pd.DataFrame(columns=["id", "material", "arquivo"])
ALT_VAZIO = pd.DataFrame(columns=["id", "data", "usuario", "acao", "item", "detalhe"])
NOTAS_VAZIO = pd.DataFrame(columns=COLUNAS)
ROTULOS_NOTA = dict(zip(COLUNAS[1:], ["NF", "Tipo", "Fornecedor / cliente", "Categoria", "Emissão", "Recebimento",
                                      "Vencimento", "Valor", "Status"]))

# Catálogo de demonstração: saldos, mínimos e preços são fictícios (material;saldo;minimo;custo_medio)
CATALOGO = """\
Abraçadeira rosca sem fim 19-27 mm inox;130;60;3.25
Abraçadeira rosca sem fim 38-51 mm inox;34;40;4.60
Acoplamento elástico de dentes tamanho 97 completo;3;2;286.00
Adaptador hidráulico macho JIC 3/4"-16 x macho NPT 1/2";22;15;14.90
Anel elástico para eixo DIN 471 25 mm;140;50;0.65
Anel elástico para furo DIN 472 52 mm;80;30;1.45
Anel O-ring 2-110 nitrílica 70 Shore A;180;50;0.55
Anel O-ring 2-214 nitrílica 70 Shore A;96;50;0.98
Anel O-ring 2-222 Viton 75 Shore A;7;20;7.40
Arame MIG ER70S-6 1,0 mm (kg);90;45;17.60
Arco de serra ajustável 12";9;5;46.00
Arruela de pressão M10 zincada;720;300;0.13
Arruela lisa 1/2" zincada;130;200;0.28
Arruela lisa M10 zincada;900;300;0.11
Barra roscada 1/2" UNC x 1000 mm zincada;18;10;19.40
Barra roscada M12 x 1000 mm zincada;26;15;17.80
Bedame quadrado HSS 3/8" x 4";12;6;29.50
Borne de passagem 2,5 mm² para trilho DIN;180;100;3.75
Botão de emergência 22 mm cogumelo com trava 1 NF;3;4;46.70
Botão pulsador 22 mm verde 1 NA;14;8;28.90
Botina de segurança bico composite (par);13;12;128.00
Botina de segurança de elástico bico PVC (par);4;10;86.00
Broca HSS DIN 338 10,0 mm;17;10;23.60
Broca HSS DIN 338 6,0 mm;34;15;9.20
Bucha cônica de fixação 2012 furo 40 mm;7;4;49.80
Bucha de fixação H312;8;4;39.60
Cabo flexível 1,5 mm² 750 V preto (metro);450;200;1.85
Cabo flexível 16 mm² 750 V preto (metro);40;100;18.40
Cabo flexível 2,5 mm² 750 V azul (metro);620;300;2.90
Cabo PP 3 x 2,5 mm² 500 V (metro);160;100;11.70
Capacete de segurança com jugular;25;15;39.00
Chave fim de curso com roldana 1 NA + 1 NF;7;4;87.30
Chaveta paralela DIN 6885 8x7x40 mm;60;20;2.60
Chumbador mecânico tipo parabolt 1/2" x 4.1/4";17;40;5.70
Chumbador mecânico tipo parabolt 3/8" x 3.3/4";95;50;2.90
Cilindro pneumático ISO 15552 50 mm x curso 100 mm;4;3;398.00
Cilindro pneumático ISO 15552 80 mm x curso 200 mm;1;3;785.00
Cilindro pneumático ISO 6432 20 mm x curso 50 mm;5;4;132.00
Cinto de segurança tipo paraquedista;10;6;215.00
Conexão pneumática cotovelo macho 8 mm x 1/4" BSP;73;50;8.20
Conexão pneumática reta macho 6 mm x 1/8" BSP;140;60;5.40
Conexão pneumática reta macho 8 mm x 1/4" BSP;96;60;6.80
Conexão pneumática união tê 8 mm;41;30;11.50
Contator tripolar 25 A bobina 220 Vca;6;3;219.90
Contator tripolar 40 A bobina 24 Vcc;1;2;468.50
Contator tripolar 9 A bobina 220 Vca;8;4;118.40
Contrapino 3,2 x 40 mm aço zincado;350;100;0.18
Correia em V estreita SPB 2000;9;6;86.80
Correia em V perfil A-42;26;10;19.90
Correia em V perfil B-60;15;8;42.30
Correia em V perfil C-90;2;6;104.50
Correia sincronizada 8M passo 8 mm 1200-8M-30;5;3;148.00
Correia sincronizada HTD 5M 800-5M-15;3;4;62.40
Corrente de rolos ASA 40 passo 1/2" (metro);22;10;47.50
Corrente de rolos ASA 60 passo 3/4" (metro);4;10;96.20
Cotovelo 90° aço galvanizado 1" BSP;67;30;9.80
Desengripante spray 300 ml;38;24;13.80
Disco de corte aço 7" x 1,6 mm;70;40;8.40
Disco de corte inox 4.1/2" x 1,0 mm;210;100;3.80
Disco de desbaste 4.1/2" x 6,4 mm;32;50;9.70
Disco flap 4.1/2" grão 80;85;40;10.90
Disjuntor DIN monopolar 16 A curva C;32;15;12.80
Disjuntor DIN tripolar 32 A curva C;9;6;64.30
Disjuntor motor tripolar 6,3 a 10 A;2;3;248.60
Elemento elástico para acoplamento de dentes tamanho 67;2;6;22.80
Elemento elástico para acoplamento de dentes tamanho 97;11;6;34.50
Eletrodo E6013 2,50 mm (kg);60;25;27.40
Eletrodo E7018 3,25 mm (kg);18;30;31.90
Eletroduto de aço galvanizado 1" (barra 3 m);16;10;68.90
Eletroduto flexível metálico com capa de PVC 3/4" (metro);55;30;12.60
Emenda de corrente ASA 40;35;15;4.80
Emenda de corrente ASA 60;9;10;9.70
Engate rápido hidráulico agulha 1/2" NPT (par);7;12;118.00
Engate rápido pneumático fêmea 1/4" BSP;18;20;27.40
Engraxadeira 45° M8 x 1,0;35;40;1.90
Engraxadeira reta M6 x 1,0;120;50;1.20
Estopa branca para limpeza (kg);55;30;14.20
Filtro hidráulico de retorno rosqueável 10 micra 1" BSP;9;6;96.50
Fita isolante 19 mm x 20 m preta (rolo);38;24;8.30
Fita veda rosca PTFE 18 mm x 50 m;75;30;7.90
Flange sobreposto aço carbono ANSI 150 2";16;10;72.00
Flange sobreposto aço carbono ANSI 150 4";3;8;138.00
Fonte chaveada 24 Vcc 5 A trilho DIN;4;2;189.00
Fusível Diazed D II 25 A retardado;44;30;6.90
Fusível NH 00 100 A gG;18;9;27.40
Gaxeta de PTFE grafitado 3/8" (kg);4;2;228.00
Graxa de lítio NLGI 2 (kg);45;20;34.50
Inversor de frequência 2 cv 220 V;2;1;1385.00
Inversor de frequência 5 cv trifásico 380 V;1;1;2460.00
Jogo de chaves Allen 1,5 a 10 mm 9 peças (jogo);11;6;42.00
Jogo de chaves combinadas 6 a 22 mm 12 peças (jogo);5;3;189.00
Junta espiralada 2" 150# inox 304 com grafite;28;12;19.80
Junta espiralada 4" 150# inox 304 com grafite;3;8;36.50
Lâmina de serra manual bimetal 12" 24 dentes;48;30;9.80
Lâmpada LED bulbo 12 W E27 bivolt;48;20;7.60
Lâmpada LED tubular T8 18 W 120 cm;75;40;13.20
Lixa d'água grão 400 folha;95;50;2.40
Lixa ferro grão 100 folha;150;60;3.10
Luva aço carbono forjado 3000 lb 1/2" NPT;36;25;13.70
Luva de vaqueta (par);64;40;21.80
Luva nitrílica para proteção química (par);33;30;16.40
Macho manual HSS M10 x 1,5 jogo 3 peças (jogo);7;4;68.00
Macho manual HSS M8 x 1,25 jogo 3 peças (jogo);3;4;54.00
Mancal bipartido SNH 512;2;2;318.00
Mancal flange oval com rolamento UCFL204;10;4;36.20
Mancal flange quadrado com rolamento UCF207;6;4;74.30
Mancal pedestal com rolamento UCP205 eixo 25 mm;14;6;44.90
Mancal pedestal com rolamento UCP208 eixo 40 mm;7;4;89.70
Mangueira hidráulica SAE 100 R1AT 1/2" (metro);62;40;36.50
Mangueira hidráulica SAE 100 R1AT 1/4" (metro);85;50;24.80
Mangueira hidráulica SAE 100 R2AT 1/2" (metro);27;40;51.70
Mangueira hidráulica SAE 100 R2AT 3/4" (metro);33;20;78.40
Mangueira hidráulica SAE 100 R2AT 3/8" (metro);48;40;42.90
Manômetro com glicerina 100 mm 0-10 bar 1/2" NPT;3;4;142.00
Manômetro com glicerina 63 mm 0-250 bar 1/4" NPT;11;8;68.90
Motor trifásico 1 cv 4 polos 220/380 V;2;1;895.00
Motor trifásico 10 cv 4 polos 220/380 V;0;1;3980.00
Motor trifásico 3 cv 4 polos 220/380 V;1;1;1540.00
Niple duplo galvanizado 3/4" BSP;52;30;6.30
Óculos de segurança lente incolor;75;40;7.90
Óleo hidráulico ISO VG 46 (balde 20 L);8;4;365.00
Óleo hidráulico ISO VG 68 (balde 20 L);3;4;378.00
Óleo para redutor ISO VG 220 (balde 20 L);6;3;452.00
Óleo para redutor ISO VG 320 (balde 20 L);1;3;486.00
Pano industrial para limpeza (kg);26;40;11.50
Papelão hidráulico 1,6 mm folha 1500 x 1600 mm;7;4;245.00
Parafuso Allen cabeça cilíndrica 3/8" x 1.1/2" UNC;120;60;1.35
Parafuso Allen cabeça cilíndrica M10 x 35 classe 12.9;44;100;1.47
Parafuso Allen cabeça cilíndrica M6 x 20 classe 12.9;500;200;0.42
Parafuso Allen cabeça cilíndrica M8 x 30 classe 12.9;260;150;0.83
Parafuso sextavado 1/2" x 2" UNC grau 5;165;80;2.15
Parafuso sextavado M10 x 40 classe 8.8;310;150;0.92
Parafuso sextavado M12 x 50 classe 8.8;140;100;1.68
Parafuso sextavado M16 x 70 classe 8.8;58;50;4.35
Parafuso sextavado M8 x 25 classe 8.8;420;200;0.48
Polia em V perfil A 2 canais diâmetro 100 mm;4;2;68.90
Polia em V perfil B 3 canais diâmetro 150 mm;1;1;214.00
Porca sextavada 1/2" UNC zincada;210;150;0.55
Porca sextavada M10 classe 8;640;300;0.27
Porca sextavada M12 classe 8;380;200;0.46
Porca travante com inserto de nylon M10;175;100;0.62
Porca travante com inserto de nylon M12;62;80;0.94
Prensa-cabo de nylon PG 13,5;65;40;2.40
Prensa-cabo de nylon PG 21;22;30;4.85
Prisioneiro 5/8" x 100 mm ASTM A193 B7 com 2 porcas;48;32;13.60
Protetor auricular de inserção de silicone (par);180;100;2.60
Protetor auricular tipo concha;6;15;48.00
Purgador termodinâmico inox 1/2" NPT;5;6;268.00
Rebite de repuxo alumínio 4,0 x 12 mm (caixa 500);6;3;46.50
Rebite de repuxo alumínio 4,8 x 16 mm (caixa 500);2;3;72.90
Redução de corrente ASA 40;12;6;8.90
Relé de interface 24 Vcc 1 contato reversível com base;25;12;48.20
Relé térmico de sobrecarga 7 a 10 A;5;2;132.70
Respirador PFF2 com válvula;240;150;4.70
Retentor 25 x 40 x 7 mm nitrílico com mola;22;10;8.70
Retentor 35 x 52 x 7 mm nitrílico com mola;14;10;11.30
Retentor 45 x 62 x 8 mm nitrílico com mola;5;8;15.90
Roda dentada ASA 40 simples 18 dentes;6;3;52.00
Roda dentada ASA 60 simples 20 dentes;3;2;118.40
Rolamento autocompensador de esferas 1208 K;9;4;96.50
Rolamento autocompensador de rolos 22212 E;3;4;389.00
Rolamento autocompensador de rolos 22216 EK C3;3;2;642.50
Rolamento de inserção para mancal UC206;4;6;31.40
Rolamento de rolos cônicos 30205;12;6;36.70
Rolamento de rolos cônicos 30310;1;4;148.90
Rolamento de rolos cônicos 32208;8;6;79.30
Rolamento rígido de esferas 6204-2RS;24;10;14.80
Rolamento rígido de esferas 6205-2RS;32;12;18.50
Rolamento rígido de esferas 6206-ZZ;18;10;24.90
Rolamento rígido de esferas 6308-2RS;5;8;78.40
Rolamento rígido de esferas 6310-ZZ C3;7;4;132.60
Selo mecânico tipo 21 1.1/4" carvão x cerâmica;4;2;89.00
Sensor de temperatura PT100 3 fios haste inox 6 x 100 mm;7;4;112.50
Sensor fotoelétrico difuso M18 PNP 24 Vcc;6;4;164.20
Sensor indutivo M18 PNP NA 24 Vcc faceado;3;8;92.80
Silenciador pneumático de bronze 1/4" BSP;58;25;4.90
Sinaleiro LED 22 mm vermelho 220 Vca;27;15;14.60
Tê aço galvanizado 2" BSP;19;15;34.50
Temporizador eletrônico retardo na energização 24-240 V;4;2;96.50
Terminal ilhós isolado 1,5 mm² (pacote 100 un);11;5;13.90
Terminal olhal isolado 4 a 6 mm² M6 (pacote 100 un);3;5;42.50
Terminal prensável fêmea JIC 3/4"-16 para mangueira 1/2";54;30;19.60
Terminal prensável macho NPT 1/2" para mangueira 1/2";38;20;17.30
Termopar tipo J haste inox 6 x 100 mm;2;6;74.00
Tomada industrial de sobrepor 3P+T 32 A 380-415 V 6h;5;3;98.40
Trava rosca anaeróbico média resistência 50 g;9;12;38.40
Trena de aço 5 m;14;8;24.90
Trena de fibra 30 m;1;3;67.00
Tubo pneumático PU 12 mm (metro);34;80;8.90
Tubo pneumático PU 6 mm (metro);260;100;3.20
Tubo pneumático PU 8 mm (metro);180;100;4.60
Unidade de conservação FRL 1/2" BSP;6;4;345.00
Válvula borboleta wafer 4" disco inox sede EPDM;5;3;412.00
Válvula esfera inox tripartida 1" NPT;14;10;147.00
Válvula esfera inox tripartida 2" NPT;4;6;385.00
Válvula esfera latão 1/2" NPT passagem plena;45;20;32.60
Válvula gaveta bronze 1" NPT;12;8;94.00
Válvula retenção portinhola bronze 2" NPT;2;5;236.00
Válvula solenoide 2/2 vias NF latão 1/2" 220 Vca;8;5;164.00
Válvula solenoide pneumática 5/2 vias 1/4" 24 Vcc;7;6;189.00
"""

PAGINAS = [
    "Painel", "Lançar nota", "Notas fiscais", "Consultar fornecedor", "Arquivo de notas",
    "Estoque e pendências", "Movimentações",
]
PERMISSOES = {
    "Administrador": PAGINAS + ["Usuários"],
    "Manutenção": PAGINAS,
    "Almoxarifado": ["Painel", "Estoque e pendências", "Movimentações"],
    "Consulta": ["Painel", "Consultar fornecedor", "Arquivo de notas"],
}
ICONES = dict(zip(
    PAGINAS + ["Usuários"],
    ["dashboard", "note_add", "description", "storefront", "folder",
     "inventory_2", "output", "group"],
))

LOGO_B64 = base64.b64encode(LOGO_SVG.encode()).decode()

st.markdown("""<style>
.stAppDeployButton, [data-testid='stAppDeployButton'] {display:none !important;}
.block-container {padding-top: 4rem !important;}
[data-testid='stSidebar'] {background:#0b1324; border-right:1px solid rgba(148,163,184,.14);}
[data-testid='stSidebar'] * {color:#dbe4f5;}
[data-testid='stSidebar'] [role='radiogroup'] {gap:4px; width:100%;}
[data-testid='stSidebar'] [role='radiogroup'] label {width:100%; padding:9px 12px; margin:0; border-radius:10px;}
[data-testid='stSidebar'] [role='radiogroup'] label:hover {background:#162442;}
[data-testid='stSidebar'] [role='radiogroup'] label:has(input:checked) {background:#2563eb;}
[data-testid='stSidebar'] [role='radiogroup'] label:has(input:checked) * {color:#fff;}
[data-testid='stSidebar'] [role='radiogroup'] label > div:first-child,
[data-testid='stSidebar'] [role='radiogroup'] label > div:not(:has([data-testid='stMarkdownContainer'])) {display:none !important;}
[data-testid='stSidebar'] [data-testid='stRadioOption'] > div > div:first-child:not([data-testid]) {display:none !important;}
[data-testid='stSidebar'] [data-testid='stRadio'], [data-testid='stSidebar'] [data-testid='stRadio'] > div, [data-testid='stSidebar'] div:has(> [data-testid='stRadioOption']) {width:100%;}
[data-testid='stSidebar'] .stElementContainer:has([data-testid='stRadio']) {width:100% !important;}
.marca {display:flex; align-items:center; gap:16px; padding:16px 22px; margin-bottom:16px; border-radius:16px;
        background:linear-gradient(135deg,#0f2557,#2563eb); border:1px solid rgba(255,255,255,.12);}
.marca img {width:54px; height:54px;}
.marca-nome {font-size:1.85rem; font-weight:800; line-height:1.1; color:#fff;}
.marca-slogan {font-size:.95rem; color:rgba(255,255,255,.88);}
.marca-data {margin-left:auto; font-size:.9rem; color:rgba(255,255,255,.85);}
.marca-lat {display:flex; align-items:center; gap:10px; font-size:1.35rem; font-weight:800; margin-bottom:2px;}
.marca-lat img {width:34px; height:34px;}
.perfil {display:flex; gap:10px; align-items:center; border-top:1px solid rgba(148,163,184,.18); padding-top:14px; margin-top:12px;}
.avatar {width:38px; height:38px; border-radius:50%; background:#2563eb; color:#fff;
         display:flex; align-items:center; justify-content:center; font-weight:700;}
.ola {font-size:1.9rem; font-weight:800; line-height:1.15;}
.sub {opacity:.72; margin-bottom:10px; font-size:.92rem;}
.grade {display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:14px; margin-bottom:16px;}
.kpi, .quadro {background:rgba(15,23,42,.65); border:1px solid rgba(148,163,184,.18); border-radius:14px; padding:16px 18px;}
.kpi {border-top:3px solid var(--c);}
.kpi b {display:block; font-size:1.65rem; margin-top:4px;}
.kpi small, .quadro small {opacity:.75;}
.linha {display:flex; justify-content:space-between; align-items:center; gap:12px; padding:10px 0;
        border-bottom:1px solid rgba(148,163,184,.14);}
.linha:last-child {border-bottom:0;}
.mi {font-family:"Material Symbols Rounded"; font-weight:400; font-style:normal; font-size:1.25em; line-height:1; letter-spacing:normal; text-transform:none;
     white-space:nowrap; direction:ltr; font-feature-settings:"liga"; -webkit-font-smoothing:antialiased; vertical-align:-.22em; margin-right:.4em; user-select:none;}
.fc .mi {color:var(--c);} .sem .mi {font-size:3rem; margin:0; color:#64748b;}
.badge {padding:3px 10px; border-radius:999px; font-size:.76rem; font-weight:700; white-space:nowrap;}
button[kind="primary"] {background:#2563eb !important; border-color:#2563eb !important; color:#fff !important;}
button[kind="primary"]:hover {background:#1d4ed8 !important; border-color:#1d4ed8 !important;}
</style>""", unsafe_allow_html=True)

FD_CSS = """<style>
.fd-card {background:rgba(15,23,42,.72); border:1px solid rgba(148,163,184,.22); border-radius:16px;
          padding:18px 20px; margin-bottom:14px;}
.fd-card h3 {margin:0 0 2px 0; font-size:1.22rem; color:#f8fafc;}
.fd-leg {opacity:.72; font-size:.88rem; margin-bottom:12px;}
.fd-kpi {display:flex; gap:14px; align-items:flex-start;}
.fd-ico {width:46px; height:46px; border-radius:13px; display:flex; align-items:center;
         justify-content:center; font-size:1.35rem; flex:none;}
.fd-nome {font-weight:700; font-size:1rem; color:#e2e8f0;}
.fd-num {font-size:2.35rem; font-weight:800; line-height:1.08; color:#fff;}
.fd-nota {font-weight:600; font-size:.86rem; margin-top:4px;}
.fd-tab {width:100%; border-collapse:collapse; font-size:.92rem;}
.fd-tab th {text-align:left; padding:10px 10px; background:rgba(30,41,59,.85); font-weight:700;
            font-size:.76rem; text-transform:uppercase; letter-spacing:.05em; color:#cbd5e1;}
.fd-tab td {padding:10px 10px; border-bottom:1px solid rgba(148,163,184,.16); vertical-align:middle;}
.fd-tab .n {text-align:right; font-variant-numeric:tabular-nums;}
.fd-pill {display:inline-flex; align-items:center; gap:6px; padding:3px 11px; border-radius:999px;
          font-weight:700; font-size:.77rem; white-space:nowrap;}
.fd-pill::before {content:""; width:7px; height:7px; border-radius:50%; background:currentColor;}
.fd-bar {height:8px; border-radius:99px; background:rgba(148,163,184,.22); overflow:hidden; min-width:70px; flex:1;}
.fd-bar > div {height:100%; border-radius:99px;}
.fd-nivel {display:flex; align-items:center; gap:8px;}
.fd-pct {font-size:.8rem; opacity:.8; min-width:38px;}
.fd-pend {display:flex; align-items:center; gap:12px; padding:11px 13px; margin-bottom:9px; border-radius:13px;
          background:rgba(30,41,59,.55); border:1px solid rgba(148,163,184,.18);}
.fd-pend .t {flex:1;} .fd-pend .t b {display:block; color:#f8fafc;} .fd-pend .t small {font-weight:600;}
.fd-pend .q {min-width:36px; height:36px; border-radius:10px; display:flex; align-items:center;
             justify-content:center; font-weight:800;}
.fd-rodape {opacity:.72; font-size:.84rem; margin-top:10px;}
.fd-banner {border-radius:12px; padding:11px 16px; font-weight:700; margin:8px 0 14px 0;}
.fd-saldo {display:flex; gap:28px; flex-wrap:wrap; align-items:center;}
.fd-saldo .v {font-size:1.75rem; font-weight:800; line-height:1.1; color:#fff; display:block;}
.fd-saldo small {opacity:.75; display:block;}
.st-key-tipo_saida button, .st-key-tipo_entrada button {min-height:3.4rem; font-size:1.12rem; font-weight:800;}
.st-key-tipo_saida button[kind="primary"] {background:#2563eb !important; border-color:#2563eb !important; color:#fff !important;}
.st-key-tipo_entrada button[kind="primary"] {background:#16a34a !important; border-color:#16a34a !important; color:#fff !important;}
.st-key-mov_registrar_saida button[kind="primary"] {background:#2563eb !important; border-color:#2563eb !important; color:#fff !important;}
.st-key-mov_registrar_entrada button[kind="primary"] {background:#16a34a !important; border-color:#16a34a !important; color:#fff !important;}
.st-key-mov_registrar_saida button, .st-key-mov_registrar_entrada button {min-height:3.1rem; font-weight:800;}
</style>"""

COR_NIVEL = {"Crítico": "#ef4444", "Baixo": "#fb923c", "Quase no mínimo": "#facc15", "OK": "#10b981"}
NIVEIS = list(COR_NIVEL)
ICONE_CARTAO = {"Todos": "apps", "Crítico": "error", "Baixo": "trending_down", "Quase no mínimo": "notifications_active", "OK": "check_circle",
                "Vencidas": "event_busy", "A vencer": "event_upcoming", "Aprovar": "approval"}
FOLGA_AVISO = 0.25  # avisa quando o saldo está até 25% acima do mínimo, antes de faltar
DIAS_AVISO_NOTA = 7
CARDS_POR_VEZ = 24
# Imagem ilustrativa de cada tipo de peça: vale a primeira linha em que todas as palavras aparecem no nome
IMAGENS = [linha.split("=") for linha in """\
respirador=respirador
rolamento conico=rolamento_conico
rolamento autocompensador=rolamento_autocomp
rolamento insercao=rolamento_insercao
rolamento 2rs=rolamento_blindado
rolamento zz=rolamento_blindado
mancal bipartido=mancal_bipartido
mancal oval=mancal_flange2
mancal flange=mancal_flange4
mancal=mancal_pedestal
rolamento=rolamento_esferas
porca travante=porca_travante
prisioneiro=prisioneiro
parafuso allen=parafuso_allen
parafuso=parafuso_sext
porca=porca
arruela pressao=arruela_pressao
arruela=arruela_lisa
barra roscada=barra_roscada
chumbador=chumbador
abracadeira=abracadeira
contrapino=contrapino
rebite=rebite
ring viton=oring_viton
ring=oring
anel elastico furo=anel_furo
anel elastico=anel_eixo
retentor=retentor
gaxeta=gaxeta
junta espiralada=junta_espiralada
junta=papelao
papelao=papelao
veda rosca=veda_rosca
selo mecanico=selo_mecanico
trava rosca=trava_rosca
correia sincronizada=correia_dentada
correia dentada=correia_dentada
correa dentada=correia_dentada
correia=correia_v
correa=correia_v
polia=polia_v
emenda corrente=emenda_corrente
reducao corrente=reducao_corrente
corrente=corrente
roda dentada=roda_dentada
engrenagem=engrenagem_reta
elemento elastico=elemento_elastico
acoplamento=acoplamento
bucha conica=bucha_conica
bucha=bucha_fixacao
chaveta=chaveta
terminal ilhos=terminal_ilhos
terminal olhal=terminal_olhal
terminal femea=terminal_femea
terminal=terminal_macho
mangueira=mangueira_hidraulica
adaptador=niple
niple galvanizado=niple_galv
niple=niple
cotovelo galvanizado=cotovelo_galv
te galvanizado=te_galv
flange=flange
engate hidraulico=engate_hidraulico
engate=engate_pneumatico
conexao cotovelo=conexao_cotovelo
conexao te=conexao_te
conexao=conexao_reta
tubo pu=tubo_pu
valvula esfera inox=valvula_esfera_inox
valvula esfera=valvula_esfera_latao
valvula gaveta=valvula_gaveta
valvula retencao=valvula_retencao
valvula borboleta=valvula_borboleta
valvula pneumatica=valvula_pneumatica
valvula=valvula_solenoide
cilindro 6432=cilindro_mini
cilindro=cilindro_iso
conservacao=frl
silenciador=silenciador
manometro 250=manometro_250
manometro=manometro
filtro=filtro_hidraulico
purgador=purgador
disjuntor motor=disjuntor_motor
disjuntor tripolar=disjuntor_tri
disjuntor=disjuntor_mono
contator=contator
rele termico=rele_termico
rele=rele_interface
temporizador=temporizador
fonte=fonte24
inversor=inversor
borne=borne
botao emergencia=botao_emergencia
botao=botao_verde
sinaleiro=sinaleiro
fim de curso=fim_de_curso
sensor temperatura=termopar
termopar=termopar
sensor fotoeletrico=sensor_foto
sensor=sensor_indutivo
fusivel nh=fusivel_nh
fusivel=fusivel_diazed
cabo pp=cabo_pp
prensa cabo=prensa_cabo
cabo azul=cabo_azul
cabo=cabo_preto
eletroduto flexivel=eletroduto_flex
eletroduto=eletroduto
fita isolante=fita_isolante
motor=motor
tomada=tomada_industrial
lampada tubular=lampada_tubular
lampada=lampada_bulbo
oleo redutor=oleo_redutor
oleo=oleo_balde
graxa=graxa
desengripante=spray
engraxadeira=engraxadeira
estopa=estopa
pano=pano
eletrodo=eletrodo
arame=arame_mig
disco flap=disco_flap
disco desbaste=disco_desbaste
disco=disco_corte
lixa agua=lixa_dagua
lixa=lixa
broca=broca
macho=macho
bedame=bedame
arco serra=serra_arco
serra=serra_lamina
allen=jogo_allen
chaves=chaves_combinadas
trena fibra=trena_fibra
trena=trena_aco
luva aco=luva_aco
luva vaqueta=luva_vaqueta
luva=luva_nitrilica
capacete=capacete
oculos=oculos
protetor concha=protetor_concha
protetor=protetor_silicone
botina=botina
cinto=cinto
""".splitlines()]
CARD_CSS = """<style>
[class*="st-key-clk_"] {position:relative; height:100%;}
[class*="st-key-clk_"] div:has(> [data-testid="stButton"]), [class*="st-key-clk_"] [data-testid="stButton"] {position:absolute !important; inset:0; width:100% !important; height:100% !important; z-index:2; margin:0;}
[class*="st-key-clk_"] [data-testid="stButton"] div {height:100%; width:100%;}
[class*="st-key-clk_"] button {width:100% !important; height:100% !important; min-height:0; opacity:0; cursor:pointer;}
[class*="st-key-clk_"]:hover .fc, [class*="st-key-clk_"]:hover .pc {border-color:#60a5fa; transform:translateY(-2px);}
[class*="st-key-clk_"]:focus-within .fc, [class*="st-key-clk_"]:focus-within .pc {outline:2px solid #60a5fa; outline-offset:2px;}
.fc, .pc {transition:transform .12s, border-color .12s;}
.fc {background:rgba(15,23,42,.72); border:1px solid rgba(148,163,184,.22); border-left:5px solid var(--c); border-radius:14px; padding:12px 16px; min-height:98px;}
.fc.on {background:color-mix(in srgb, var(--c) 20%, #0f172a); border-color:var(--c);}
.fc .t {font-weight:700; color:#e2e8f0; display:flex; justify-content:space-between; gap:8px;}
.fc .t i {font-style:normal; font-weight:600; font-size:.78rem; color:var(--c); white-space:nowrap;}
.fc .n {font-size:2rem; font-weight:800; line-height:1.15; color:#fff;}
.fc small {color:#b6c2d4;}
.pc {background:rgba(15,23,42,.8); border:1px solid rgba(148,163,184,.22); border-radius:14px; overflow:hidden; display:flex; min-height:132px; margin-bottom:12px;}
.pc img, .pc .sem {width:136px; max-width:42%; flex:none; align-self:stretch; object-fit:cover; background:#d5dbe3;}
.pc .sem {display:flex; align-items:center; justify-content:center; font-size:2.4rem;}
.pc .c {padding:9px 12px; min-width:0; flex:1;}
.pc .nm {font-weight:700; color:#f1f5f9; font-size:.9rem; line-height:1.28; min-height:2.56em; overflow:hidden; display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical;}
.pc .sd {display:flex; flex-wrap:wrap; justify-content:space-between; align-items:baseline; margin:2px 0 4px; color:#b6c2d4; font-size:.82rem;}
.pc .sd b {font-size:1.2rem; color:#fff;}
.pc .av {font-size:.8rem; font-weight:700; margin-top:4px; line-height:1.3;}
[class*="st-key-clk_"] {container-type:inline-size;}
@container (max-width:250px) {.pc {display:block;} .pc img, .pc .sem {width:100%; max-width:none; height:130px; display:block;} .pc .sem {display:flex;} .pc .nm {height:2.56em;} .pc .av {min-height:2.6em;}}
.lst {background:rgba(15,23,42,.72); border:1px solid rgba(148,163,184,.22); border-radius:14px; padding:4px 18px;}
.sec {font-weight:700; color:#cbd5e1; margin:10px 0 4px;}
.ft.sem {display:flex; align-items:center; justify-content:center;}
.ft {width:min(100%,480px) !important; aspect-ratio:1; object-fit:cover !important; border-radius:14px; display:block; background:#dfe6ee;}
</style>"""
PEND_SEV = {
    "Nota vencendo hoje": ("#ef4444", "Urgente — agir hoje"),
    "Pagamento atrasado": ("#ef4444", "Urgente — já venceu"),
    "Notas aguardando aprovação": ("#f59e0b", "Atenção — aguardando você"),
    "Divergência entre NF e pedido": ("#f59e0b", "Atenção — conferir valores"),
    "Material recebido sem lançamento": ("#3b82f6", "Informativo — falta lançar"),
}
PESSOA_OUTRA = "Outra pessoa (digitar)"


def brl(v: float) -> str:
    return "R$ " + f"{float(v):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def conectar():
    con = sqlite3.connect(DB, timeout=30, isolation_level=None)
    con.execute("PRAGMA journal_mode=WAL;")
    return con


@contextmanager
def transacao():
    """Tudo o que for lido e gravado aqui dentro vale junto ou não vale nada.

    Dois usuários gravando ao mesmo tempo esperam a vez, então ninguém apaga o lançamento do outro.
    Não chame st.rerun() nem st.stop() dentro deste bloco: eles desfazem a gravação.
    """
    with closing(conectar()) as con:
        con.execute("BEGIN IMMEDIATE")
        try:
            yield con
        except BaseException:
            if con.in_transaction:
                con.execute("ROLLBACK")
            raise
        con.execute("COMMIT")


def existe(con, nome: str) -> bool:
    return con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nome,)).fetchone() is not None


def ler(con, nome: str, padrao: pd.DataFrame) -> pd.DataFrame:
    """Lê a tabela. Se ainda não existe, devolve o padrão. Se der erro de leitura, o erro aparece (nada é apagado)."""
    if not existe(con, nome):
        return padrao.copy()
    d = pd.read_sql(f'SELECT * FROM "{nome}"', con)
    for c in padrao.columns:
        if c not in d.columns:
            d[c] = None
    return d


def valor_sql(v):
    if v is None or (not isinstance(v, str) and pd.isna(v)):
        return None
    if isinstance(v, (pd.Timestamp, datetime)):
        return v.strftime("%Y-%m-%d") if (v.hour, v.minute, v.second) == (0, 0, 0) else v.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(v, date):
        return v.strftime("%Y-%m-%d")
    return v.item() if hasattr(v, "item") else v


def gravar(con, nome: str, df: pd.DataFrame):
    """Troca o conteúdo da tabela dentro de uma transacao()."""
    tipos = ["INTEGER" if pd.api.types.is_integer_dtype(t) else "REAL" if pd.api.types.is_float_dtype(t) else "TEXT"
             for t in df.dtypes]
    tipos = ["INTEGER" if c == "id" else t for c, t in zip(df.columns, tipos)]
    con.execute(f'DROP TABLE IF EXISTS "{nome}"')
    con.execute(f'CREATE TABLE "{nome}" (' + ", ".join(f'"{c}" {t}' for c, t in zip(df.columns, tipos)) + ")")
    linhas = [tuple(valor_sql(v) for v in linha) for linha in df.itertuples(index=False, name=None)]
    con.executemany(f'INSERT INTO "{nome}" VALUES (' + ", ".join("?" * len(df.columns)) + ")", linhas)


def novo_id(df: pd.DataFrame) -> int:
    ids = pd.to_numeric(df["id"], errors="coerce").dropna()
    return int(ids.max()) + 1 if len(ids) else 1


def acrescentar(df: pd.DataFrame, linha: dict) -> pd.DataFrame:
    """Devolve a tabela com mais uma linha (com id novo, se a tabela tiver id)."""
    if "id" in df.columns:
        linha = {**linha, "id": novo_id(df)}
    nova = pd.DataFrame([linha])
    return nova.reindex(columns=df.columns) if df.empty else pd.concat([df, nova], ignore_index=True)


ERROS_BANCO = (sqlite3.Error, pd.errors.DatabaseError)


def parar_por_banco(erro):
    """Sem os dados não dá para continuar: explica em português e para, sem mexer no arquivo."""
    print(f"[FluxoDoc] erro no banco: {erro!r}")
    if any(t in str(erro) for t in ("locked", "busy")):
        st.error("Outro programa está usando o arquivo de dados (controle_pro.db). Feche esse programa e atualize a página. "
                 "Nada foi perdido.")
    elif any(t in str(erro) for t in ("malformed", "not a database", "disk image")):
        st.error("O arquivo de dados (controle_pro.db) está com defeito. Eu não mexi nele. Feche o aplicativo e guarde em "
                 "outro lugar todos os arquivos que começam com controle_pro.db. Depois, copie o arquivo mais recente da pasta "
                 "copias_seguranca para a pasta do aplicativo com o nome controle_pro.db.")
    else:
        st.error("Não consegui abrir ou gravar o arquivo de dados (controle_pro.db). Nada foi alterado. Veja se há espaço no "
                 "disco e se a pasta do aplicativo aceita gravação, e atualize a página.")
    st.stop()


@contextmanager
def leitura():
    try:
        with closing(conectar()) as con:
            yield con
    except ERROS_BANCO as e:
        parar_por_banco(e)


def carregar(nome: str, padrao: pd.DataFrame) -> pd.DataFrame:
    with leitura() as con:
        return ler(con, nome, padrao)


def registrar_alteracao(con, acao: str, item: str, detalhe: str = ""):
    """Guarda quem mexeu no quê. Chame na mesma transacao() da mudança."""
    quem = st.session_state.get("user", {}).get("nome", "Sistema")
    alt = ler(con, "alteracoes", ALT_VAZIO)
    gravar(con, "alteracoes", acrescentar(alt, {
        "data": datetime.now().strftime("%Y-%m-%d %H:%M"), "usuario": quem,
        "acao": acao, "item": str(item), "detalhe": detalhe,
    }))


def para_data(s):
    """Converte texto em data aceitando formatos misturados. O que não for data vira vazio."""
    return pd.to_datetime(s, errors="coerce", format="mixed")


def copiar_banco(nome: str):
    os.makedirs(PASTA_COPIAS, exist_ok=True)
    destino = os.path.join(PASTA_COPIAS, nome)
    if os.path.exists(destino):
        return
    provisorio = f"{destino}.{uuid.uuid4().hex[:8]}.tmp"  # duas janelas podem copiar ao mesmo tempo
    try:
        with closing(conectar()) as con, closing(sqlite3.connect(provisorio)) as dest:
            con.backup(dest)
            if dest.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise sqlite3.DatabaseError("malformed")
        os.replace(provisorio, destino)
    except OSError:
        if not os.path.exists(destino):
            raise
    finally:
        if os.path.exists(provisorio):
            apagar_do_disco(PASTA_COPIAS, os.path.basename(provisorio))


def copia_diaria():
    if not os.path.exists(DB):
        return
    with closing(conectar()) as con:
        if not existe(con, "usuarios") or not con.execute("SELECT COUNT(*) FROM usuarios").fetchone()[0]:
            return  # app ainda sem uso: não há o que guardar
    copiar_banco(f"controle_pro_{date.today():%Y-%m-%d}.db")
    diarias = sorted(a for a in os.listdir(PASTA_COPIAS) if re.fullmatch(r"controle_pro_\d{4}-\d\d-\d\d\.db", a))
    for velha in diarias[:-COPIAS_GUARDADAS]:
        apagar_do_disco(PASTA_COPIAS, velha)


def migrar():
    """Atualiza bancos criados por versões antigas do app, sem perder nada."""
    with closing(conectar()) as con:
        if con.execute("PRAGMA user_version").fetchone()[0] >= VERSAO_BANCO:
            return
        antigo = existe(con, "usuarios")
    if antigo:
        copiar_banco(f"antes_da_versao_{VERSAO_BANCO}.db")
    with transacao() as con:
        if con.execute("PRAGMA user_version").fetchone()[0] >= VERSAO_BANCO:
            return
        for nome, padrao in (("notas", NOTAS_VAZIO), ("arquivos", ARQ_VAZIO),
                             ("movimentos", MOV_VAZIO), ("fotos", FOTOS_VAZIO)):
            if not existe(con, nome):
                continue
            d = ler(con, nome, padrao)
            d["id"] = range(1, len(d) + 1)
            d = d[list(padrao.columns) + [c for c in d.columns if c not in padrao.columns]]
            if nome == "notas":
                for c in DATAS:
                    d[c] = para_data(d[c])
            if nome == "movimentos":
                for c in ("pessoa", "os_setor", "obs", "registrado_por", "estornado"):
                    d[c] = d[c].fillna("")
            gravar(con, nome, d)
        if existe(con, "arquivos") and existe(con, "notas"):  # liga os anexos antigos à nota antes que surja outra com o mesmo número
            arqs = ler(con, "arquivos", ARQ_VAZIO)
            donos = arquivos_da_nota(arqs, ler(con, "notas", NOTAS_VAZIO))
            gravar(con, "arquivos", mudar(arqs, donos > 0, {"nota_id": donos[donos > 0]}))
        con.execute(f"PRAGMA user_version = {VERSAO_BANCO}")


def nome_seguro(prefixo: str, original: str) -> str:
    base_nome = os.path.basename(original or "arquivo")
    limpo = re.sub(r"[^\w.\-]", "_", f"{prefixo}_{base_nome}")
    inicio, ext = os.path.splitext(limpo)
    return inicio[:160 - len(ext)] + ext if len(ext) <= 10 else limpo[:160]


def gravar_no_disco(pasta: str, prefixo: str, arquivo) -> str:
    """Confere e grava o arquivo com um nome que nunca se repete. Devolve o nome."""
    if os.path.splitext(arquivo.name)[1].lower().lstrip(".") not in TIPOS_ARQUIVO:
        raise Aviso("Esse tipo de arquivo não é aceito. Use PDF, PNG ou JPG.")
    dados = arquivo.getvalue()
    if not dados:
        raise Aviso("O arquivo está vazio. Escolha outro arquivo.")
    if len(dados) > LIMITE_MB * 1024 * 1024:
        raise Aviso(f"O arquivo passa de {LIMITE_MB} MB. Escolha um arquivo menor.")
    os.makedirs(pasta, exist_ok=True)
    nome = nome_seguro(f"{prefixo}_{uuid.uuid4().hex[:8]}", arquivo.name)
    try:
        with open(os.path.join(pasta, nome), "xb") as f:
            f.write(dados)
    except OSError:
        apagar_do_disco(pasta, nome)
        raise
    return nome


def guardar_arquivo(nf: str, recebimento: date, arquivo) -> str:
    return gravar_no_disco(PASTA, f"{recebimento:%Y%m%d}_{nf}", arquivo)


def colorir(df: pd.DataFrame, coluna: str):
    cores = {
        **COR_STATUS,
        "Atrasado": VERMELHO, "Atrasada": VERMELHO, "Zerado": VERMELHO,
        "Vence hoje": LARANJA, "Baixo": LARANJA, "Próx. 7 dias": LARANJA, "Programado": VERDE,
    }
    formatos = {c: lambda v: f"{v:%d/%m/%Y}" for c in df.columns if pd.api.types.is_datetime64_any_dtype(df[c])}
    formatos |= {c: f for c, f in (("valor", brl), ("dias_espera", "{:.0f}")) if c in df.columns}
    return df.style.format(formatos, na_rep="").map(
        lambda v: f"color: {cores[v]}; font-weight: 600" if v in cores else "", subset=[coluna])


def hash_senha(senha: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", senha.encode(), bytes.fromhex(salt), 200_000).hex()


def salvar_usuario(usuario: str, nome: str, perfil: str, senha: str, primeiro: bool = False):
    """Cadastra um usuário novo. Nunca troca a senha ou o perfil de quem já existe."""
    login, nome = normalizar_login(usuario), " ".join(nome.split())
    if not login or not nome:
        raise Aviso("Preencha o usuário (login) e o nome.")
    salt = os.urandom(16).hex()
    novo_hash = hash_senha(senha, salt)
    with transacao() as con:
        todos = ler(con, "usuarios", USR_VAZIO)
        if primeiro and not todos.empty:
            raise Aviso("O administrador já foi criado em outra janela. Entre com o usuário e a senha dele.")
        if not primeiro:
            exigir(con, "Administrador")
        if login in set(todos["usuario"].map(normalizar_login)):
            raise Aviso(f"O usuário {md(login)} já existe. Escolha outro login ou altere o cadastro dele em "
                        "\"Alterar um usuário\".")
        if normal(nome) in set(todos["nome"].map(normal)):
            raise Aviso("Já existe uma pessoa com esse nome. Acrescente um sobrenome para não confundir no histórico.")
        gravar(con, "usuarios", acrescentar(todos, {
            "usuario": login, "nome": nome, "perfil": perfil, "salt": salt, "hash": novo_hash,
        }))
        registrar_alteracao(con, "Usuário cadastrado", login, f"{nome} · {perfil}")


class Aviso(Exception):
    """Recado para a pessoa corrigir algo. Dentro de transacao(), desfaz tudo."""


def normal(texto) -> str:
    """Texto sem acento, sem maiúscula e sem espaço sobrando, só para comparar."""
    t = unicodedata.normalize("NFKD", limpar(texto).casefold())
    return " ".join("".join(c for c in t if not unicodedata.combining(c)).split())


def normalizar_login(texto) -> str:
    return normal(texto).replace(" ", "")


def limpar(v) -> str:
    return "" if v is None or (not isinstance(v, str) and pd.isna(v)) else str(v).strip()


def md(texto) -> str:
    """Impede que texto digitado vire formatação nas mensagens (o cifrão, por exemplo, vira fórmula)."""
    return re.sub(r"([\\`*_{}\[\]#|~$<>:])", r"\\\1", str(texto))


def tentar(acao) -> bool:
    """Executa a ação. Se não der, mostra o motivo em português e devolve False."""
    try:
        acao()
        return True
    except Aviso as e:
        st.error(str(e))
    except ERROS_BANCO as e:
        print(f"[FluxoDoc] erro ao gravar: {e!r}")
        st.error("Não consegui gravar agora. Nada foi salvo. Espere alguns segundos e tente de novo.")
    except OSError:
        st.error("Não consegui guardar o arquivo. Nada foi salvo. Tente de novo ou salve sem o arquivo.")
    return False


def achar_usuario(todos: pd.DataFrame, login):
    """Procura o login igualzinho; se não achar, ignora maiúsculas, acentos e espaços."""
    igual = todos[todos["usuario"].map(limpar) == limpar(login).lower()]
    if igual.empty:
        igual = todos[todos["usuario"].map(normalizar_login) == normalizar_login(login)]
    return igual.iloc[0] if len(igual) == 1 else None


def exigir(con, *perfis):
    """Confere no banco, na hora de gravar, se a pessoa ainda tem permissão."""
    quem = achar_usuario(ler(con, "usuarios", USR_VAZIO), st.session_state.get("user", {}).get("usuario", ""))
    if quem is None or quem["perfil"] not in perfis:
        raise Aviso("Seu perfil não permite fazer isso. Peça ao administrador.")
    return quem


def senha_confere(senha: str, linha) -> bool:
    if linha is None:
        hash_senha(senha, "00" * 16)  # gasta o mesmo tempo, para não revelar quais logins existem
        return False
    try:
        return hmac.compare_digest(hash_senha(senha, linha["salt"]).encode(), limpar(linha["hash"]).encode())
    except (TypeError, ValueError):
        return False


def problema_senha(senha: str, repetida: str) -> str:
    if len(senha) < 6 or not senha.strip():
        return "A senha precisa ter 6 ou mais caracteres."
    return "" if senha == repetida else "As duas senhas estão diferentes. Digite a mesma nos dois campos."


@st.cache_resource(show_spinner=False)
def erros_de_senha() -> dict:
    return {}


def entrar_com_senha(todos: pd.DataFrame, login: str, senha: str):
    """Confere a senha. Depois de 5 erros seguidos, só aquele login espera um pouco."""
    erros, chave, agora = erros_de_senha(), normalizar_login(login), time.time()
    if not chave or not senha:
        raise Aviso("Digite o usuário e a senha.")
    for velho in [k for k, v in list(erros.items()) if v[1] < agora - 600]:
        erros.pop(velho, None)
    qtd, quando = erros.get(chave, (0, agora))
    if qtd >= MAX_ERROS_SENHA:
        falta = int(quando + PAUSA_SENHA - agora) + 1
        if falta > 0:
            raise Aviso(f"Muitas tentativas seguidas. Espere {falta} segundos e tente de novo.")
        qtd = 0
    linha = achar_usuario(todos, login)
    if not senha_confere(senha, linha):
        erros[chave] = (qtd + 1, agora)
        raise Aviso("Usuário ou senha incorretos. Se esqueceu a senha, peça uma nova ao administrador.")
    erros.pop(chave, None)
    return {c: limpar(linha[c]) for c in ("usuario", "nome", "perfil")}


def trocar_senha(login: str, nova: str, repetida: str, atual: str | None = None):
    """Com a senha atual, a pessoa troca a própria. Sem ela, só o administrador redefine."""
    if problema_senha(nova, repetida):
        raise Aviso(problema_senha(nova, repetida))
    salt = os.urandom(16).hex()
    novo_hash = hash_senha(nova, salt)
    with transacao() as con:
        if atual is None:
            exigir(con, "Administrador")
        todos = ler(con, "usuarios", USR_VAZIO)
        linha = achar_usuario(todos, login)
        if linha is None:
            raise Aviso("Esse usuário não existe mais.")
        if atual is not None and not senha_confere(atual, linha):
            raise Aviso("A senha atual não confere.")
        gravar(con, "usuarios", mudar(todos, todos["usuario"] == linha["usuario"], {"salt": salt, "hash": novo_hash}))
        registrar_alteracao(con, "Senha trocada", linha["usuario"], "Pela própria pessoa" if atual is not None
                            else "Redefinida pelo administrador")


def mudar(df: pd.DataFrame, onde, campos: dict) -> pd.DataFrame:
    """Troca os campos das linhas marcadas em 'onde', sem brigar com o tipo da coluna."""
    for c, v in campos.items():
        col = df[c].astype(object) if c in df.columns else pd.Series([None] * len(df), index=df.index, dtype=object)
        col[onde] = v
        df[c] = pd.to_numeric(col, errors="coerce") if c in ("valor", "nota_id") else col
    return df


def versao(form: str) -> str:
    """Código do formulário aberto. Muda quando ele é salvo: limpa os campos e barra o clique duplo."""
    return st.session_state.setdefault(f"versao_{form}", uuid.uuid4().hex[:8])


def concluir(form: str, msg: str):
    st.session_state.pop(f"versao_{form}", None)
    st.session_state.pop(f"dados_{form}", None)
    st.session_state["msg"] = msg
    st.rerun()


@st.cache_resource(show_spinner=False)
def formularios_salvos() -> set:
    return set()


def apagar_do_disco(pasta: str, nome: str):
    try:
        os.remove(os.path.join(pasta, nome))
    except OSError:
        pass


@contextmanager
def desfaz_arquivo(pasta: str, nome: str):
    """Se a gravação no banco falhar, o arquivo novo também não fica."""
    try:
        yield
    except BaseException:
        if nome:
            apagar_do_disco(pasta, nome)
        raise


def limpar_nf(texto) -> str:
    return re.sub(r"\s+", "", limpar(texto))


def chave_nf(texto) -> str:
    """Para comparar: 010.501 e 10501 são a mesma nota."""
    return limpar_nf(texto).replace(".", "").upper().lstrip("0")


def arquivos_da_nota(arqs: pd.DataFrame, todas: pd.DataFrame) -> pd.Series:
    """Id da nota de cada arquivo. Anexos antigos não têm nota_id: liga pela NF, se só uma nota tiver esse número."""
    por_nf = {}
    for i, nf in zip(todas["id"], todas["nf"]):
        por_nf.setdefault(chave_nf(nf), []).append(int(i))
    ids = {int(i) for i in todas["id"]}
    ligados = []
    for nid, nf in zip(pd.to_numeric(arqs["nota_id"], errors="coerce"), arqs["nf"]):
        candidatas = por_nf.get(chave_nf(nf), [])
        if pd.notna(nid):
            ligados.append(int(nid) if int(nid) in ids else 0)
        else:
            ligados.append(candidatas[0] if len(candidatas) == 1 else 0)
    return pd.Series(ligados, index=arqs.index, dtype="int64")


# ---- Tela de entrada: fundo, logo e ícones desenhados em SVG
FUNDO_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1419 703" preserveAspectRatio="xMidYMid slice"><defs>'
    '<linearGradient id="b" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#0a1330"/>'
    '<stop offset=".5" stop-color="#0c1e44"/><stop offset="1" stop-color="#0a1129"/></linearGradient>'
    '<radialGradient id="l1" cx=".04" cy=".88" r=".5"><stop offset="0" stop-color="#1c5f86" stop-opacity=".8"/>'
    '<stop offset="1" stop-color="#1c5f86" stop-opacity="0"/></radialGradient>'
    '<radialGradient id="l2" cx=".92" cy=".12" r=".48"><stop offset="0" stop-color="#1d6088" stop-opacity=".85"/>'
    '<stop offset="1" stop-color="#1d6088" stop-opacity="0"/></radialGradient>'
    '<radialGradient id="l3" cx=".5" cy=".3" r=".36"><stop offset="0" stop-color="#17428c" stop-opacity=".6"/>'
    '<stop offset="1" stop-color="#17428c" stop-opacity="0"/></radialGradient>'
    '<pattern id="q" width="43" height="50" patternUnits="userSpaceOnUse"><path d="M43 0H0V50" fill="none" stroke="#8fd3ff" stroke-opacity=".3"/></pattern>'
    '<radialGradient id="m1" cx=".02" cy=".92" r=".42"><stop offset="0" stop-color="#fff"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient>'
    '<radialGradient id="m2" cx=".96" cy=".1" r=".42"><stop offset="0" stop-color="#fff"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient>'
    '<mask id="m"><rect width="1419" height="703" fill="url(#m1)"/><rect width="1419" height="703" fill="url(#m2)"/></mask>'
    '<linearGradient id="o1" gradientUnits="userSpaceOnUse" x1="330" y1="470" x2="270" y2="660"><stop offset="0" stop-color="#3aa0cf" stop-opacity=".6"/>'
    '<stop offset=".55" stop-color="#2c8fbd" stop-opacity=".3"/><stop offset="1" stop-color="#2c8fbd" stop-opacity=".07"/></linearGradient>'
    '<linearGradient id="o2" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#2c8fbd" stop-opacity=".3"/>'
    '<stop offset=".5" stop-color="#2f97c6" stop-opacity=".55"/><stop offset="1" stop-color="#2a86b4" stop-opacity=".16"/></linearGradient>'
    '<linearGradient id="v" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#a9d8f5" stop-opacity=".34"/>'
    '<stop offset="1" stop-color="#5b8fb8" stop-opacity=".16"/></linearGradient>'
    '<linearGradient id="br" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#6fd0f7"/><stop offset="1" stop-color="#3b7fc4"/></linearGradient>'
    '<linearGradient id="ar" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#43d6c9" stop-opacity=".6"/>'
    '<stop offset="1" stop-color="#43d6c9" stop-opacity=".05"/></linearGradient>'
    '<filter id="g" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="7"/></filter>'
    '<filter id="p" x="-200%" y="-200%" width="500%" height="500%"><feGaussianBlur stdDeviation="5"/></filter></defs>'
    '<rect width="1419" height="703" fill="url(#b)"/><rect width="1419" height="703" fill="url(#l1)"/>'
    '<rect width="1419" height="703" fill="url(#l2)"/><rect width="1419" height="703" fill="url(#l3)"/>'
    '<rect width="1419" height="703" fill="url(#q)" mask="url(#m)"/>'
    '<path d="M0 440C110 503 210 519 290 519C410 518 500 470 720 380V440C520 500 420 640 230 653C140 656 60 640 0 610Z" fill="url(#o1)"/>'
    '<path d="M720 420C980 380 1040 235 1200 208C1290 194 1360 199 1419 206V315C1340 290 1270 282 1180 298C1060 325 1010 400 720 440Z" fill="url(#o2)"/>'
    '<g fill="none" stroke-linecap="round">'
    '<path d="M0 440C110 503 210 519 290 519C410 518 500 470 720 380" stroke="#4fc3f7" stroke-width="7" stroke-opacity=".55" filter="url(#g)"/>'
    '<path d="M0 440C110 503 210 519 290 519C410 518 500 470 720 380" stroke="#8be0ff" stroke-width="2.2"/>'
    '<path d="M720 440C1010 400 1060 325 1180 298C1270 282 1340 290 1419 315" stroke="#4fc3f7" stroke-width="7" stroke-opacity=".6" filter="url(#g)"/>'
    '<path d="M720 440C1010 400 1060 325 1180 298C1270 282 1340 290 1419 315" stroke="#8be0ff" stroke-width="2.2"/>'
    '<path d="M60 561C110 580 160 588 205 588C330 590 430 545 720 420M0 365C60 368 90 378 111 392M180 420L250 468M290 488C320 505 340 512 375 514" stroke="#6cc6ee" stroke-opacity=".6" stroke-width="1.5"/>'
    '<path d="M720 415C960 380 990 335 1011 315L1052 270C1075 240 1090 215 1112 204M720 480C960 465 1000 420 1032 400C1080 370 1110 335 1140 318M1155 322C1155 355 1165 372 1194 374" stroke="#6cc6ee" stroke-opacity=".6" stroke-width="1.5"/></g>'
    '<g fill="#5cc8f5"><g filter="url(#p)"><circle cx="205" cy="588" r="8"/><circle cx="301" cy="579" r="7"/><circle cx="1052" cy="270" r="8"/><circle cx="1011" cy="315" r="7"/></g>'
    '<circle cx="205" cy="588" r="5"/><circle cx="301" cy="579" r="4"/><circle cx="1052" cy="270" r="5"/><circle cx="1011" cy="315" r="4"/>'
    '<circle cx="1032" cy="400" r="2.5"/><circle cx="423" cy="430" r="3"/><circle cx="445" cy="577" r="2.5"/><circle cx="1008" cy="268" r="2"/>'
    '<rect x="376" y="428" width="16" height="4" rx="2" fill-opacity=".6"/><rect x="1078" y="406" width="26" height="4" rx="2" fill-opacity=".5"/></g>'
    '<g stroke="#a5dcff" stroke-opacity=".5"><rect x="111" y="365" width="98" height="55" rx="5" fill="url(#v)"/>'
    '<rect x="246" y="461" width="115" height="27" rx="5" fill="url(#v)"/><rect x="1112" y="147" width="111" height="69" rx="5" fill="url(#v)"/></g>'
    '<g fill="#cfeaff" fill-opacity=".5"><rect x="119" y="371" width="25" height="4" rx="2"/><rect x="274" y="468" width="46" height="4" rx="2"/>'
    '<rect x="274" y="477" width="33" height="3" rx="1.5"/><rect x="1121" y="154" width="26" height="4" rx="2"/></g>'
    '<g fill="url(#br)"><rect x="123" y="401" width="8" height="11"/><rect x="136" y="395" width="8" height="17"/><rect x="150" y="383" width="8" height="29"/>'
    '<rect x="163" y="392" width="8" height="20"/><rect x="177" y="385" width="8" height="27"/><rect x="190" y="375" width="8" height="37"/></g>'
    '<path d="M255 470h11v10h-11zM255 473h11M258 468v3M263 468v3" fill="none" stroke="#7fd0f7" stroke-width="1.3"/>'
    '<g><circle cx="332" cy="479" r="1.8" fill="#f2a65a"/><circle cx="338" cy="479" r="1.8" fill="#f2a65a"/><circle cx="344" cy="479" r="1.8" fill="#f6d08a"/><circle cx="351" cy="479" r="1.8" fill="#5b9fc4"/></g>'
    '<path d="M1121 202C1132 192 1140 184 1148 193C1156 202 1162 172 1172 180C1182 188 1184 194 1194 182C1202 172 1206 168 1214 164V206H1121Z" fill="url(#ar)"/>'
    '<path d="M1121 202C1132 192 1140 184 1148 193C1156 202 1162 172 1172 180C1182 188 1184 194 1194 182C1202 172 1206 168 1214 164" fill="none" stroke="#52c8f0" stroke-width="1.8"/>'
    '<path d="M1121 166V206H1214" fill="none" stroke="#a5dcff" stroke-opacity=".5"/>'
    '<path d="M1209 349h22l12 12v33a4 4 0 0 1-4 4h-30a4 4 0 0 1-4-4v-41a4 4 0 0 1 4-4z" fill="#4aa7d8" fill-opacity=".45" stroke="#7fd4fb" stroke-width="1.4"/>'
    '<path d="M1231 349v12h12M1213 370h22M1213 378h22M1213 386h14" fill="none" stroke="#c9ecff" stroke-width="1.8"/>'
    '<path d="M1266 363a14 14 0 1 1 -2 27" fill="none" stroke="#3fb6c9" stroke-width="4"/>'
    '<path d="M1291 372h42M1291 379h30M1291 386h36" stroke="#8db7d6" stroke-opacity=".6" stroke-width="2.5" stroke-linecap="round"/></svg>'
)
MARCA_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 -40 420 240"><defs>'
    '<linearGradient id="t" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#2f8fae"/><stop offset=".5" stop-color="#40607f"/>'
    '<stop offset="1" stop-color="#8a6a50"/></linearGradient>'
    '<linearGradient id="tb" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#7ff0f5"/><stop offset=".55" stop-color="#a9c3dc"/><stop offset="1" stop-color="#ffb566"/></linearGradient>'
    '<linearGradient id="d" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#cfeeff" stop-opacity=".75"/><stop offset="1" stop-color="#7fa3c4" stop-opacity=".45"/></linearGradient>'
    '<linearGradient id="c" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#3fe0dc"/><stop offset=".5" stop-color="#e6dcae"/><stop offset="1" stop-color="#ffb259"/></linearGradient>'
    '<linearGradient id="e" gradientUnits="userSpaceOnUse" x1="25" y1="0" x2="150" y2="0"><stop offset="0" stop-color="#2f6fe0" stop-opacity="0"/><stop offset=".4" stop-color="#3b8df0"/><stop offset="1" stop-color="#6ff0ff"/></linearGradient>'
    '<linearGradient id="s" gradientUnits="userSpaceOnUse" x1="272" y1="0" x2="395" y2="0"><stop offset="0" stop-color="#6ff0ff"/><stop offset="1" stop-color="#3b7ee0"/></linearGradient>'
    '<filter id="f" x="-60%" y="-60%" width="220%" height="220%"><feGaussianBlur stdDeviation="13"/></filter>'
    '<filter id="k" x="-30%" y="-150%" width="160%" height="400%"><feGaussianBlur stdDeviation="5"/></filter></defs>'
    '<circle cx="165" cy="38" r="34" fill="#25c7dc" fill-opacity=".6" filter="url(#f)"/><circle cx="256" cy="126" r="34" fill="#f39a45" fill-opacity=".6" filter="url(#f)"/>'
    '<g fill="none" stroke="#5aa9dc" stroke-opacity=".5" stroke-width="1.1"><path d="M22 56C60 56 66 88 96 88S120 70 144 70M18 76C70 78 74 70 96 84M20 86C56 84 62 108 90 98S112 66 144 66M22 122C70 124 72 96 100 88"/>'
    '<path d="M276 76C310 76 314 56 340 48S366 40 402 42M276 90C320 92 322 62 350 66S372 78 402 78M340 60C360 66 366 104 398 106M322 76C340 90 350 90 404 88"/></g>'
    '<g fill="none" stroke="#58c3d8" stroke-width="1.4"><path d="M76 48h34l16 14h14M72 118h14c14 0 16-16 32-16h20"/><path d="M276 60h20c14 0 16-16 32-16h18M298 94l16 14h30"/></g>'
    '<g fill="#58d6d8"><path d="M138 58l7 4-7 4zM137 98l7 4-7 4z"/><path d="M345 40l7 4-7 4zM343 104l7 4-7 4z" fill="#5b9fd4"/></g>'
    '<g fill="#7fb6e0" fill-opacity=".55"><path d="M56 64h3v2h-3zM62 64h3v2h-3zM70 64h3v2h-3zM76 64h3v2h-3zM56 69h3v2h-3zM64 69h3v2h-3zM72 69h3v2h-3zM86 52h4v4h-4zM92 52h4v4h-4z"/>'
    '<path d="M340 86h3v2h-3zM346 86h3v2h-3zM354 86h3v2h-3zM360 86h3v2h-3zM326 92h3v2h-3zM334 92h3v2h-3zM344 92h3v2h-3zM352 92h3v2h-3zM326 99h4v4h-4zM332 99h4v4h-4z"/></g>'
    '<path d="M30 104H76C98 104 96 80 122 80H152" fill="none" stroke="#2f9bf5" stroke-width="10" stroke-opacity=".7" filter="url(#k)"/>'
    '<path d="M272 80H302C326 80 324 58 346 58H388" fill="none" stroke="#2f9bf5" stroke-width="10" stroke-opacity=".7" filter="url(#k)"/>'
    '<rect x="147" y="17" width="126" height="126" rx="29" fill="url(#t)" fill-opacity=".72" stroke="url(#tb)" stroke-width="1.8"/>'
    '<path d="M30 104H76C98 104 96 80 122 80H152" fill="none" stroke="url(#e)" stroke-width="5.500" stroke-linecap="round"/>'
    '<path d="M151 71l13 9-13 9z" fill="#6ff0ff"/>'
    '<path d="M272 80H302C326 80 324 58 346 58H386" fill="none" stroke="url(#s)" stroke-width="5"/><path d="M384 51l12 7-12 7z" fill="#4a8fe4"/>'
    '<path d="M177 47h-2a6 6 0 0 0-6 6v66a6 6 0 0 0 6 6h44a6 6 0 0 0 6-6" fill="#3d86d8" fill-opacity=".45" stroke="#6fb8f5" stroke-width="1.8"/>'
    '<path d="M183 35h36l22 21v55a6 6 0 0 1-6 6h-52a6 6 0 0 1-6-6V41a6 6 0 0 1 6-6z" fill="url(#d)" stroke="#e4f6ff" stroke-width="1.6"/>'
    '<path d="M219 35v15a6 6 0 0 0 6 6h16z" fill="#e4f6ff" fill-opacity=".75"/>'
    '<path d="M189 66h40M189 76h40M189 86h25M189 96h20" stroke="#f1faff" stroke-width="3.600" stroke-linecap="round"/>'
    '<circle cx="234" cy="103" r="26" fill="#33475e"/><path d="M246 86a21 21 0 1 0 9 14" fill="none" stroke="url(#c)" stroke-width="5" stroke-linecap="round"/>'
    '<path d="M224 102l9 9 20-23" fill="none" stroke="url(#c)" stroke-width="5.500" stroke-linecap="round" stroke-linejoin="round"/>'
    '<circle cx="109" cy="34" r="1.800" fill="#55d0f0"/><circle cx="302" cy="126" r="1.800" fill="#55d0f0"/></svg>'
)
ABA_SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 250 36" preserveAspectRatio="none"><defs><linearGradient id="a" x1="0" y1="0" x2="0" y2="1">'
    '<stop offset="0" stop-color="#5f9cc4" stop-opacity=".62"/><stop offset="1" stop-color="#47698c" stop-opacity=".5"/></linearGradient></defs>'
    '<path d="M0 0C12 2 14 14 20 25C24 33 28 35 36 35H214C222 35 226 33 230 25C236 14 238 2 250 0" fill="url(#a)" stroke="#a9dcff" stroke-opacity=".5"/></svg>'
)


def quadro_html(codigo: str, altura: int):
    """Mostra uma página própria dentro do app. As versões novas do Streamlit trocaram o nome dessa função."""
    if hasattr(st, "iframe"):
        st.iframe(codigo, height=altura)
    else:
        import streamlit.components.v1 as components
        components.html(codigo, height=altura)


def bloquear_tradutor():
    """O tradutor do navegador mexe no texto da página e derruba o Streamlit (erro removeChild)."""
    try:
        quadro_html("""<script>
        const d = window.parent.document;
        d.documentElement.lang = "pt-BR";
        d.documentElement.setAttribute("translate", "no");
        d.body.classList.add("notranslate");
        if (!d.querySelector('meta[name="google"]')) {
          const m = d.createElement("meta"); m.name = "google"; m.content = "notranslate"; d.head.appendChild(m);
        }
        </script>""", 1)
    except Exception:
        pass


def icone_svg(desenho: str, cor: str = "#8fd0fb") -> str:
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{cor}" stroke-width="1.8" '
           f'stroke-linecap="round" stroke-linejoin="round">{desenho}</svg>')
    return svg_url(svg)


def svg_url(svg: str) -> str:
    return f'url("data:image/svg+xml;base64,{base64.b64encode(svg.encode()).decode()}")'


def visual_entrada(titulo_aba: str):
    """Visual da tela de entrada (login e primeiro acesso). Chame antes do formulário."""
    cracha = icone_svg('<rect x="2" y="4.500" width="20" height="15" rx="2.500"/><circle cx="8.500" cy="10.500" r="2"/><path d="M5 16c.6-2 2-2.700 3.500-2.700S11.400 14 12 16M15 10h4M15 14h4"/>')
    cadeado = icone_svg('<rect x="4" y="10.500" width="16" height="11" rx="2.500"/><path d="M7.500 10.500V7a4.500 4.500 0 0 1 9 0v3.500"/>')
    cadeado_cheio = icone_svg('<rect x="4" y="10.500" width="16" height="11" rx="2.500" fill="#7cc8fb"/><path d="M7.500 10.500V7a4.500 4.500 0 0 1 9 0v3.500"/>', "#7cc8fb")
    boia = icone_svg('<circle cx="12" cy="12" r="9.500"/><circle cx="12" cy="12" r="4"/><path d="M5.300 5.300l3.900 3.900M14.800 14.800l3.900 3.900M18.700 5.300l-3.900 3.900M9.200 14.800l-3.900 3.900"/>', "#b7c9e2")
    canto = icone_svg('<path d="M4 6v14a1.500 1.500 0 0 0 1.500 1.500H12"/><path d="M7 2.500h8l4 4V12M12 18H8.500A1.500 1.500 0 0 1 7 16.500V2.500M15 2.500v4h4M10 8h4M10 11.500h5"/>'
                      '<circle cx="17.500" cy="17.500" r="4.500"/><path d="M15.700 17.500l1.300 1.300 2.300-2.500"/>', "#7cc8fb")
    css = """<style>
    [data-testid='stApp'] {background:#0a1330 @FUNDO@ center/cover no-repeat;}
    [data-testid='stHeader'] {background:transparent;}
    .block-container {max-width:508px !important; padding:clamp(12px,4.500vh,56px) 24px 1.500rem !important;}
    .lg-topo {text-align:center; font-family:Inter,"Segoe UI",system-ui,sans-serif; margin-bottom:clamp(6px,3.500vh,44px);}
    .lg-topo img {width:min(100%,clamp(300px,52vh,460px)); display:block; margin:0 auto; margin-top:clamp(-44px,-4.900vh,-28px); margin-bottom:clamp(-44px,-4.900vh,-28px); position:relative;}
    .lg-nome {position:relative; font-size:clamp(2.500rem,7.200vh,3.900rem); font-weight:700; line-height:1.120; letter-spacing:-.02em; margin-top:2px;
              background:linear-gradient(180deg,#fff 12%,#8fc1f3 92%); -webkit-background-clip:text; background-clip:text;
              color:transparent; -webkit-text-fill-color:transparent;}
    .lg-sub {color:#bccde8; font-size:1.200rem; margin-top:2px;}
    [data-testid='stForm'] {background:linear-gradient(165deg,rgba(58,92,124,.82),rgba(31,45,78,.86) 45%,rgba(26,33,64,.9));
        border:1px solid rgba(165,208,240,.42); border-radius:20px; padding:0 28px 20px; box-shadow:0 0 26px rgba(63,150,220,.2), 0 24px 60px rgba(0,0,0,.45);
        -webkit-backdrop-filter:blur(10px); backdrop-filter:blur(10px);}
    .lg-aba {width:270px; max-width:100%; height:38px; margin:0 auto 8px; display:flex; align-items:center; justify-content:center; gap:8px;
             background:@ABA@ center/100% 100% no-repeat; color:#fff; font-size:.95rem; font-weight:600;}
    .lg-aba::before {content:""; width:17px; height:17px; background:@CHEIO@ center/contain no-repeat;}
    .lg-canto {position:fixed; left:24px; top:20px; width:34px; height:34px; background:@CANTO@ center/contain no-repeat;}
    [data-testid='stForm'] label p {color:#fff; font-weight:600; font-size:1rem;}
    [data-testid='stForm'] [data-testid='stTextInput'] input {background:transparent !important; color:#fff !important; font-size:1.050rem;
        -webkit-text-fill-color:#fff; caret-color:#fff; min-height:46px;}
    [data-testid='stForm'] [data-testid='stTextInput'] input:-webkit-autofill {-webkit-text-fill-color:#fff; transition:background-color 99999s;}
    [data-testid='stForm'] [data-testid='stTextInput'] input::placeholder {color:#b3c3dc !important; -webkit-text-fill-color:#b3c3dc; opacity:1;}
    [data-testid='stForm'] [data-testid='stTextInputRootElement'] > div {background:transparent !important;}
    [data-testid='stForm'] [data-testid='stTextInputRootElement'] {background:rgba(96,130,166,.3) @CRACHA@ 13px center/25px no-repeat !important;
        border:1px solid rgba(150,190,226,.45) !important; border-radius:11px; overflow:hidden; min-height:48px; padding-left:42px;}
    [data-testid='stForm'] [data-testid='stTextInputRootElement']:has(button) {background-image:@CADEADO@ !important;}
    [data-testid='stForm'] [data-testid='stTextInputRootElement']:focus-within {border-color:#8fdcff !important;
        box-shadow:0 0 14px rgba(84,190,255,.5), inset 0 0 10px rgba(84,190,255,.14) !important;}
    [data-testid='stForm'] [data-testid='stTextInputRootElement'] button {background:transparent !important; color:#cfe0f5 !important;}
    [data-testid='stForm'] [data-testid='InputInstructions'] {display:none;}
    [data-testid='stFormSubmitButton'] button {background:linear-gradient(100deg,#3b50e6 0%,#2f7bee 45%,#36c3ec 100%) !important;
        border:1px solid rgba(140,215,255,.6) !important; color:#fff !important; min-height:50px; border-radius:11px; margin-top:8px;
        box-shadow:0 0 20px rgba(52,140,240,.5);}
    [data-testid='stFormSubmitButton'] button:hover {filter:brightness(1.120);}
    [data-testid='stFormSubmitButton'] button p {font-weight:700; font-size:1.150rem; text-shadow:0 1px 3px rgba(5,20,60,.55);}
    .lg-ajuda {display:flex; flex-wrap:wrap; justify-content:space-between; gap:4px 12px; font-size:.92rem; color:#c3d2e8;}
    .lg-ajuda details {border:0; margin:0;}
    .lg-ajuda details[open] {flex-basis:100%;}
    .lg-ajuda summary {cursor:pointer; list-style:none; padding:4px 0; display:inline-flex; align-items:center; gap:7px;}
    .lg-ajuda summary::-webkit-details-marker {display:none;}
    .lg-ajuda summary:hover {color:#fff; text-decoration:underline;}
    .lg-ajuda details + details summary::before {content:""; width:18px; height:18px; background:@BOIA@ center/contain no-repeat;}
    .lg-ajuda div {color:#e6eefb; padding:2px 0 8px;}
    @media (max-height:720px) {.block-container {padding-top:4px !important;} .lg-topo {margin-bottom:4px;} .lg-sub {font-size:1.050rem;}
        [data-testid='stForm'] {padding-bottom:10px;}}
    @media (prefers-reduced-motion:no-preference) {.lg-topo img {animation:lg-brilho 5s ease-in-out infinite;}
        @keyframes lg-brilho {50% {filter:brightness(1.140);}}}
    </style>"""
    for marca_css, url in (("@FUNDO@", svg_url(FUNDO_SVG)), ("@ABA@", svg_url(ABA_SVG)), ("@CHEIO@", cadeado_cheio),
                           ("@CRACHA@", cracha), ("@CADEADO@", cadeado), ("@BOIA@", boia), ("@CANTO@", canto)):
        css = css.replace(marca_css, url)
    st.markdown(css, unsafe_allow_html=True)
    bloquear_tradutor()
    st.markdown(
        f'<div class="lg-canto"></div>'
        f'<div class="lg-topo"><img src="data:image/svg+xml;base64,{base64.b64encode(MARCA_SVG.encode()).decode()}" alt="">'
        f'<div class="lg-nome">FluxoDoc</div><div class="lg-sub">{html.escape(SLOGAN)}</div></div>',
        unsafe_allow_html=True,
    )
    return f'<div class="lg-aba">{html.escape(titulo_aba)}</div>'


def tela_login():
    aba = visual_entrada("Acesso ao Sistema • ERP")
    with st.form("login"):
        st.markdown(aba, unsafe_allow_html=True)
        usuario = st.text_input("Usuário", placeholder="Seu usuário")
        senha = st.text_input("Senha", type="password", placeholder="Sua senha")
        entrar = st.form_submit_button("Entrar", type="primary", **LARGURA)
        st.markdown(
            '<div class="lg-ajuda"><details><summary>Esqueceu a senha?</summary><div>Peça ao administrador do FluxoDoc: '
            'ele cria uma senha nova para você na página Usuários.</div></details>'
            '<details><summary>Suporte Técnico</summary><div>Fale com o administrador do FluxoDoc na sua empresa.</div></details></div>',
            unsafe_allow_html=True,
        )
    return usuario, senha, entrar


try:
    migrar()
except (*ERROS_BANCO, OSError) as e:
    parar_por_banco(e)
try:
    copia_diaria()
    sem_copia = False
except (*ERROS_BANCO, OSError) as e:
    if "malformed" in str(e):
        parar_por_banco(e)
    print(f"[FluxoDoc] erro na cópia de segurança: {e!r}")
    sem_copia = True
usuarios = carregar("usuarios", USR_VAZIO)
if usuarios.empty:
    aba_admin = visual_entrada("Primeiro acesso")
    if os.path.isdir(PASTA_COPIAS) and any(a.endswith(".db") for a in os.listdir(PASTA_COPIAS)):
        st.warning("Não achei nenhum usuário no banco, mas existem cópias de segurança. Se você já usava o app, NÃO crie outro "
                   "administrador: feche o app, copie o arquivo mais recente da pasta copias_seguranca para a pasta do app e "
                   "troque o nome dele para controle_pro.db.")
    with st.form("admin"):
        st.markdown(aba_admin, unsafe_allow_html=True)
        st.markdown("Crie o administrador do sistema.")
        nome_a = st.text_input("Seu nome")
        user_a = st.text_input("Usuário (login)")
        senha_a = st.text_input("Senha (mínimo 6 caracteres)", type="password")
        senha_b = st.text_input("Repita a senha", type="password")
        if st.form_submit_button("Criar administrador", type="primary", **LARGURA):
            problema = problema_senha(senha_a, senha_b)
            if not nome_a.strip() or not normalizar_login(user_a):
                st.error("Preencha o seu nome e o usuário (login).")
            elif problema:
                st.error(problema)
            elif tentar(lambda: salvar_usuario(user_a, nome_a, "Administrador", senha_a, primeiro=True)):
                st.session_state["aviso_login"] = f"Pronto. Entre com o usuário {md(normalizar_login(user_a))}."
                st.rerun()
    st.stop()

if "user" not in st.session_state:
    user_l, senha_l, entrar = tela_login()
    if "aviso_login" in st.session_state:
        st.info(st.session_state.pop("aviso_login"))
    if entrar:
        try:
            st.session_state["user"] = entrar_com_senha(usuarios, user_l, senha_l)
        except Aviso as e:
            st.error(str(e))
        else:
            st.rerun()
    st.stop()

# Nome e perfil valem como estão no banco agora, não como estavam na hora do login
linha_user = achar_usuario(usuarios, st.session_state["user"]["usuario"])
if linha_user is None:
    st.session_state.clear()
    st.session_state["aviso_login"] = "Seu acesso foi encerrado. Se precisar, fale com o administrador."
    st.rerun()
user = {c: limpar(linha_user[c]) for c in ("usuario", "nome", "perfil")}
st.session_state["user"] = user

st.sidebar.markdown(f'<div class="marca-lat"><img src="data:image/svg+xml;base64,{LOGO_B64}">FluxoDoc</div>', unsafe_allow_html=True)
st.sidebar.caption(SLOGAN)

base = date.today()
base_ts = pd.Timestamp(base)

notas = carregar("notas", NOTAS_VAZIO)
for c in DATAS:
    notas[c] = para_data(notas[c])
for c in ("nf", "tipo", "fornecedor", "categoria", "status"):
    notas[c] = notas[c].map(limpar).astype(object)
notas["valor"] = pd.to_numeric(notas["valor"], errors="coerce").fillna(0.0)

estoque_ini = pd.DataFrame(columns=["material", "saldo", "minimo", "custo_medio"])
pend_ini = pd.DataFrame({
    "pendencia": ["Nota vencendo hoje", "Notas aguardando aprovação", "Divergência entre NF e pedido",
                  "Material recebido sem lançamento", "Pagamento atrasado"],
    "qtd": [0, 0, 0, 0, 0],
})

if "msg" in st.session_state:
    st.success(st.session_state.pop("msg"))
if sem_copia and user["perfil"] == "Administrador":
    st.warning("Não consegui fazer a cópia de segurança de hoje. Veja se há espaço no disco e se a pasta copias_seguranca aceita gravação.")

opcoes_menu = sorted(PERMISSOES.get(user["perfil"], ["Painel"]), key=str.casefold)
if user["perfil"] not in PERMISSOES:
    st.warning("Seu perfil não está configurado. Peça ao administrador para acertar em Usuários.")
for chave_ir, valor_ir in (st.session_state.pop("ir_para", None) or {}).items():
    st.session_state[chave_ir] = valor_ir
if st.session_state.get("menu") not in opcoes_menu:
    st.session_state.pop("menu", None)
pagina = st.sidebar.radio(
    "Menu", opcoes_menu, index=opcoes_menu.index("Painel"), label_visibility="collapsed", key="menu",
    format_func=lambda p: f":material/{ICONES.get(p, 'circle')}: {p}",
)
st.sidebar.markdown(
    f'<div class="perfil"><div class="avatar">{html.escape(user["nome"][:1].upper())}</div>'
    f'<div>{html.escape(user["nome"])}<br><small>{html.escape(user["perfil"])}</small></div></div>',
    unsafe_allow_html=True,
)
with st.sidebar.expander("Trocar minha senha"):
    st.markdown("""<style>
    [data-testid='stSidebar'] [data-testid='stForm'] {border:0; padding:0;}
    [data-testid='stSidebar'] [data-testid='stForm'] input {background:#17244a !important; color:#fff !important;}
    [data-testid='stSidebar'] [data-testid='stForm'] button {background:#17244a !important;}
    </style>""", unsafe_allow_html=True)
    with st.form(f"form_minha_senha_{versao('minha_senha')}"):
        senha_atual = st.text_input("Senha atual", type="password")
        senha_nova = st.text_input("Senha nova (mínimo 6 caracteres)", type="password")
        senha_rep = st.text_input("Repita a senha nova", type="password")
        if st.form_submit_button("Trocar senha") and tentar(
                lambda: trocar_senha(user["usuario"], senha_nova, senha_rep, senha_atual)):
            concluir("minha_senha", "Sua senha foi trocada.")
if st.sidebar.button("Sair", **LARGURA):
    st.session_state.clear()
    st.rerun()

pend = carregar("pendencias", pend_ini)


def nivel_estoque(saldo: float, minimo: float) -> str:
    r = saldo / minimo if minimo > 0 else (9 if saldo >= 0 else -1)
    if r < 1:
        return "Crítico" if r < 0.5 else "Baixo"
    return "Quase no mínimo" if minimo > 0 and saldo <= minimo * (1 + FOLGA_AVISO) else "OK"


def pill(texto: str, cor: str) -> str:
    return f'<span class="fd-pill" style="background:{cor}26;color:{cor}">{html.escape(texto)}</span>'


def barra_nivel(saldo: float, minimo: float, cor: str) -> str:
    p = (100 if saldo > 0 else 0) if minimo <= 0 else max(0, min(100, round(saldo / minimo * 100)))
    return (
        f'<div class="fd-nivel"><div class="fd-bar"><div style="width:{p}%;background:{cor}"></div></div>'
        f'<span class="fd-pct">{p}%</span></div>'
    )


def data_br(s) -> str:
    d = para_data(s)
    return d.strftime("%d/%m/%Y %H:%M") if pd.notna(d) else "—"


def estoque_atual() -> pd.DataFrame:
    """Estoque de agora para mostrar na tela. Para gravar, use ler_estoque() dentro de transacao()."""
    e = arrumar_estoque(carregar("estoque", estoque_ini).dropna(subset=["material"]))
    e["material"] = e["material"].astype(str)
    e = e[e["material"].str.strip() != ""].drop(columns=["nivel"], errors="ignore").reset_index(drop=True)
    e["valor_estoque"] = e["saldo"].clip(lower=0) * e["custo_medio"]
    return e


# === AUXILIARES DE ESTOQUE E MOVIMENTAÇÕES ===

EDITA_ESTOQUE = ("Administrador", "Manutenção", "Almoxarifado")
PEND_DAS_NOTAS = ["Nota vencendo hoje", "Notas aguardando aprovação", "Pagamento atrasado"]
PEND_FIXAS = ["Divergência entre NF e pedido", "Material recebido sem lançamento"]
NUM_MOV = ["qtd", "custo_unitario", "saldo_apos", "custo_antes"]
MAX_QTD, MAX_CUSTO = 9_999_999, 99_999_999.0


class ErroEstoque(Exception):
    """Erro que a pessoa consegue resolver. O texto aparece na tela e nada é gravado."""


def controle() -> dict:
    """Número da próxima gravação e o que falta mostrar da última. Fica guardado na sessão."""
    return st.session_state.setdefault("mov_ctl", {"n": 0})


def concluir_estoque():
    """Mostra o aviso de sucesso e limpa os campos da última gravação."""
    ctl = controle()
    if "fim" in ctl:
        for chave, valor in ctl["fim"].items():
            st.session_state[chave] = valor
        del ctl["fim"]


def acao_estoque(funcao):
    """Para botões: ignora o segundo clique e transforma erro em mensagem na tela.

    O primeiro argumento do botão é o número da gravação (controle()["n"]), que muda quando dá certo.
    A função grava e devolve o que mudar na sessão. Num clique duplo o Streamlit pode interromper este código em
    qualquer uso de st.session_state, por isso o número muda antes de encostar nele: assim nada é gravado duas vezes.
    """
    def executar(n, *args):
        ctl = controle()
        if n == ctl["n"]:
            try:
                fim = funcao(*args)
                ctl["n"] += 1
                ctl["fim"] = fim
            except ErroEstoque as e:
                st.session_state["mov_erro"] = str(e)
            except Exception as e:
                print(f"[FluxoDoc] erro em {funcao.__name__}: {e!r}")
                st.session_state["mov_erro"] = ("Não consegui gravar. Nada foi alterado. "
                                                "Tente de novo e, se continuar, avise o administrador.")
        concluir_estoque()
    return executar


def mostrar_erro():
    concluir_estoque()
    if "msg" in st.session_state:
        st.success(st.session_state.pop("msg"))
    if "mov_erro" in st.session_state:
        st.error(st.session_state.pop("mov_erro"))


def ordem_alfabetica(texto) -> str:
    return unicodedata.normalize("NFKD", str(texto)).encode("ascii", "ignore").decode().casefold().strip()


def chave_nome(texto) -> str:
    """Nome para comparar: sem acento, sem maiúscula e sem espaço sobrando."""
    letras = unicodedata.normalize("NFKD", str(texto).casefold())
    return " ".join("".join(c for c in letras if not unicodedata.combining(c)).split())


def em_linha(v) -> str:
    """Texto em uma linha só. Vazio do banco (None/NaN) vira ''."""
    if v is None or (not isinstance(v, str) and pd.isna(v)) or str(v).lower() in ("none", "nan"):
        return ""
    return " ".join(str(v).split())


def esc_linha(v) -> str:
    return html.escape(em_linha(v))


def sem_md(v) -> str:
    """Para mensagens do Streamlit: evita que R$, * e _ virem fórmula ou negrito."""
    return re.sub(r"([\\`*_\[\]$~])", r"\\\1", str(v))


def num_ou_nada(v):
    """Número do banco, ou None quando está vazio."""
    n = pd.to_numeric(v, errors="coerce")
    return None if pd.isna(n) else float(n)


def unidade(material) -> str:
    """O nome diz a unidade: 'Cabo ... (metro)', 'Graxa ... (kg)'. O resto é contado em unidades."""
    m = re.search(r"\((metros?|m|kg|quilos?|litros?|l)\)\s*$", str(material), re.IGNORECASE)
    return {"m": "m", "k": "kg", "q": "kg", "l": "L"}[m.group(1)[0].lower()] if m else "un"


def fmt_qtd(v) -> str:
    n = num_ou_nada(v)
    return "—" if n is None else f"{round(n, 2) + 0.0:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def com_un(v, material) -> str:
    return f"{fmt_qtd(v)} {unidade(material)}"


def aceita_fracao(material, *valores) -> bool:
    return unidade(material) != "un" or any(float(v) != int(v) for v in valores)


def campo_qtd(onde, rotulo: str, fracao: bool, valor=None, minimo=0, **extra):
    """Campo de quantidade: inteiro para peças, com duas casas para metro, kg e litro."""
    tipo = float if fracao else int
    if valor is not None:
        extra["value"] = tipo(min(max(valor, minimo), MAX_QTD))
    return onde.number_input(rotulo, min_value=0.01 if fracao and minimo else tipo(minimo), max_value=tipo(MAX_QTD),
                             step=tipo(1), format="%.2f" if fracao else "%d", **extra)


def escolha_valida(chave: str, opcoes: list, textos: list | None = None):
    """Se o item escolhido sumiu da lista (renomeado, excluído), a escolha é limpa em vez de quebrar a página."""
    ss = st.session_state
    if chave in ss and ss[chave] not in opcoes:
        del ss[chave]
    # Quando a lista muda, versões antigas do Streamlit esquecem a escolha e fecham a ficha: grava de novo
    textos = list(textos or opcoes)
    if chave in ss and ss.get(f"lista_{chave}") != textos:
        ss[chave] = ss[chave]
    ss[f"lista_{chave}"] = textos


def rotulos_unicos(ids: list, texto) -> dict:
    """O Streamlit acha a escolha pelo texto: dois itens com texto igual abririam sempre o mesmo. Os iguais ganham o número."""
    textos = {i: texto(i) for i in ids}
    vezes = pd.Series(list(textos.values()), dtype=object).value_counts()
    return {i: f"{t} · nº {i}" if vezes[t] > 1 else t for i, t in textos.items()}


def arrumar_estoque(d: pd.DataFrame) -> pd.DataFrame:
    for c in ("saldo", "minimo", "custo_medio"):
        if c not in d.columns:
            d[c] = 0.0
        d[c] = pd.to_numeric(d[c], errors="coerce").fillna(0.0).astype(float)
    return d


def ler_estoque(con) -> pd.DataFrame:
    return arrumar_estoque(ler(con, "estoque", estoque_ini)).reset_index(drop=True)


def gravar_estoque(con, est: pd.DataFrame):
    est = est.copy()
    for c in ("saldo", "minimo"):
        est[c] = est[c].round(2)
        if (est[c] == est[c].round()).all():
            est[c] = est[c].astype(int)
    gravar(con, "estoque", est)


def ler_movimentos(con) -> pd.DataFrame:
    h = ler(con, "movimentos", MOV_VAZIO).reset_index(drop=True)
    for c in NUM_MOV:
        h[c] = pd.to_numeric(h[c], errors="coerce").astype(float)
    h["estornado"] = h["estornado"].fillna("").astype(str)
    return h


def gravar_movimentos(con, h: pd.DataFrame):
    h = h.copy()
    for c in NUM_MOV:
        h[c] = pd.to_numeric(h[c], errors="coerce").astype(float)
    if h["qtd"].notna().all() and (h["qtd"] == h["qtd"].round()).all():
        h["qtd"] = h["qtd"].astype(int)
    gravar(con, "movimentos", h)


def nova_linha_mov(material, movimento, qtd, saldo_apos, **campos) -> dict:
    return {"data": datetime.now().strftime("%Y-%m-%d %H:%M"), "material": material, "movimento": movimento,
            "qtd": qtd, "saldo_apos": saldo_apos, "pessoa": "", "os_setor": "", "obs": "", "estornado": "",
            "registrado_por": st.session_state["user"]["nome"], **campos}


def linha_material(est: pd.DataFrame, material) -> int:
    achou = est.index[est["material"] == material]
    if len(achou) == 0:
        raise ErroEstoque(f"**{sem_md(em_linha(material))}** não está mais no estoque. Alguém pode ter mudado o nome ou excluído. "
                      "Escolha de novo na lista.")
    if len(achou) > 1:
        raise ErroEstoque(f"**{sem_md(em_linha(material))}** está cadastrado {len(achou)} vezes. Abra **Estoque e pendências**, "
                      "clique em **Juntar repetidos** e tente de novo.")
    return achou[0]


def linha_mov(hist: pd.DataFrame, id_mov: int) -> int:
    achou = hist.index[hist["id"] == id_mov]
    if len(achou) == 0 or hist.loc[achou[0], "estornado"]:
        raise ErroEstoque("Esse lançamento já foi estornado ou corrigido por alguém. Confira no histórico.")
    return achou[0]


def custo_com_entrada(saldo: float, custo: float, qtd: float, preco) -> float:
    """Média ponderada. Saldo sem custo informado não puxa a média para baixo: vale o preço da entrada."""
    if not preco or preco <= 0:
        return custo
    if saldo <= 0 or custo <= 0:
        return preco
    return (saldo * custo + qtd * preco) / (saldo + qtd)


def custo_sem_entrada(mov, saldo: float, custo: float) -> float:
    """Custo médio depois de desfazer uma entrada, partindo do saldo e do custo de agora."""
    qtd, preco, antes, apos = (num_ou_nada(mov[c]) for c in ("qtd", "custo_unitario", "custo_antes", "saldo_apos"))
    if not preco or preco <= 0:
        return custo  # entrada antiga, sem preço: nunca mexeu no custo
    resta = round(saldo - qtd, 2)
    folga = 1e-6 * (1 + abs(custo))
    if antes is not None:
        intacto = (apos is not None and abs(saldo - apos) < 0.005
                   and abs(custo - custo_com_entrada(apos - qtd, antes, qtd, preco)) < folga)
        if intacto or resta <= 0 or (antes <= 0 and abs(custo - preco) < folga):
            return antes
    if resta <= 0:
        return custo
    valor = saldo * custo - qtd * preco
    if abs(valor) <= 1e-6 * (1 + qtd * preco):
        return antes or 0.0
    return valor / resta if valor > 0 else (antes or custo)


def custo_com_saida(saldo: float, custo: float, qtd: float, preco) -> float:
    """Só para relançar uma saída corrigida: retira pelo custo da época, e não pelo de hoje."""
    resta = saldo - qtd
    valor = saldo * custo - qtd * (preco or custo)
    return valor / resta if resta > 0 and valor > 0 else custo


def custo_possivel(custo: float, hist: pd.DataFrame, r, *outros) -> float:
    """Desfazer uma entrada antiga com quase tudo já consumido joga a diferença nas poucas peças que sobraram.

    O custo médio nunca pode passar do maior nem ficar abaixo do menor custo que esse material já teve.
    """
    if custo <= 0 or num_ou_nada(r["custo_antes"]) is None:
        return custo
    do_material = hist[hist["material"] == r["material"]]
    vistos = [float(v) for c in ("custo_unitario", "custo_antes") for v in do_material[c].dropna()] + [v or 0 for v in outros]
    vistos = [v for v in vistos if v > 0]
    return min(max(custo, min(vistos)), max(vistos)) if vistos else custo


def avisos_mov(material, entrada: bool, qtd: float, preco, saldo: float, minimo: float, custo: float) -> list:
    """Valores que parecem erro de digitação. Não bloqueiam, mas a pessoa precisa confirmar."""
    if not entrada:
        return []
    avisos = []
    maior = max(saldo, minimo)
    if qtd > (10 * maior if maior > 0 else 1000):
        avisos.append(f"A quantidade ({com_un(qtd, material)}) é muito maior que o normal deste material "
                      f"(saldo {fmt_qtd(saldo)}, mínimo {fmt_qtd(minimo)}).")
    if preco and custo > 0 and not custo / 3 <= preco <= custo * 3:
        avisos.append(f"O custo informado ({brl(preco)}) está muito diferente do custo médio atual ({brl(custo)}).")
    return avisos


def exigir_confirmacao(avisos: list, confirmado: bool):
    if avisos and not confirmado:
        raise ErroEstoque(sem_md(" ".join(avisos)) + " Se estiver certo, marque a caixa **Conferi, está certo** e salve de novo.")


def pedir_texto(valor, mensagem: str) -> str:
    limpo = em_linha(valor)
    if not limpo:
        raise ErroEstoque(mensagem)
    return limpo


def exigir_edicao(*perfis):
    """Confere no banco: o botão grava antes de a página se atualizar, então o perfil da sessão pode ser o antigo."""
    with closing(conectar()) as con:
        quem = achar_usuario(ler(con, "usuarios", USR_VAZIO), st.session_state["user"]["usuario"])
    if quem is None or quem["perfil"] not in (perfis or EDITA_ESTOQUE):
        raise ErroEstoque("Seu usuário não tem permissão para isso. Peça ao administrador.")


def pecas_faltando(est: pd.DataFrame) -> pd.DataFrame:
    linhas = [linha.split(";") for linha in CATALOGO.strip().splitlines()]
    cat = pd.DataFrame(linhas, columns=["material", "saldo", "minimo", "custo_medio"])
    cat = cat.astype({"saldo": int, "minimo": int, "custo_medio": float})
    ja_tem = {chave_nome(m) for m in est["material"].dropna()}
    return cat[~cat["material"].map(chave_nome).isin(ja_tem)]


@acao_estoque
def carregar_catalogo():
    exigir_edicao("Administrador")
    copiar_banco("controle_pro_antes_catalogo.db")
    with transacao() as con:
        est = ler_estoque(con)
        novas = pecas_faltando(est)
        gravar_estoque(con, arrumar_estoque(pd.concat([est, novas], ignore_index=True) if len(est) else novas.copy()))
        registrar_alteracao(con, "Carregou catálogo", "Estoque", f"{len(novas)} peças com valores fictícios")
    return {"msg": f"{len(novas)} peças carregadas no estoque."}


MOV_LIMPO = {"mov_qtd": 1, "mov_preco": 0.0, "mov_os": "", "mov_obs": "", "mov_pessoa_outra": ""}


def limpar_mov(campos=tuple(MOV_LIMPO)):
    for c in campos:
        st.session_state[c] = MOV_LIMPO[c]


def escolher_tipo(tipo: str):
    if st.session_state.get("mov_tipo") != tipo:
        st.session_state["mov_tipo"] = tipo
        limpar_mov()


@acao_estoque
def registrar_mov(chave_confirma: str):
    ss = st.session_state
    exigir_edicao()
    tipo, mat, qtd = ss["mov_tipo"], ss.get("mov_mat"), round(float(ss.get("mov_qtd") or 0), 2)
    entrada = tipo == "Entrada"
    if not mat:
        raise ErroEstoque("Escolha o material.")
    if qtd <= 0:
        raise ErroEstoque("Informe uma quantidade maior que zero.")
    pessoa = pedir_texto(ss.get("mov_pessoa_outra") if ss.get("mov_pessoa") == PESSOA_OUTRA else ss.get("mov_pessoa"),
                          "Informe o nome de quem entregou o material." if entrada
                          else "Informe o nome de quem retirou o material.")
    preco = round(float(ss.get("mov_preco") or 0), 2) if entrada else None
    if entrada and preco <= 0:
        raise ErroEstoque("Informe o custo unitário da entrada. Ele está na nota fiscal.")
    with transacao() as con:
        est = ler_estoque(con)
        i = linha_material(est, mat)
        saldo, custo = float(est.loc[i, "saldo"]), float(est.loc[i, "custo_medio"])
        novo = round(saldo + (qtd if entrada else -qtd), 2)
        if not entrada and novo < 0:
            raise ErroEstoque(f"Saldo insuficiente: há {com_un(saldo, mat)} em estoque. Diminua a quantidade.")
        exigir_confirmacao(avisos_mov(mat, entrada, qtd, preco, saldo, float(est.loc[i, "minimo"]), custo),
                           bool(ss.get(chave_confirma)))
        if entrada:
            est.loc[i, "custo_medio"] = custo_com_entrada(saldo, custo, qtd, preco)
        est.loc[i, "saldo"] = novo
        gravar_estoque(con, est)
        gravar_movimentos(con, acrescentar(ler_movimentos(con), nova_linha_mov(
            mat, tipo, qtd, novo, custo_unitario=preco if entrada else (custo or None), custo_antes=custo,
            pessoa=pessoa, os_setor=em_linha(ss.get("mov_os")), obs=em_linha(ss.get("mov_obs")))))
    return {"msg": f"{tipo} de {com_un(qtd, mat)} de {sem_md(em_linha(mat))} registrada. "
                   f"Novo saldo: {com_un(novo, mat)}.", **MOV_LIMPO}


def desfazer(r, saldo: float, custo: float) -> tuple:
    """Saldo e custo médio depois de desfazer o lançamento r. O saldo pode dar negativo: quem chama confere."""
    qtd = num_ou_nada(r["qtd"]) or 0.0
    if r["movimento"] == "Entrada":
        return round(saldo - qtd, 2), custo_sem_entrada(r, saldo, custo)
    if r["movimento"] == "Saída":  # o material volta pelo custo com que saiu
        preco = num_ou_nada(r["custo_unitario"])
        return round(saldo + qtd, 2), custo_com_entrada(saldo, custo, qtd, preco)
    return round(saldo - qtd, 2), custo  # Ajuste: a quantidade já tem sinal


def linha_estorno(r, saldo_apos: float, custo: float, obs: str) -> dict:
    inverso = {"Entrada": "Saída", "Saída": "Entrada"}.get(r["movimento"], "Ajuste")
    qtd = num_ou_nada(r["qtd"]) or 0.0
    return nova_linha_mov(r["material"], inverso, -qtd if inverso == "Ajuste" else qtd, saldo_apos,
                          custo_unitario=num_ou_nada(r["custo_unitario"]), custo_antes=custo, pessoa=em_linha(r["pessoa"]),
                          os_setor=em_linha(r["os_setor"]), obs=obs, estornado="Estorno")


def resumo_mov(r) -> str:
    return f"{data_br(r['data'])} · {em_linha(r['movimento'])} de {com_un(r['qtd'], r['material'])} · {em_linha(r['material'])}"


@acao_estoque
def estornar_mov(id_mov: int, chave_motivo: str):
    ss = st.session_state
    exigir_edicao()
    motivo = pedir_texto(ss.get(chave_motivo), "Escreva o motivo do estorno.")
    with transacao() as con:
        hist = ler_movimentos(con)
        k = linha_mov(hist, id_mov)
        r = hist.loc[k].copy()
        est = ler_estoque(con)
        i = linha_material(est, r["material"])
        saldo, custo = float(est.loc[i, "saldo"]), float(est.loc[i, "custo_medio"])
        novo, custo_novo = desfazer(r, saldo, custo)
        custo_novo = custo_possivel(custo_novo, hist, r, custo)
        if novo < 0 and novo < saldo:
            raise ErroEstoque(f"Não dá para estornar: o saldo hoje é {com_un(saldo, r['material'])} e parte desse material já saiu. "
                          "Estorne antes a saída feita depois, ou use **Corrigir** para acertar a quantidade.")
        est.loc[i, "saldo"], est.loc[i, "custo_medio"] = novo, custo_novo
        hist.loc[k, "estornado"] = "Sim"
        gravar_estoque(con, est)
        gravar_movimentos(con, acrescentar(hist, linha_estorno(
            r, novo, custo, f"Estorno do lançamento de {data_br(r['data'])}. Motivo: {motivo}")))
        registrar_alteracao(con, "Estornou lançamento", em_linha(r["material"]), f"{resumo_mov(r)}. Motivo: {motivo}")
    return {"msg": f"Lançamento estornado. Novo saldo de {sem_md(em_linha(r['material']))}: {com_un(novo, r['material'])}."}


@acao_estoque
def corrigir_mov(id_mov: int, vistos: dict, chaves: dict):
    """Textos são trocados no próprio lançamento. Quantidade e custo estornam o errado e lançam o certo, juntos."""
    ss = st.session_state
    exigir_edicao()
    motivo = pedir_texto(ss.get(chaves["motivo"]), "Escreva o motivo da correção.")
    novos = {c: ss.get(chaves[c], v) for c, v in vistos.items()}
    novos = {c: (em_linha(v) if c in ("pessoa", "os_setor", "obs") else round(float(v or 0), 2)) for c, v in novos.items()}
    mudou = {c: v for c, v in novos.items() if v != vistos[c]}
    if not mudou:
        raise ErroEstoque("Nada foi mudado neste lançamento.")
    if not novos["pessoa"]:
        raise ErroEstoque("Informe o nome da pessoa.")
    if novos["qtd"] <= 0:
        raise ErroEstoque("A quantidade precisa ser maior que zero. Para cancelar o lançamento, use **Estornar**.")
    if "custo_unitario" in mudou and novos["custo_unitario"] <= 0:
        raise ErroEstoque("Informe um custo maior que zero.")
    rotulos = {"qtd": "quantidade", "custo_unitario": "custo", "pessoa": "pessoa", "os_setor": "OS/setor", "obs": "observação"}
    mostrar = {"qtd": fmt_qtd, "custo_unitario": brl}
    detalhe = "; ".join(f"{rotulos[c]}: {mostrar.get(c, str)(vistos[c]) or '(vazio)'} → {mostrar.get(c, str)(v) or '(vazio)'}"
                        for c, v in mudou.items())
    with transacao() as con:
        hist = ler_movimentos(con)
        k = linha_mov(hist, id_mov)
        r = hist.loc[k].copy()
        mat, entrada = r["material"], r["movimento"] == "Entrada"
        textos = {c: mudou.get(c, em_linha(r[c])) for c in ("pessoa", "os_setor", "obs")}
        if "qtd" in mudou or "custo_unitario" in mudou:
            est = ler_estoque(con)
            i = linha_material(est, mat)
            saldo, custo = float(est.loc[i, "saldo"]), float(est.loc[i, "custo_medio"])
            qtd = mudou.get("qtd", num_ou_nada(r["qtd"]))
            preco = mudou.get("custo_unitario", num_ou_nada(r["custo_unitario"]))
            meio, custo_meio = desfazer(r, saldo, custo)
            custo_meio = custo_possivel(custo_meio, hist, r, custo)
            final = round(meio + (qtd if entrada else -qtd), 2)
            if final < 0:
                raise ErroEstoque(f"Com essa correção o saldo ficaria negativo ({com_un(final, mat)}). Confira a quantidade.")
            exigir_confirmacao(avisos_mov(mat, entrada, qtd, preco, meio, float(est.loc[i, "minimo"]), custo_meio),
                               bool(ss.get(chaves["confirma"])))
            est.loc[i, "saldo"] = final
            est.loc[i, "custo_medio"] = custo_possivel(
                (custo_com_entrada if entrada else custo_com_saida)(meio, custo_meio, qtd, preco), hist, r, custo, custo_meio, preco)
            hist.loc[k, "estornado"] = "Sim"
            quando = data_br(r["data"])
            textos["obs"] = (re.sub(r"\s*\(correção do lançamento de [^)]*\)$", "", textos["obs"])
                             + f" (correção do lançamento de {quando})").strip()
            certo = nova_linha_mov(mat, r["movimento"], qtd, final, custo_antes=custo_meio,
                                   custo_unitario=preco if entrada else (preco or custo_meio or None), **textos)
            errado = linha_estorno(r, meio, custo, f"Estorno para corrigir o lançamento de {quando}. Motivo: {motivo}")
            novas = [errado, certo]
            if meio < 0:  # parte da entrada já saiu: lança o certo primeiro para o histórico não passar por saldo negativo
                certo["saldo_apos"], errado["saldo_apos"] = round(saldo + qtd, 2), final
                novas = [certo, errado]
            for linha in novas:
                hist = acrescentar(hist, linha)
            gravar_estoque(con, est)
            fim = f" Novo saldo de {sem_md(em_linha(mat))}: {com_un(final, mat)}."
        else:
            for c, v in textos.items():
                hist.loc[k, c] = v
            fim = ""
        gravar_movimentos(con, hist)
        registrar_alteracao(con, "Corrigiu lançamento", em_linha(mat), f"{resumo_mov(r)}. {detalhe}. Motivo: {motivo}")
    return {"msg": "Lançamento corrigido." + fim}


def nome_livre(est: pd.DataFrame, nome: str, menos=None):
    outros = est[est.index != menos] if menos is not None else est
    igual = [m for m in outros["material"].dropna() if chave_nome(m) == chave_nome(nome)]
    if igual:
        raise ErroEstoque(f"Já existe um material chamado **{sem_md(em_linha(igual[0]))}**. Use esse ou escreva um nome diferente.")


@acao_estoque
def cadastrar_material(chaves: dict):
    ss = st.session_state
    exigir_edicao()
    nome = pedir_texto(ss.get(chaves["nome"]), "Escreva o nome do material.")
    saldo, minimo, custo = (round(float(ss.get(chaves[c]) or 0), 2) for c in ("saldo", "minimo", "custo"))
    if min(saldo, minimo, custo) < 0:
        raise ErroEstoque("Saldo, mínimo e custo não podem ser negativos.")
    if not aceita_fracao(nome) and (saldo != int(saldo) or minimo != int(minimo)):
        raise ErroEstoque("Quantidade quebrada só vale para material medido em metro, kg ou litro. "
                      "Coloque **(metro)**, **(kg)** ou **(litro)** no fim do nome, ou use número inteiro.")
    with transacao() as con:
        est = ler_estoque(con)
        nome_livre(est, nome)
        gravar_estoque(con, arrumar_estoque(acrescentar(est, {
            "material": nome, "saldo": saldo, "minimo": minimo, "custo_medio": custo})))
        if saldo:
            gravar_movimentos(con, acrescentar(ler_movimentos(con), nova_linha_mov(
                nome, "Ajuste", saldo, saldo, custo_antes=custo, pessoa=ss["user"]["nome"], obs="Saldo inicial do cadastro")))
        registrar_alteracao(con, "Cadastrou material", nome,
                            f"saldo {fmt_qtd(saldo)}, mínimo {fmt_qtd(minimo)}, custo {brl(custo)}")
    return {"msg": f"{sem_md(nome)} cadastrado."}


@acao_estoque
def editar_material(vistos: dict, chaves: dict):
    """Aplica só o que a pessoa mudou em relação ao que ela viu, em cima do que está no banco agora."""
    ss = st.session_state
    exigir_edicao()
    antigo = vistos["nome"]
    digitado = ss.get(chaves["nome"], antigo)
    nome = antigo if digitado == antigo else pedir_texto(digitado, "O nome do material não pode ficar vazio.")
    novos = {c: ss.get(chaves[c]) for c in ("saldo", "minimo", "custo_medio")}
    novos = {c: vistos[c] if v is None else round(float(v), 2) for c, v in novos.items()}
    mudou = {c: v for c, v in novos.items() if abs(v - vistos[c]) > 0.004}
    if not mudou and nome == antigo:
        raise ErroEstoque("Nada foi mudado neste material.")
    if min(novos.values()) < 0:
        raise ErroEstoque("Saldo, mínimo e custo não podem ser negativos.")
    motivo = pedir_texto(ss.get(chaves["motivo"]), "Escreva o motivo do ajuste de saldo.") if "saldo" in mudou else ""
    escolhidos = [c for c in ("ed_mat", "mov_mat", "ex_mat", "foto_mat") if ss.get(c) == antigo]
    detalhe = []
    with transacao() as con:
        est = ler_estoque(con)
        i = linha_material(est, antigo)
        for c, rotulo in (("saldo", "saldo"), ("custo_medio", "custo médio")):
            if c in mudou and abs(float(est.loc[i, c]) - vistos["bruto"][c]) > 1e-6:
                mostra = brl if c == "custo_medio" else fmt_qtd
                raise ErroEstoque(sem_md(f"O {rotulo} mudou de {mostra(vistos['bruto'][c])} para {mostra(est.loc[i, c])} "
                                 "enquanto você editava. Confira e salve de novo."))
        hist = ler_movimentos(con)
        if nome != antigo:
            nome_livre(est, nome, menos=i)
            est.loc[i, "material"] = nome
            hist.loc[hist["material"] == antigo, "material"] = nome
            fotos = ler(con, "fotos", FOTOS_VAZIO)
            fotos.loc[fotos["material"] == antigo, "material"] = nome
            gravar(con, "fotos", fotos)
            detalhe.append(f"nome: {antigo} → {nome}")
        if "saldo" in mudou:
            saldo = float(est.loc[i, "saldo"])
            hist = acrescentar(hist, nova_linha_mov(
                nome, "Ajuste", round(mudou["saldo"] - saldo, 2), mudou["saldo"], custo_antes=float(est.loc[i, "custo_medio"]),
                pessoa=ss["user"]["nome"], obs=f"Ajuste de saldo: {fmt_qtd(saldo)} → {fmt_qtd(mudou['saldo'])}. Motivo: {motivo}"))
            detalhe.append(f"saldo: {fmt_qtd(saldo)} → {fmt_qtd(mudou['saldo'])} (motivo: {motivo})")
        if "minimo" in mudou:
            detalhe.append(f"mínimo: {fmt_qtd(est.loc[i, 'minimo'])} → {fmt_qtd(mudou['minimo'])}")
        if "custo_medio" in mudou:
            detalhe.append(f"custo médio: {brl(est.loc[i, 'custo_medio'])} → {brl(mudou['custo_medio'])}")
        for c, v in mudou.items():
            est.loc[i, c] = v
        gravar_estoque(con, est)
        gravar_movimentos(con, hist)
        registrar_alteracao(con, "Editou material", em_linha(nome), "; ".join(detalhe))
    return {"msg": f"{sem_md(em_linha(nome))} atualizado.", **dict.fromkeys(escolhidos, nome)}


def apagar_fotos(nomes, em_uso):
    """Apaga arquivos de foto que ninguém mais usa. Arquivo que já sumiu ou está aberto não atrapalha."""
    for nome in set(filter(None, map(em_linha, nomes))) - set(map(em_linha, em_uso)):
        try:
            os.remove(os.path.join(PASTA_FOTOS, os.path.basename(nome)))
        except OSError:
            pass


@acao_estoque
def excluir_material(material: str, saldo_visto: float, chave_confirma: str):
    ss = st.session_state
    exigir_edicao("Administrador")
    if not ss.get(chave_confirma):
        raise ErroEstoque("Marque a caixa de confirmação para excluir.")
    with transacao() as con:
        est = ler_estoque(con)
        i = linha_material(est, material)
        saldo, custo = float(est.loc[i, "saldo"]), float(est.loc[i, "custo_medio"])
        if abs(saldo - saldo_visto) > 0.004:
            raise ErroEstoque(f"O saldo mudou para {com_un(saldo, material)} enquanto você olhava. Confira antes de excluir.")
        minimo = float(est.loc[i, "minimo"])
        gravar_estoque(con, est.drop(index=i))
        if saldo:
            gravar_movimentos(con, acrescentar(ler_movimentos(con), nova_linha_mov(
                material, "Ajuste", -saldo, 0, custo_antes=custo, pessoa=ss["user"]["nome"],
                obs="Saldo baixado: material excluído do estoque", estornado="Exclusão")))
        fotos = ler(con, "fotos", FOTOS_VAZIO)
        ficam = fotos[fotos["material"] != material]
        gravar(con, "fotos", ficam)
        registrar_alteracao(con, "Excluiu material", em_linha(material),
                            f"saldo {fmt_qtd(saldo)}, mínimo {fmt_qtd(minimo)}, custo {brl(custo)}")
    apagar_fotos(fotos["arquivo"], ficam["arquivo"])
    return {"msg": f"{sem_md(em_linha(material))} excluído do estoque. O histórico foi mantido."}


def repetidos(est: pd.DataFrame) -> list:
    """Grupos de linhas com o mesmo nome (sem olhar acento, maiúscula ou espaço)."""
    grupos = est.dropna(subset=["material"]).groupby(est["material"].map(chave_nome)).groups
    return [list(g) for nome, g in grupos.items() if nome and len(g) > 1]


@acao_estoque
def juntar_repetidos(chave_confirma: str):
    ss = st.session_state
    exigir_edicao()
    if not ss.get(chave_confirma):
        raise ErroEstoque("Marque a caixa de confirmação para juntar.")
    with transacao() as con:
        est, hist, fotos = ler_estoque(con), ler_movimentos(con), ler(con, "fotos", FOTOS_VAZIO)
        grupos = repetidos(est)
        for g in grupos:
            sub, nome = est.loc[g], em_linha(est.loc[g[0], "material"])
            pesa = sub[(sub["saldo"] > 0) & (sub["custo_medio"] > 0)]
            custo = ((pesa["saldo"] * pesa["custo_medio"]).sum() / pesa["saldo"].sum() if len(pesa)
                     else sub["custo_medio"].max())
            total = round(float(sub["saldo"].sum()), 2)
            for tabela in (hist, fotos):
                tabela.loc[tabela["material"].isin(sub["material"]), "material"] = nome
            est.loc[g[0], ["material", "saldo", "minimo", "custo_medio"]] = [nome, total, sub["minimo"].max(), custo]
            est = est.drop(index=g[1:])
            registrar_alteracao(con, "Juntou repetidos", nome,
                                "saldos " + " + ".join(fmt_qtd(s) for s in sub["saldo"]) + f" = {fmt_qtd(total)}")
        gravar_estoque(con, est)
        gravar_movimentos(con, hist)
        gravar(con, "fotos", fotos)
    return {"msg": f"{len(grupos)} material(is) repetido(s) juntado(s). Confira o saldo de cada um."}


def notas_para_agir() -> dict:
    """Pendências que saem das notas de entrada ainda não pagas nem recusadas. Usada no Painel e no Estoque."""
    abertas = notas[notas["tipo"].astype(str).str.strip().str.lower().eq("entrada") & ~notas["status"].isin(["Paga", "Recusada"])]
    return {"abertas": abertas,
            "Nota vencendo hoje": abertas[abertas["vencimento"].dt.normalize() == base_ts],
            "Notas aguardando aprovação": abertas[abertas["status"] == "Aguardando aprovação"],
            "Pagamento atrasado": abertas[abertas["vencimento"] < base_ts]}


def pendencias_manuais(p: pd.DataFrame) -> dict:
    das_notas = {chave_nome(x) for x in PEND_DAS_NOTAS}
    qtds = pd.to_numeric(p["qtd"], errors="coerce").fillna(0).clip(lower=0).astype(int)
    saida = dict.fromkeys(PEND_FIXAS, 0)
    for nome, qtd in zip(p["pendencia"].map(em_linha), qtds):
        if nome and chave_nome(nome) not in das_notas:
            nome = next((x for x in saida if chave_nome(x) == chave_nome(nome)), nome)
            saida[nome] = saida.get(nome, 0) + int(qtd)
    return saida


@acao_estoque
def salvar_pendencias(vistos: dict, chaves: dict, k_nova: str, k_qtd: str, k_excluir: str):
    ss = st.session_state
    exigir_edicao()
    mudou = {p: int(ss[c] or 0) for p, c in chaves.items() if c in ss and int(ss[c] or 0) != vistos[p]}
    nova, excluir = em_linha(ss.get(k_nova)), list(ss.get(k_excluir) or [])
    if not mudou and not nova and not excluir:
        raise ErroEstoque("Nada foi mudado nas pendências.")
    with transacao() as con:
        atuais = pendencias_manuais(ler(con, "pendencias", pend_ini))
        if nova and chave_nome(nova) in {chave_nome(x) for x in [*atuais, *PEND_DAS_NOTAS]}:
            raise ErroEstoque(f"A pendência **{sem_md(nova)}** já existe. Mude a quantidade dela em vez de criar outra.")
        for p, q in mudou.items():
            if p in atuais:
                atuais[p] = max(0, q)
        for p in excluir:
            atuais.pop(p, None)
        if nova:
            atuais[nova] = int(ss.get(k_qtd) or 1)
        gravar(con, "pendencias", pd.DataFrame({"pendencia": list(atuais), "qtd": list(atuais.values())}))
        registrar_alteracao(con, "Editou pendências", "Pendências", "; ".join(
            [f"{p}: {vistos[p]} → {q}" for p, q in mudou.items()] + [f"excluiu {p}" for p in excluir]
            + ([f"criou {nova}"] if nova else [])))
    return {"msg": "Pendências salvas."}


def guardar_foto(material: str, arquivo):
    """Troca a foto do material. A antiga só é apagada depois que a nova está gravada."""
    from io import BytesIO
    from PIL import Image
    exigir_edicao()
    dados = arquivo.getvalue()
    try:
        with Image.open(BytesIO(dados)) as im:
            formato = im.format
            im.load()
        if formato not in ("PNG", "JPEG"):
            raise ValueError(formato)
    except Exception:
        raise ErroEstoque("Esse arquivo não abriu como foto. Envie outra imagem em PNG ou JPG.") from None
    os.makedirs(PASTA_FOTOS, exist_ok=True)
    nome = nome_seguro(f"{datetime.now():%Y%m%d%H%M%S%f}_{material}"[:100], "foto.png" if formato == "PNG" else "foto.jpg")
    with open(os.path.join(PASTA_FOTOS, nome), "wb") as f:
        f.write(dados)
    try:
        with transacao() as con:
            linha_material(ler_estoque(con), material)
            fotos = ler(con, "fotos", FOTOS_VAZIO)
            ficam = acrescentar(fotos[fotos["material"] != material], {"material": material, "arquivo": nome})
            gravar(con, "fotos", ficam)
            registrar_alteracao(con, "Guardou foto", em_linha(material), nome)
    except BaseException:
        apagar_fotos([nome], [])
        raise
    apagar_fotos(fotos["arquivo"], ficam["arquivo"])


@acao_estoque
def excluir_foto(id_foto: int):
    exigir_edicao()
    with transacao() as con:
        fotos = ler(con, "fotos", FOTOS_VAZIO)
        ficam = fotos[fotos["id"] != id_foto]
        gravar(con, "fotos", ficam)
        for m in fotos.loc[fotos["id"] == id_foto, "material"]:
            registrar_alteracao(con, "Excluiu foto", em_linha(m))
    apagar_fotos(fotos["arquivo"], ficam["arquivo"])
    return {"msg": "Foto excluída.", "foto_del": None}


def imagem_padrao(material: str) -> str:
    """Nome da imagem ilustrativa que combina com a peça, ou "generico"."""
    nome = f" {re.sub(r'[^a-z0-9]+', ' ', chave_nome(material))} "
    for palavras, imagem in IMAGENS:
        if all(re.search(rf" {p}" if len(p) > 3 else rf" {p} ", nome) for p in palavras.split()):
            return imagem
    return "generico"


@st.cache_data(show_spinner=False, max_entries=600)
def imagem_url(caminho: str, versao: float) -> str:
    """Lê a imagem e devolve pronta para a tela, em tamanho leve. Se não abrir, devolve vazio."""
    from io import BytesIO
    from PIL import Image, ImageOps
    try:
        with Image.open(caminho) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            im.thumbnail((640, 640))
            saida = BytesIO()
            im.save(saida, "JPEG", quality=82)
        return "data:image/jpeg;base64," + base64.b64encode(saida.getvalue()).decode()
    except Exception:
        return ""


def abrir_imagem(pasta: str, nome: str) -> str:
    caminho = os.path.join(pasta, os.path.basename(nome))
    return imagem_url(caminho, os.path.getmtime(caminho)) if os.path.isfile(caminho) else ""


@st.cache_data(show_spinner=False, max_entries=2)
def ilustracoes(versao: float) -> dict:
    """Todas as ilustrações do arquivo imagens_pecas.zip, prontas para a tela."""
    try:
        with zipfile.ZipFile(ARQ_IMAGENS) as z:
            return {n[:-5]: "data:image/webp;base64," + base64.b64encode(z.read(n)).decode() for n in z.namelist() if n.endswith(".webp")}
    except Exception as e:
        print(f"[FluxoDoc] não consegui abrir imagens_pecas.zip: {e!r}")
        return {}


@st.cache_data(show_spinner=False, max_entries=12)
def pagina_3d(nome: str, foto: str, versao: float) -> str:
    """Página com o modelo 3D da peça para girar. Vazio se não houver modelo; se o 3D falhar, fica a imagem."""
    try:
        with zipfile.ZipFile(ARQ_MODELOS) as z:
            modelo = base64.b64encode(z.read(f"{nome}.glb")).decode()
            motor = z.read("visualizador_3d.js").decode("utf-8")
    except Exception as e:
        print(f"[FluxoDoc] sem modelo 3D de {nome}: {e!r}")
        return ""
    return """<!doctype html><html lang="pt-BR" translate="no"><meta charset="utf-8"><style>
html,body{margin:0;height:100%;background:transparent;font:600 13px "Segoe UI",system-ui,sans-serif}
#v{position:relative;height:100%;border-radius:14px;overflow:hidden;background:#e4e8ed}
#v canvas{display:block;cursor:grab;outline-offset:-3px}#v canvas:active{cursor:grabbing}
#foto{position:absolute;inset:0;width:100%;height:100%;object-fit:contain}
#d{position:absolute;left:12px;bottom:14px;color:#334155;background:rgba(255,255,255,.82);padding:6px 11px;border-radius:8px;pointer-events:none}
#b{position:absolute;right:12px;bottom:10px;display:flex;gap:6px}#b[hidden],#d[hidden]{display:none}
#b button{width:36px;height:36px;border:1px solid #cbd5e1;border-radius:8px;background:#fff;color:#1e293b;font:600 18px "Segoe UI",system-ui;cursor:pointer}
#b button:hover{background:#eff6ff;border-color:#60a5fa}#b #volta{width:auto;padding:0 12px;font-size:13px}
</style><div id="v"><img id="foto" src="@FOTO@" alt=""><div id="d" hidden>Arraste para girar</div>
<div id="b" hidden><button id="menos" aria-label="Afastar">&minus;</button><button id="mais" aria-label="Aproximar">+</button><button id="volta">Início</button></div></div>
<script>@MOTOR@</script><script>verPeca("@MODELO@").catch(e=>{console.error(e);document.querySelectorAll("#v canvas").forEach(c=>c.remove());document.getElementById("foto").style.display=""})</script></html>""" \
        .replace("@FOTO@", foto).replace("@MOTOR@", motor).replace("@MODELO@", modelo)


def fotos_guardadas() -> dict:
    f = carregar("fotos", FOTOS_VAZIO)
    return {r.material: (r.id, em_linha(r.arquivo)) for r in f.itertuples()}


def imagem_material(material: str, fotos: dict) -> tuple:
    """(imagem, é foto de verdade?). Sem foto guardada, usa a ilustração do tipo de peça."""
    if material in fotos:
        url = abrir_imagem(PASTA_FOTOS, fotos[material][1])
        if url:
            return url, True
    prontas = ilustracoes(os.path.getmtime(ARQ_IMAGENS)) if os.path.isfile(ARQ_IMAGENS) else {}
    return prontas.get(imagem_padrao(material)) or prontas.get("generico", ""), False


def aviso_nivel(material: str, saldo: float, minimo: float, nivel: str) -> str:
    if saldo < minimo:
        return ("Zerado · faltam " if saldo <= 0 else "Faltam ") + f"{com_un(minimo - saldo, material)} para o mínimo"
    if nivel == "Quase no mínimo":
        return "Está no mínimo" if saldo == minimo else f"Só {com_un(saldo - minimo, material)} acima do mínimo"
    return "Estoque tranquilo"


def estoque_com_nivel() -> pd.DataFrame:
    est = estoque_atual()
    est["nivel"] = [nivel_estoque(s, m) for s, m in zip(est["saldo"], est["minimo"])]
    est["quanto"] = [s / m if m > 0 else 99 for s, m in zip(est["saldo"], est["minimo"])]
    return est


def escolher_filtro(chave: str, valor: str):
    st.session_state[chave] = valor
    st.session_state.pop(f"ver_{chave}", None)


def cartoes_filtro(chave: str, itens: list, colunas: int):
    """Cartões que filtram ao clicar. Cada item: (valor, título, número, explicação, cor). O ícone sai de ICONE_CARTAO."""
    for col, (valor, titulo, numero, texto, cor) in zip(st.columns(colunas), itens):
        ligado = st.session_state.get(chave) == valor
        with col, st.container(key=f"clk_{chave}_{valor}".replace(" ", "_")):
            st.markdown(
                f'<div class="fc{" on" if ligado else ""}" style="--c:{cor}"><div class="t"><span><span class="mi">{ICONE_CARTAO[valor]}</span>{html.escape(titulo)}</span>'
                f'<i>{"mostrando" if ligado else ""}</i></div><div class="n">{numero}</div><small>{html.escape(texto)}</small></div>',
                unsafe_allow_html=True)
            st.button(f"Mostrar {titulo} ({numero})", key=f"b_{chave}_{valor}", on_click=escolher_filtro, args=(chave, valor), **LARGURA)


def galeria(df: pd.DataFrame, chave: str):
    """Materiais em 4 por linha, com imagem. Clicar abre a ficha."""
    ss = st.session_state
    fotos = fotos_guardadas()
    ate = ss.get(f"ver_{chave}", CARDS_POR_VEZ)
    abrir = None
    linhas = list(df.head(ate).itertuples())
    for i in range(0, len(linhas), 4):
        for col, r in zip(st.columns(4), linhas[i:i + 4]):
            url, _ = imagem_material(r.material, fotos)
            cor = COR_NIVEL[r.nivel]
            with col, st.container(key=f"clk_{chave}_card_{r.Index}"):
                st.markdown(
                    '<div class="pc">' + (f'<img src="{url}" alt="" loading="lazy">' if url else '<div class="sem"><span class="mi">inventory_2</span></div>')
                    + f'<div class="c"><div class="nm">{esc_linha(r.material)}</div>'
                    f'<div class="sd"><span><b>{fmt_qtd(r.saldo)}</b> em estoque</span><span>mín. {fmt_qtd(r.minimo)}</span></div>'
                    f'{pill(r.nivel, cor)}<div class="av" style="color:{cor}">{html.escape(aviso_nivel(r.material, r.saldo, r.minimo, r.nivel))}</div>'
                    '</div></div>', unsafe_allow_html=True)
                if st.button(f"Abrir {em_linha(r.material)}", key=f"b_{chave}_card_{r.Index}_{r.material}", **LARGURA):
                    abrir = r.material
    if len(df) > ate:
        st.button(f"Mostrar mais ({len(df) - ate} restantes)", key=f"mais_{chave}", **LARGURA,
                  on_click=ss.__setitem__, args=(f"ver_{chave}", ate + CARDS_POR_VEZ))
    if abrir:
        ficha_material(abrir)


def ir_para(pagina_nova: str, **campos):
    st.session_state["ir_para"] = {"menu": pagina_nova, **campos}
    st.rerun()


@st.dialog("Material", width="large")
def ficha_material(material: str):
    est = estoque_com_nivel()
    achou = est[est["material"] == material]
    if achou.empty:
        st.warning("Esse material não está mais no estoque. Feche e atualize a página.")
        return
    r = achou.iloc[0]
    fotos = fotos_guardadas()
    url, propria = imagem_material(material, fotos)
    cor = COR_NIVEL[r["nivel"]]
    a, b = st.columns([1, 1.15], gap="medium")
    with a:
        pagina = "" if propria or not os.path.isfile(ARQ_MODELOS) else pagina_3d(imagem_padrao(material), url, os.path.getmtime(ARQ_MODELOS))
        if pagina:
            quadro_html(pagina, 480)
        else:
            st.markdown(f'<img class="ft" src="{url}" alt="">' if url else '<div class="ft sem"><span class="mi">inventory_2</span></div>', unsafe_allow_html=True)
        if material in fotos and not propria:
            st.caption("A foto guardada sumiu da pasta ou está com defeito. Envie outra.")
        elif not propria:
            st.caption("Modelo ilustrativo do tipo de peça, não é foto do item.")
    with b:
        st.markdown(f"### {sem_md(em_linha(material))}")
        st.markdown(f'{pill(r["nivel"], cor)}<div style="color:{cor};font-weight:700;margin:8px 0">'
                    f'{html.escape(aviso_nivel(material, r["saldo"], r["minimo"], r["nivel"]))}</div>', unsafe_allow_html=True)
        custo = float(r["custo_medio"])
        dados = [("Em estoque", com_un(r["saldo"], material)), ("Mínimo", com_un(r["minimo"], material)),
                 ("Custo médio", brl(custo) if custo > 0 else "—"), ("Valor em estoque", brl(r["valor_estoque"]) if custo > 0 else "—")]
        st.markdown("".join(f'<div class="linha"><span>{t}</span><b>{html.escape(v)}</b></div>' for t, v in dados), unsafe_allow_html=True)
        paginas = PERMISSOES.get(user["perfil"], [])
        if "Movimentações" in paginas:
            c1, c2 = st.columns(2)
            if c1.button(":material/upload: Dar saída", key="fm_saida", type="primary", **LARGURA):
                ir_para("Movimentações", mov_tipo="Saída", mov_mat=material)
            if c2.button(":material/download: Dar entrada", key="fm_entrada", **LARGURA):
                ir_para("Movimentações", mov_tipo="Entrada", mov_mat=material)
        if "Estoque e pendências" in paginas and user["perfil"] in EDITA_ESTOQUE:
            if st.button(":material/edit: Editar material", key="fm_editar", **LARGURA):
                ir_para("Estoque e pendências", est_acao="Editar", ed_mat=material, est_abrir=True)
    if "Estoque e pendências" in PERMISSOES.get(user["perfil"], []) and user["perfil"] in EDITA_ESTOQUE:
        with st.expander(":material/photo_camera: Colocar foto de verdade" if not propria else ":material/photo_camera: Trocar a foto"):
            n_acao = controle()["n"]
            img = st.file_uploader("Foto (PNG ou JPG)", type=["png", "jpg", "jpeg"], key=f"foto_arq_{n_acao}")
            if st.button("Guardar foto", type="primary", disabled=img is None, key="fm_foto"):
                try:
                    guardar_foto(material, img)
                except ErroEstoque as e:
                    st.error(str(e))
                except Exception as e:
                    print(f"[FluxoDoc] erro ao guardar foto: {e!r}")
                    st.error("Não consegui guardar a foto. Tente de novo e, se continuar, avise o administrador.")
                else:
                    controle()["n"] += 1
                    st.session_state["msg"] = "Foto guardada."
                    st.rerun()
            if material in fotos and st.button("Tirar a foto e voltar para a ilustração", key="fm_tirar"):
                excluir_foto(n_acao, fotos[material][0])
                st.rerun()


def linhas_notas(df: pd.DataFrame, limite: int = 60) -> str:
    """Lista de notas com fornecedor, vencimento, prazo e valor."""
    saida = ""
    for r in df.sort_values("vencimento").head(limite).itertuples():
        if pd.isna(r.vencimento):
            prazo, cor = "Sem vencimento", CINZA
        else:
            d = (r.vencimento.normalize() - base_ts).days
            prazo = f"Vencida há {-d} dia{'s' if d < -1 else ''}" if d < 0 else ("Vence hoje" if d == 0 else f"Vence em {d} dia{'s' if d > 1 else ''}")
            cor = VERMELHO if d <= 0 else (LARANJA if d <= DIAS_AVISO_NOTA else CINZA)
        quando = "" if pd.isna(r.vencimento) else f" · vencimento {r.vencimento:%d/%m/%Y}"
        saida += (f'<div class="linha"><span><b>NF {esc_linha(r.nf)} · {esc_linha(r.fornecedor)}</b><br><small>{esc_linha(r.status)}{quando}</small></span>'
                  f'<span style="text-align:right"><b>{html.escape(brl(r.valor))}</b><br>'
                  f'<span class="badge" style="background:{cor}22;color:{cor}">{prazo}</span></span></div>')
    if len(df) > limite:
        saida += f'<div class="linha"><small>E mais {len(df) - limite}. Veja todas em Notas fiscais.</small></div>'
    return f'<div class="lst">{saida}</div>'


# === AUXILIARES DE NOTAS E USUÁRIOS ===


def iso(v) -> str:
    d = para_data(v)
    return d.strftime("%Y-%m-%d") if pd.notna(d) else ""


def dia(v):
    d = para_data(v)
    return d.date() if pd.notna(d) else None


def dia_br(v) -> str:
    d = para_data(v)
    return d.strftime("%d/%m/%Y") if pd.notna(d) else "sem data"


def dados_nota(r) -> dict:
    d = {c: iso(r[c]) if c in DATAS else limpar(r[c]) for c in COLUNAS if c not in ("id", "valor")}
    valor = pd.to_numeric(r["valor"], errors="coerce")
    return {**d, "valor": round(float(valor), 2) if pd.notna(valor) else 0.0}


def buscar_id(df: pd.DataFrame, ident: int):
    """Marca a linha com esse id. Avisa se outra pessoa já excluiu."""
    onde = pd.to_numeric(df["id"], errors="coerce") == ident
    if not onde.any():
        raise Aviso("Esse registro não existe mais. Outra pessoa pode ter excluído.")
    return onde


def ainda_igual(antes: dict, agora: dict):
    if antes != agora:
        raise Aviso("Outra pessoa mudou esse registro agora há pouco. Nada foi salvo. Confira os dados e tente de novo.")


def tentar_uma_vez(form: str, acao) -> bool:
    """Como tentar(), mas o segundo clique no mesmo formulário não repete a gravação."""
    codigo, salvos = versao(form), formularios_salvos()
    if codigo in salvos:
        return True

    def acao_marcada():
        acao()
        salvos.add(codigo)
    return tentar(acao_marcada)


def abrir_ficha(form: str, dados: dict) -> str:
    """Código dos campos do registro aberto. Se o registro mudou no banco, os campos recarregam."""
    ss = st.session_state
    if versao(form) in formularios_salvos():
        concluir(form, "Alteração salva.")
    if ss.get(f"dados_{form}", dados) != dados:
        ss.pop(f"versao_{form}", None)
        st.warning("Esse registro mudou desde que você abriu. Os campos foram atualizados; confira antes de salvar.")
    ss[f"dados_{form}"] = dados
    return versao(form)


def escolher_id(rotulo: str, ids: list, key: str, texto, dica: str):
    textos = rotulos_unicos(ids, texto)
    escolha_valida(key, ids, list(textos.values()))
    return st.selectbox(rotulo, ids, index=None, key=key, format_func=lambda i: textos.get(i, str(i)), placeholder=dica)


def diferencas(antes: dict, depois: dict) -> str:
    def mostra(c, v):
        return brl(v) if c == "valor" else dia_br(v) if c in DATAS + ["saida", "retorno"] else (str(v) or "vazio")
    return "; ".join(f"{c}: {mostra(c, antes[c])} → {mostra(c, v)}" for c, v in depois.items() if antes[c] != v)


def resumo_nota(d: dict) -> str:
    return f"NF {d['nf']} · {d['fornecedor']} · {brl(d['valor'])} ({d['status'] or 'sem status'})"


def lista_fornecedores(df: pd.DataFrame) -> dict:
    """Fornecedores da lista e das notas, sem repetir por causa de acento ou maiúscula: {nome: categoria}."""
    fixos = {normal(n): (n, c) for n, c in FORNECEDORES.items()}
    achados = dict(fixos)
    for n, c in zip(df["fornecedor"], df["categoria"]):
        if normal(n) and normal(n) not in fixos:
            achados[normal(n)] = (achados.get(normal(n), (" ".join(n.split()),))[0], c)
    return dict(achados[k] for k in sorted(achados))


def data_sugerida(onde, rotulo: str, sugestao: date, key: str):
    """Data que já vem preenchida. Se virar a meia-noite com a tela aberta, o que a pessoa escolheu fica como está
    e o que ela não mexeu passa para o dia novo."""
    ss, antiga = st.session_state, st.session_state.get(f"sugestao_{key}", sugestao)
    if key not in ss or (antiga != sugestao and ss[key] == antiga):
        ss[key] = sugestao
    elif antiga != sugestao:
        ss[key] = ss[key]
    ss[f"sugestao_{key}"] = sugestao
    return onde.date_input(rotulo, format="DD/MM/YYYY", key=key)


def campos_nota(k: str, ini: dict) -> dict:
    """Campos da nota, iguais para lançar e para corrigir."""
    c1, c2 = st.columns(2)
    nf = limpar_nf(c1.text_input("Número da NF*", value=ini.get("nf", ""), placeholder="Ex.: 10501", max_chars=60, key=f"nf_{k}"))
    tipos = ["Entrada", "Saída"]
    tipo = c2.selectbox("Tipo", tipos, key=f"tipo_{k}", index=next(
        (i for i, t in enumerate(tipos) if normal(t) == normal(ini.get("tipo", "Entrada"))), None),
        help="Entrada: compra, conta a pagar. Saída: venda, conta a receber.")

    forns = lista_fornecedores(notas)
    por_nome = {normal(n): n for n in forns}
    f1, f2 = st.columns(2)
    opcoes, atual = list(forns) + [OUTRO_FORN], por_nome.get(normal(ini.get("fornecedor", "")))
    if not ini:
        escolha_valida(f"forn_{k}", opcoes)
    escolhido = f1.selectbox("Fornecedor / cliente*", opcoes, index=opcoes.index(atual) if atual else None,
                             placeholder="Escolha na lista", key=f"forn_{k}")
    fornecedor = escolhido or ""
    if escolhido == OUTRO_FORN:
        digitado = " ".join(f2.text_input("Nome do fornecedor / cliente*", max_chars=120, key=f"outro_{k}").split())
        fornecedor = por_nome.get(normal(digitado), digitado)
        if digitado and fornecedor in forns:
            f2.caption(f"Já cadastrado: vai usar {md(fornecedor)}.")

    d1, d2, d3 = st.columns(3)
    novo = not ini
    if novo:
        emi = data_sugerida(d1, "Emissão", base, f"emi_{k}")
        rec = data_sugerida(d2, "Recebimento", base, f"rec_{k}")
        venc = data_sugerida(d3, "Vencimento", base + timedelta(days=30), f"venc_{k}")
    else:
        emi = d1.date_input("Emissão", value=dia(ini["emissao"]), format="DD/MM/YYYY", key=f"emi_{k}")
        rec = d2.date_input("Recebimento", value=dia(ini["recebimento"]), format="DD/MM/YYYY", key=f"rec_{k}")
        venc = d3.date_input("Vencimento", value=dia(ini["vencimento"]), format="DD/MM/YYYY", key=f"venc_{k}")

    v1, v2 = st.columns(2)
    valor = v1.number_input("Valor (R$)*", min_value=0.0, max_value=VALOR_MAX, step=50.0, format="%.2f",
                            value=min(max(ini.get("valor", 0.0), 0.0), VALOR_MAX), key=f"valor_{k}") or 0.0
    if valor:
        v1.caption(f"Confira: {md(brl(valor))}")
    # A chave muda com o fornecedor, então a categoria acompanha a escolha
    sugerida = ini.get("categoria") if ini and fornecedor == atual else forns.get(fornecedor)
    cats = CATEGORIAS + ([sugerida] if sugerida and sugerida not in CATEGORIAS else [])
    cat = v2.selectbox("Categoria*", cats, index=cats.index(sugerida) if sugerida else None,
                       placeholder="Escolha a categoria", key=f"cat_{k}_{normal(fornecedor) if fornecedor in forns else ''}")
    return {"nf": nf, "tipo": tipo or "", "fornecedor": fornecedor, "categoria": cat or "", "emissao": iso(emi),
            "recebimento": iso(rec), "vencimento": iso(venc), "valor": round(float(valor), 2)}


def notas_iguais(todas: pd.DataFrame, d: dict, ident=None) -> pd.DataFrame:
    """Notas com o mesmo número (menos ela mesma)."""
    if not chave_nf(d["nf"]):
        return todas.iloc[:0]
    return todas[(todas["nf"].map(chave_nf) == chave_nf(d["nf"])) & (pd.to_numeric(todas["id"], errors="coerce") != ident)]


def avisos_nota(d: dict):
    """Coisas estranhas que podem estar certas: avisa, mas deixa salvar."""
    recados = []
    if d["emissao"] and d["emissao"] < iso(base - timedelta(days=365)):
        recados.append("a emissão tem mais de um ano")
    if d["vencimento"] and d["vencimento"] < iso(base):
        recados.append("o vencimento já passou")
    if d["vencimento"] and d["vencimento"] > iso(base + timedelta(days=365)):
        recados.append("o vencimento é daqui a mais de um ano")
    if recados:
        st.warning("Confira: " + "; ".join(recados) + ".")


def validar_nota(d: dict, todas: pd.DataFrame, antes: dict | None = None, ident=None):
    antes, erros, hoje = antes or {}, [], iso(date.today())
    if not re.search(r"\d", d["nf"]):
        erros.append("Digite o número da NF.")
    if not d["tipo"]:
        erros.append("Escolha o tipo: Entrada ou Saída.")
    if not normal(d["fornecedor"]) or d["fornecedor"] == OUTRO_FORN:
        erros.append("Escolha o fornecedor / cliente ou digite o nome dele.")
    elif normal(d["fornecedor"]) == normal(OUTRO_FORN):
        erros.append("Digite o nome de verdade do fornecedor / cliente.")
    if not d["categoria"]:
        erros.append("Escolha a categoria.")
    if d["valor"] <= 0:
        erros.append("Digite um valor maior que zero.")
    if not (d["emissao"] and d["recebimento"] and d["vencimento"]):
        erros.append("Preencha as três datas.")
    else:
        # Nota antiga com data futura pode ser corrigida nos outros campos
        if d["emissao"] > hoje and d["emissao"] != antes.get("emissao"):
            erros.append("A emissão está no futuro. Corrija a data.")
        if d["recebimento"] > hoje and d["recebimento"] != antes.get("recebimento"):
            erros.append("O recebimento está no futuro. Use a data em que chegou de verdade.")
        if d["recebimento"] < d["emissao"]:
            erros.append("O recebimento está antes da emissão. Confira as duas datas.")
        if d["vencimento"] < d["emissao"]:
            erros.append("O vencimento está antes da emissão. Confira as duas datas.")
    if not antes or (chave_nf(d["nf"]), normal(d["fornecedor"])) != (chave_nf(antes["nf"]), normal(antes["fornecedor"])):
        iguais = notas_iguais(todas, d, ident)
        iguais = iguais[iguais["fornecedor"].map(normal) == normal(d["fornecedor"])]
        if len(iguais):
            erros.append(f"Essa nota já está lançada: {md(resumo_nota(dados_nota(iguais.iloc[0])))}. "
                         "Para corrigir, abra a nota em Notas fiscais.")
    if erros:
        raise Aviso("Nada foi salvo ainda. Falta acertar:\n\n" + "\n".join(f"- {e}" for e in erros))


def anexar(con, ident: int, d: dict, nome: str):
    arqs = ler(con, "arquivos", ARQ_VAZIO)
    gravar(con, "arquivos", acrescentar(arqs, {
        "nf": d["nf"], "recebimento": d["recebimento"], "arquivo": nome, "nota_id": ident}))
    registrar_alteracao(con, "Arquivo anexado", f"NF {d['nf']} · {d['fornecedor']}", nome)


def tirar_arquivo(pasta: str, nome: str):
    """O arquivo excluído sai da tela, mas fica guardado na pasta 'excluidos'."""
    origem = os.path.join(pasta, os.path.basename(limpar(nome)))
    if limpar(nome) and os.path.isfile(origem):
        try:
            os.makedirs(os.path.join(pasta, "excluidos"), exist_ok=True)
            os.replace(origem, os.path.join(pasta, "excluidos", os.path.basename(origem)))
        except OSError:
            pass


def baixar_arquivo(pasta: str, nome: str, key: str):
    nome = os.path.basename(limpar(nome))
    try:
        with open(os.path.join(pasta, nome), "rb") as f:
            st.download_button(":material/download: Baixar arquivo", f.read(), file_name=nome, key=key)
    except OSError:
        st.warning(f"O arquivo {md(nome)} não está mais na pasta {md(os.path.basename(pasta))} do computador. "
                   "Se tiver outra cópia, anexe de novo.")


def lancar_nota(d: dict, status: str, arquivo):
    nome = ""
    with closing(conectar()) as con:  # confere antes, para não gravar arquivo à toa
        validar_nota(d, ler(con, "notas", NOTAS_VAZIO))
    if arquivo is not None:
        nome = guardar_arquivo(d["nf"], para_data(d["recebimento"]), arquivo)
    with desfaz_arquivo(PASTA, nome), transacao() as con:
        quem = exigir(con, "Administrador", "Manutenção")
        todas = ler(con, "notas", NOTAS_VAZIO)
        validar_nota(d, todas)
        d = {**d, "status": status if quem["perfil"] == "Administrador" and status in STATUS else STATUS[0]}
        ident = novo_id(todas)
        gravar(con, "notas", acrescentar(todas, d))
        registrar_alteracao(con, "Nota lançada", f"NF {d['nf']} · {d['fornecedor']}", f"{d['tipo']} · {brl(d['valor'])} · {d['status']}")
        if nome:
            anexar(con, ident, d, nome)


def corrigir_nota(ident: int, antes: dict, d: dict):
    with transacao() as con:
        quem = exigir(con, "Administrador", "Manutenção")
        todas = ler(con, "notas", NOTAS_VAZIO)
        onde = buscar_id(todas, ident)
        ainda_igual(antes, dados_nota(todas[onde].iloc[0]))
        if quem["perfil"] != "Administrador":
            if antes["status"] == "Paga":
                raise Aviso("Essa nota já foi paga. Só o administrador pode corrigir.")
            d = {**d, "status": STATUS[0]}
        mudou = diferencas(antes, {c: v for c, v in d.items() if c != "status"})
        if not mudou:
            raise Aviso("Nada foi mudado nessa nota.")
        validar_nota(d, todas, antes, ident)
        arqs = ler(con, "arquivos", ARQ_VAZIO)
        dela = arquivos_da_nota(arqs, todas) == ident
        if dela.any():
            gravar(con, "arquivos", mudar(arqs, dela, {"nota_id": ident, "nf": d["nf"], "recebimento": d["recebimento"]}))
        gravar(con, "notas", mudar(todas, onde, d))
        registrar_alteracao(con, "Nota corrigida", f"NF {antes['nf']} · {antes['fornecedor']}", diferencas(antes, d))


def status_possiveis(perfil: str, atual: str) -> list:
    if perfil == "Administrador":
        return [s for s in STATUS if s != atual and not (s == "Paga" and atual == "Recusada")]
    return ["Paga"] if perfil == "Manutenção" and atual == "Aprovada" else []


def mudar_status(ident: int, antes: dict, novo: str):
    with transacao() as con:
        quem = exigir(con, "Administrador", "Manutenção")
        todas = ler(con, "notas", NOTAS_VAZIO)
        onde = buscar_id(todas, ident)
        ainda_igual(antes, dados_nota(todas[onde].iloc[0]))
        if novo not in status_possiveis(quem["perfil"], antes["status"]):
            raise Aviso("Seu perfil não pode fazer essa mudança de status. Peça ao administrador.")
        gravar(con, "notas", mudar(todas, onde, {"status": novo}))
        registrar_alteracao(con, "Status da nota", f"NF {antes['nf']} · {antes['fornecedor']}", f"{antes['status'] or 'vazio'} → {novo}")


def anexar_depois(ident: int, arquivo):
    if arquivo is None:
        raise Aviso("Escolha o arquivo antes de anexar.")
    with closing(conectar()) as con:
        todas = ler(con, "notas", NOTAS_VAZIO)
        d = dados_nota(todas[buscar_id(todas, ident)].iloc[0])
    nome = guardar_arquivo(d["nf"], para_data(d["recebimento"] or date.today()), arquivo)
    with desfaz_arquivo(PASTA, nome), transacao() as con:
        exigir(con, "Administrador", "Manutenção")
        todas = ler(con, "notas", NOTAS_VAZIO)
        anexar(con, ident, dados_nota(todas[buscar_id(todas, ident)].iloc[0]), nome)


def excluir_nota(ident: int, antes: dict):
    with transacao() as con:
        exigir(con, "Administrador")
        todas = ler(con, "notas", NOTAS_VAZIO)
        onde = buscar_id(todas, ident)
        ainda_igual(antes, dados_nota(todas[onde].iloc[0]))
        arqs = ler(con, "arquivos", ARQ_VAZIO)
        dela = arquivos_da_nota(arqs, todas) == ident
        soltos = set(arqs[dela]["arquivo"]) - set(arqs[~dela]["arquivo"])
        gravar(con, "arquivos", arqs[~dela])
        gravar(con, "notas", todas[~onde])
        registrar_alteracao(con, "Nota excluída", f"NF {antes['nf']} · {antes['fornecedor']}",
                            "; ".join(f"{c}: {v}" for c, v in antes.items()))
    for nome in soltos:
        tirar_arquivo(PASTA, nome)


def excluir_anexo(ident: int):
    with transacao() as con:
        exigir(con, "Administrador", "Manutenção")
        arqs = ler(con, "arquivos", ARQ_VAZIO)
        onde = buscar_id(arqs, ident)
        r = arqs[onde].iloc[0]
        usado = r["arquivo"] in set(arqs[~onde]["arquivo"])
        gravar(con, "arquivos", arqs[~onde])
        registrar_alteracao(con, "Arquivo excluído", f"NF {limpar(r['nf'])}", limpar(r["arquivo"]))
    if not usado:
        tirar_arquivo(PASTA, r["arquivo"])


def confere_admins(todos: pd.DataFrame):
    if not (todos["perfil"] == "Administrador").any():
        raise Aviso("Precisa existir pelo menos um Administrador. Passe outra pessoa para Administrador antes.")


def alterar_usuario(login: str, nome: str, perfil: str):
    nome = " ".join(nome.split())
    if not nome or perfil not in PERMISSOES:
        raise Aviso("Preencha o nome e escolha o perfil.")
    with transacao() as con:
        exigir(con, "Administrador")
        todos = ler(con, "usuarios", USR_VAZIO)
        onde = todos["usuario"] == login
        if not onde.any():
            raise Aviso("Esse usuário não existe mais.")
        antes = {c: limpar(todos[onde].iloc[0][c]) for c in ("nome", "perfil")}
        mudou = diferencas(antes, {"nome": nome, "perfil": perfil})
        if not mudou:
            raise Aviso("Nada foi mudado nesse usuário.")
        if normal(nome) != normal(antes["nome"]) and normal(nome) in set(todos[~onde]["nome"].map(normal)):
            raise Aviso("Já existe uma pessoa com esse nome. Acrescente um sobrenome para não confundir no histórico.")
        todos = mudar(todos, onde, {"nome": nome, "perfil": perfil})
        confere_admins(todos)
        gravar(con, "usuarios", todos)
        registrar_alteracao(con, "Usuário alterado", login, mudou)


def excluir_usuario(login: str):
    with transacao() as con:
        quem = exigir(con, "Administrador")
        todos = ler(con, "usuarios", USR_VAZIO)
        onde = todos["usuario"] == login
        if login == quem["usuario"]:
            raise Aviso("Você não pode excluir o seu próprio usuário.")
        if not onde.any():
            raise Aviso("Esse usuário não existe mais.")
        confere_admins(todos[~onde])
        r = todos[onde].iloc[0]
        gravar(con, "usuarios", todos[~onde])
        registrar_alteracao(con, "Usuário excluído", login, f"{limpar(r['nome'])} · {limpar(r['perfil'])}")


bloquear_tradutor()

if pagina == "Painel":
    st.markdown(FD_CSS + CARD_CSS, unsafe_allow_html=True)
    ss = st.session_state
    primeiro = html.escape((user["nome"].split() or [""])[0])
    st.markdown(f'<div class="ola">Olá, {primeiro}</div><div class="sub">{base:%d/%m/%Y} · Clique num cartão para ver a lista</div>', unsafe_allow_html=True)
    entradas = notas[notas["tipo"].astype(str).str.strip().str.lower().eq("entrada")].copy()
    agir = notas_para_agir()
    a_pagar = agir["abertas"]
    vencem = a_pagar[(a_pagar["vencimento"] >= base_ts) & (a_pagar["vencimento"] < base_ts + timedelta(days=DIAS_AVISO_NOTA + 1))]
    est = estoque_com_nivel()
    valor_estoque = float(est["valor_estoque"].sum())
    sem_custo = int(((est["saldo"] > 0) & (est["custo_medio"] <= 0)).sum())
    n_nivel = {n: int((est["nivel"] == n).sum()) for n in NIVEIS}
    c_est = [("Crítico", "Crítico", n_nivel["Crítico"], "Menos da metade", COR_NIVEL["Crítico"]),
             ("Baixo", "Baixo", n_nivel["Baixo"], "Já passou do mínimo", COR_NIVEL["Baixo"]),
             ("Quase no mínimo", "Quase no mínimo", n_nivel["Quase no mínimo"], "Compre antes de faltar", COR_NIVEL["Quase no mínimo"]),
             ("OK", "OK", n_nivel["OK"], "Estoque tranquilo", COR_NIVEL["OK"])]
    c_doc = [("Vencidas", "Notas vencidas", len(agir["Pagamento atrasado"]), "Já passaram do vencimento", VERMELHO),
             ("A vencer", f"Vencem em {DIAS_AVISO_NOTA} dias", len(vencem), "Contando as de hoje", COR_NIVEL["Quase no mínimo"]),
             ("Aprovar", "Aguardando aprovação", len(agir["Notas aguardando aprovação"]), "O administrador decide", AZUL)]
    if ss.get("painel_ver") not in {c[0] for c in c_est + c_doc}:
        ss["painel_ver"] = next((c[0] for c in c_est[:3] + c_doc if c[2]), "OK")
    st.markdown('<div class="sec"><span class="mi">inventory_2</span>Materiais</div>', unsafe_allow_html=True)
    cartoes_filtro("painel_ver", c_est, 4)
    st.markdown('<div class="sec"><span class="mi">receipt_long</span>Notas fiscais</div>', unsafe_allow_html=True)
    cartoes_filtro("painel_ver", c_doc, 3)

    ver = ss["painel_ver"]
    titulo_ver, qtd_ver = next((c[1], c[2]) for c in c_est + c_doc if c[0] == ver)
    st.markdown(f"### :material/{ICONE_CARTAO[ver]}: {titulo_ver} · {qtd_ver}")
    if not qtd_ver:
        st.success("Nada aqui. Tudo em dia.")
    elif ver in NIVEIS:
        galeria(est[est["nivel"] == ver].sort_values(["quanto", "material"]), "painel_ver")
    else:
        lista = {"Vencidas": agir["Pagamento atrasado"], "A vencer": vencem, "Aprovar": agir["Notas aguardando aprovação"]}[ver]
        st.caption(f"Total: {brl(lista['valor'].sum())}")
        st.markdown(linhas_notas(lista), unsafe_allow_html=True)

    st.divider()
    left, right = st.columns(2, gap="medium")
    with left:
        with st.container(border=True):
            st.markdown("**:material/payments: Onde está o valor do almoxarifado?**")
            st.metric("Valor estimado em estoque", brl(valor_estoque))
            if sem_custo:
                st.caption(f"{sem_custo} materiais com saldo estão sem custo e não entram nessa conta.")
            if valor_estoque > 0:
                comp = est.groupby("material")["valor_estoque"].sum().sort_values(ascending=False).head(6)
                comp = comp[comp > 0]
                fig_val = go.Figure(go.Bar(x=comp.values, y=[html.escape(em_linha(m), quote=False) for m in comp.index], orientation="h", marker_color=AZUL,
                                         text=[brl(v) for v in comp.values], textposition="auto"))
                fig_val.update_layout(height=250, margin=dict(l=5, r=5, t=5, b=5), paper_bgcolor="rgba(0,0,0,0)",
                                      plot_bgcolor="rgba(0,0,0,0)", xaxis=dict(visible=False),
                                      yaxis=dict(autorange="reversed", type="category"))
                st.plotly_chart(fig_val, **LARGURA)
            else:
                st.caption("O gráfico aparece quando houver material com saldo e custo.")
    with right:
        with st.container(border=True):
            st.markdown("**:material/bar_chart: Compras recebidas por mês**")
            periodo = pd.period_range(base_ts.to_period("M") - 5, periods=6, freq="M")
            serie = entradas[(entradas["status"] != "Recusada") & (entradas["recebimento"] < base_ts + timedelta(days=1))]
            valores = serie.groupby(serie["recebimento"].dt.to_period("M"))["valor"].sum().reindex(periodo, fill_value=0)
            if (valores > 0).any():
                rotulos = [f"{MESES[x.month - 1]}/{str(x.year)[2:]}" for x in periodo]
                fig_comp = go.Figure(go.Bar(x=rotulos, y=valores.values, marker_color=VERDE,
                                          text=[f"R$ {v/1000:.0f}k" if v >= 1000 else brl(v) for v in valores.values],
                                          textposition="outside"))
                fig_comp.update_layout(height=290, margin=dict(l=5, r=5, t=24, b=5), paper_bgcolor="rgba(0,0,0,0)",
                                       plot_bgcolor="rgba(0,0,0,0)", yaxis=dict(gridcolor="rgba(148,163,184,.18)", tickprefix="R$ "))
                st.plotly_chart(fig_comp, **LARGURA)
            else:
                st.caption("Nenhuma compra recebida nos últimos 6 meses.")
            st.caption(f"Em aberto para pagar: {brl(a_pagar['valor'].sum())} em {len(a_pagar)} notas.")
            st.caption("Notas de entrada recebidas até hoje. Recusadas e recebimentos futuros não entram.")

elif pagina == "Estoque e pendências":
    st.markdown(FD_CSS + CARD_CSS, unsafe_allow_html=True)
    mostrar_erro()
    ss = st.session_state
    n_acao = controle()["n"]
    est_db = estoque_com_nivel().sort_values("material", key=lambda c: c.map(ordem_alfabetica), kind="stable")
    nomes_e = list(dict.fromkeys(est_db["material"]))
    agir = notas_para_agir()
    manuais = pendencias_manuais(pend)
    qtd_pend = {**{p: len(agir[p]) for p in PEND_DAS_NOTAS}, **manuais}
    n_nivel = {n: int((est_db["nivel"] == n).sum()) for n in NIVEIS}

    st.title("Estoque e Pendências")
    faltam = len(pecas_faltando(est_db)) if user["perfil"] == "Administrador" else 0
    if faltam:
        st.button(f":material/library_add: Carregar catálogo de peças ({faltam} itens com valores fictícios)", on_click=carregar_catalogo,
                  args=(n_acao,), key=f"catalogo_{n_acao}", **LARGURA)

    grupos_rep = repetidos(est_db)
    if grupos_rep:
        with st.container(border=True):
            st.warning("Há material cadastrado mais de uma vez: " + "; ".join(
                " + ".join(f"**{sem_md(em_linha(m))}** ({fmt_qtd(s)})" for m, s in zip(est_db.loc[g, "material"], est_db.loc[g, "saldo"]))
                for g in grupos_rep) + ". Juntar soma os saldos e mantém o histórico.")
            st.checkbox("Confirmo que são o mesmo material", key=f"rep_ok_{n_acao}")
            st.button("Juntar repetidos", key=f"rep_{n_acao}", on_click=juntar_repetidos, args=(n_acao, f"rep_ok_{n_acao}"))

    aba_mat, aba_pend = st.tabs([":material/inventory_2: Materiais", f":material/assignment_late: Pendências ({sum(qtd_pend.values())})"])
    with aba_mat:
        if ss.get("est_ver") not in ["Todos", *NIVEIS]:
            ss["est_ver"] = "Todos"
        cartoes_filtro("est_ver", [("Todos", "Todos", len(est_db), "Materiais cadastrados", AZUL),
                                   ("Crítico", "Crítico", n_nivel["Crítico"], "Menos da metade", COR_NIVEL["Crítico"]),
                                   ("Baixo", "Baixo", n_nivel["Baixo"], "Já passou do mínimo", COR_NIVEL["Baixo"]),
                                   ("Quase no mínimo", "Quase", n_nivel["Quase no mínimo"], "Compre antes de faltar", COR_NIVEL["Quase no mínimo"]),
                                   ("OK", "OK", n_nivel["OK"], "Estoque tranquilo", COR_NIVEL["OK"])], 5)
        t1, t2, t3 = st.columns([3, 1.4, 1.2], vertical_alignment="bottom")
        busca = t1.text_input("Procurar peça", placeholder="Digite parte do nome. Ex.: rolamento", key="est_busca")
        modo = t2.radio("Ver como", ["Fotos", "Lista"], horizontal=True, key="est_modo")
        vis = est_db if ss["est_ver"] == "Todos" else est_db[est_db["nivel"] == ss["est_ver"]].sort_values("quanto", kind="stable")
        if busca.strip():
            vis = vis[vis["material"].map(chave_nome).str.contains(chave_nome(busca), na=False, regex=False)]
        t3.download_button(":material/download: Exportar", vis.drop(columns="quanto").to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
                           "estoque.csv", "text/csv", help="Baixa só o que está aparecendo", **LARGURA)
        with st.expander(":material/edit: Cadastrar ou editar material", expanded=not len(est_db) or bool(ss.pop("est_abrir", False))):
            acoes = ["Editar", "Cadastrar novo"] + (["Excluir"] if user["perfil"] == "Administrador" else [])
            acao = st.radio("O que você quer fazer?", acoes, index=0 if len(est_db) else 1, horizontal=True, key="est_acao")
            if acao == "Cadastrar novo":
                ch = {c: f"cad_{c}_{n_acao}" for c in ("nome", "custo")}
                st.text_input("Nome do material", key=ch["nome"], max_chars=120, placeholder='Ex.: Parafuso sextavado M10 x 40')
                novo_nome = em_linha(ss.get(ch["nome"]))
                fr = aceita_fracao(novo_nome)
                ch["saldo"], ch["minimo"] = f"cad_saldo_{fr}_{n_acao}", f"cad_minimo_{fr}_{n_acao}"
                c1, c2, c3 = st.columns(3)
                campo_qtd(c1, "Saldo inicial", fr, 0, key=ch["saldo"])
                campo_qtd(c2, "Mínimo", fr, 0, key=ch["minimo"])
                c3.number_input("Custo unitário (R$)", min_value=0.0, max_value=MAX_CUSTO, step=1.0, format="%.2f", key=ch["custo"])
                st.caption("Medido em metro, kg ou litro? Termine o nome com (metro), (kg) ou (litro) para aceitar quantidade quebrada.")
                st.button("Cadastrar material", type="primary", key=f"cad_ok_{n_acao}", on_click=cadastrar_material, args=(n_acao, ch))
            elif not nomes_e:
                st.info("Ainda não há material cadastrado. Escolha **Cadastrar novo**.")
            elif acao == "Editar":
                escolha_valida("ed_mat", nomes_e)
                mat_e = st.selectbox("Material", nomes_e, index=None, placeholder="Escolha o material", key="ed_mat")
                if mat_e:
                    le = est_db[est_db["material"] == mat_e].iloc[0]
                    bruto = {c: float(le[c]) for c in ("saldo", "minimo", "custo_medio")}
                    vistos = {"nome": mat_e, "bruto": bruto, **{c: round(v, 2) for c, v in bruto.items()}}
                    # A chave leva o valor do banco: se outra pessoa mudar o material, o campo mostra o valor novo
                    ch = {"nome": f"ed_nome_{mat_e}_{n_acao}", "motivo": f"ed_motivo_{mat_e}_{n_acao}",
                          **{c: f"ed_{c}_{mat_e}_{bruto[c]}_{n_acao}" for c in bruto}}
                    fr = aceita_fracao(mat_e, vistos["saldo"], vistos["minimo"])
                    st.text_input("Nome", value=mat_e, max_chars=max(120, len(mat_e)), key=ch["nome"])
                    c1, c2, c3 = st.columns(3)
                    s_novo = campo_qtd(c1, "Saldo contado", fr, vistos["saldo"], key=ch["saldo"])
                    campo_qtd(c2, "Mínimo", fr, vistos["minimo"], key=ch["minimo"])
                    c3.number_input("Custo médio (R$)", min_value=0.0, max_value=max(MAX_CUSTO, vistos["custo_medio"]), step=1.0,
                                    format="%.2f", value=max(0.0, vistos["custo_medio"]), key=ch["custo_medio"])
                    dif = round(float(s_novo) - vistos["saldo"], 2)
                    if dif:
                        st.info(f"O saldo vai de {com_un(vistos['saldo'], mat_e)} para {com_un(s_novo, mat_e)}. "
                                f"Fica no histórico como **Ajuste** de {'+' if dif > 0 else ''}{fmt_qtd(dif)}.")
                        st.text_input("Motivo do ajuste*", placeholder="Ex.: contagem do estoque", max_chars=200, key=ch["motivo"])
                    else:
                        st.caption("Chegou ou saiu material? Use **Movimentações**. Aqui o saldo só muda por erro de contagem.")
                    st.button("Salvar material", type="primary", key=f"ed_ok_{n_acao}", on_click=editar_material, args=(n_acao, vistos, ch))
            else:
                escolha_valida("ex_mat", nomes_e)
                mat_x = st.selectbox("Material", nomes_e, index=None, placeholder="Escolha o material", key="ex_mat")
                if mat_x:
                    saldo_x = float(est_db.loc[est_db["material"] == mat_x, "saldo"].iloc[0])
                    with leitura() as con:
                        n_movs = int((ler_movimentos(con)["material"] == mat_x).sum())
                    st.warning(f"**{sem_md(em_linha(mat_x))}** tem saldo de {com_un(saldo_x, mat_x)} e {n_movs} lançamento(s). "
                               "Ao excluir, ele sai do estoque e a foto é apagada. O histórico continua guardado. "
                               "Se o nome está errado, use **Editar**.")
                    k_ex = f"ex_ok_{mat_x}_{saldo_x}_{n_acao}"
                    certeza = st.checkbox("Tenho certeza de que quero excluir", key=k_ex)
                    st.button(":material/delete: Excluir material", disabled=not certeza, key=f"ex_{n_acao}", on_click=excluir_material,
                              args=(n_acao, mat_x, saldo_x, k_ex))
        st.caption(f"Mostrando {len(vis)} de {len(est_db)} materiais. Clique na peça para abrir.")
        if vis.empty:
            st.info("Nenhum material encontrado. Mude a busca ou o filtro." if len(est_db)
                    else "Nenhum material cadastrado ainda. Use o quadro acima para cadastrar o primeiro.")
        elif modo == "Fotos":
            galeria(vis, "est_ver")
        else:
            linhas = "".join(
                f"<tr><td><b>{esc_linha(r.material)}</b></td><td class='n'>{fmt_qtd(r.saldo)}</td>"
                f"<td class='n'>{fmt_qtd(r.minimo)}</td><td class='n'>{brl(r.custo_medio) if r.custo_medio > 0 else '—'}</td>"
                f"<td class='n'>{brl(r.valor_estoque) if r.custo_medio > 0 else '—'}</td>"
                f"<td>{barra_nivel(r.saldo, r.minimo, COR_NIVEL[r.nivel])}</td>"
                f"<td>{pill(r.nivel, COR_NIVEL[r.nivel])}</td></tr>"
                for r in vis.itertuples()
            )
            st.markdown(
                '<div class="fd-card"><div style="max-height:620px;overflow:auto"><table class="fd-tab"><thead><tr><th>Material</th>'
                '<th class="n">Saldo</th><th class="n">Mínimo</th><th class="n">Custo médio</th><th class="n">Valor em estoque</th>'
                f'<th>Nível</th><th>Status</th></tr></thead><tbody>{linhas}</tbody></table></div></div>',
                unsafe_allow_html=True,
            )
    with aba_pend:
        st.caption("Clique numa pendência para ver o que está nela.")
        for p in sorted(qtd_pend, key=lambda p: (qtd_pend[p] == 0, PEND_SEV.get(p, ("#3b82f6",))[0] != "#ef4444")):
            cor, sev = PEND_SEV.get(p, ("#3b82f6", "Pendência"))
            bola = ":material/check_circle:" if not qtd_pend[p] else {"#ef4444": ":material/error:", "#f59e0b": ":material/warning:"}.get(cor, ":material/info:")
            with st.expander(f"{bola} {sem_md(p)} · {qtd_pend[p]} — {sev if qtd_pend[p] else 'Em dia'}"):
                if p not in PEND_DAS_NOTAS:
                    st.caption("Esse número é preenchido à mão. Mude em **Editar pendências preenchidas à mão**, logo abaixo.")
                elif qtd_pend[p]:
                    st.markdown(linhas_notas(agir[p]), unsafe_allow_html=True)
                else:
                    st.caption("Nenhuma nota nessa situação.")
        with st.expander(":material/edit: Editar pendências preenchidas à mão"):
            ch_p = {p: f"pend_{p}_{q}_{n_acao}" for p, q in manuais.items()}
            for p, q in manuais.items():
                st.number_input(sem_md(p), min_value=0, max_value=max(9999, q), step=1, value=q, key=ch_p[p])
            c1, c2 = st.columns([2.2, 1])
            c1.text_input("Nova pendência (opcional)", max_chars=80, key=f"pn_{n_acao}")
            c2.number_input("Quantidade", min_value=1, max_value=9999, step=1, key=f"pq_{n_acao}")
            extras = [p for p in manuais if p not in PEND_FIXAS]
            if extras:
                st.multiselect("Excluir pendências", extras, placeholder="Escolha as que não usa mais", key=f"px_{n_acao}")
            st.button("Salvar pendências", type="primary", key=f"pend_ok_{n_acao}", on_click=salvar_pendencias,
                      args=(n_acao, manuais, ch_p, f"pn_{n_acao}", f"pq_{n_acao}", f"px_{n_acao}"))

elif pagina == "Movimentações":
    st.markdown(FD_CSS, unsafe_allow_html=True)
    st.title("Movimentações")
    st.caption("Registre entradas e saídas de material e acompanhe o histórico")
    mostrar_erro()
    ss = st.session_state
    n_acao = controle()["n"]

    est_m = estoque_atual()
    nomes = sorted(dict.fromkeys(est_m["material"]), key=ordem_alfabetica)
    if not nomes:
        st.info("Cadastre materiais em **Estoque e pendências** antes de registrar movimentações.")
    else:
        ss.setdefault("mov_tipo", "Saída")
        ss.setdefault("mov_qtd", 1)
        ss.setdefault("mov_preco", 0.0)
        ss.setdefault("mov_os", "")
        ss.setdefault("mov_obs", "")
        ss.setdefault("mov_pessoa_outra", "")
        tipo = ss["mov_tipo"]
        entrada = tipo == "Entrada"
        cor_t = "#10b981" if entrada else "#3b82f6"

        b1, b2 = st.columns(2)
        b1.button(":material/upload: SAÍDA de material", key="tipo_saida", **LARGURA,
                  type="secondary" if entrada else "primary", on_click=escolher_tipo, args=("Saída",))
        b2.button(":material/download: ENTRADA de material", key="tipo_entrada", **LARGURA,
                  type="primary" if entrada else "secondary", on_click=escolher_tipo, args=("Entrada",))
        st.markdown(
            f'<div class="fd-banner" style="background:{cor_t}22;color:{cor_t};border:1px solid {cor_t}66">'
            + ("Você está registrando uma ENTRADA — o saldo vai AUMENTAR."
               if entrada else "Você está registrando uma SAÍDA — o saldo vai DIMINUIR.")
            + "</div>",
            unsafe_allow_html=True,
        )

        with st.container(border=True):
            escolha_valida("mov_mat", nomes)
            mat = st.selectbox("Material", nomes, index=None, placeholder="Escolha o material (digite para procurar)",
                               key="mov_mat", on_change=limpar_mov, args=(("mov_qtd", "mov_preco"),))
            if mat is None:
                st.info("Escolha o material para ver o saldo e registrar.")
            else:
                linha = est_m[est_m["material"] == mat].iloc[0]
                saldo, minimo, custo = float(linha["saldo"]), float(linha["minimo"]), float(linha["custo_medio"])
                un = unidade(mat)
                nv = nivel_estoque(saldo, minimo)
                aviso = ""
                if nv != "OK" and minimo > saldo:
                    aviso = (
                        f'<div style="margin-top:8px;color:{COR_NIVEL[nv]};font-weight:700"><span class="mi">warning</span> Abaixo do mínimo — '
                        f'faltam {com_un(minimo - saldo, mat)} para chegar em {fmt_qtd(minimo)}.</div>'
                    )
                st.markdown(
                    f'<div class="fd-card" style="margin-top:8px"><div class="fd-saldo">'
                    f'<div><small>Saldo atual</small><span class="v">{com_un(saldo, mat)}</span></div>'
                    f'<div><small>Mínimo</small><span class="v">{com_un(minimo, mat)}</span></div>'
                    f'<div><small>Custo médio</small><span class="v">{brl(custo) if custo > 0 else "—"}</span></div>'
                    f'<div>{pill(nv, COR_NIVEL[nv])}</div>'
                    f'<div style="flex:1;min-width:160px">{barra_nivel(saldo, minimo, COR_NIVEL[nv])}</div></div>{aviso}</div>',
                    unsafe_allow_html=True,
                )

                c1, c2 = st.columns([1, 2])
                fr = aceita_fracao(mat, saldo)
                certo = float(ss["mov_qtd"] or 1) if fr else max(1, int(ss["mov_qtd"] or 1))
                if type(ss["mov_qtd"]) is not type(certo):
                    ss["mov_qtd"] = certo
                qtd = round(float(campo_qtd(c1, f"Quantidade ({un})", fr, minimo=1, key="mov_qtd") or 0), 2)
                preco = None
                if entrada:
                    preco = c2.number_input("Custo unitário da entrada (R$)", min_value=0.0, max_value=MAX_CUSTO, step=1.0,
                                            format="%.2f", key="mov_preco", help="Preço de uma unidade, e não o total da nota")
                novo = round(saldo + (qtd if entrada else -qtd), 2)
                sem_saldo = not entrada and novo < 0
                with c2:
                    if not entrada:
                        st.markdown("&nbsp;")
                    if sem_saldo:
                        st.error(f"Saldo insuficiente: há {com_un(saldo, mat)} em estoque.")
                    else:
                        extra = ""
                        if not entrada and novo == 0:
                            extra = " — :material/warning: vai zerar o estoque"
                        elif not entrada and saldo >= minimo > novo:
                            extra = " — :material/warning: vai ficar abaixo do mínimo"
                        total = f" · Total da entrada: {brl(qtd * preco)}" if preco else ""
                        st.markdown(f"**Prévia do saldo:** {fmt_qtd(saldo)} → **{com_un(novo, mat)}**{extra}{sem_md(total)}")

                pessoas = list(dict.fromkeys(usuarios["nome"].dropna())) + [PESSOA_OUTRA]
                escolha_valida("mov_pessoa", pessoas)
                if "mov_pessoa" not in ss or ss["mov_pessoa"] not in pessoas:
                    ss["mov_pessoa"] = user["nome"] if user["nome"] in pessoas else pessoas[0]
                p1, p2 = st.columns(2)
                p1.selectbox("Entregue por" if entrada else "Retirado por", pessoas, key="mov_pessoa")
                if ss["mov_pessoa"] == PESSOA_OUTRA:
                    p1.text_input("Nome da pessoa", key="mov_pessoa_outra", max_chars=80)
                p2.text_input("OS / setor", placeholder="Ex.: OS 1234 ou Manutenção", key="mov_os", max_chars=80)
                st.text_input("Observação (opcional)", key="mov_obs", max_chars=200)

                k_conf = f"mov_conf_{mat}_{tipo}_{qtd}_{preco}_{n_acao}"
                avisos = avisos_mov(mat, entrada, qtd, preco, saldo, minimo, custo)
                if avisos:
                    st.warning(sem_md(" ".join(avisos)))
                    st.checkbox("Conferi, está certo", key=k_conf)
                with st.container(key="mov_registrar_entrada" if entrada else "mov_registrar_saida"):
                    st.button(f"Registrar {'entrada' if entrada else 'saída'} de {com_un(qtd, mat)}", type="primary",
                              disabled=sem_saldo, on_click=registrar_mov, args=(n_acao, k_conf), key=f"mov_ok_{n_acao}")

    st.markdown("### Histórico")
    with leitura() as con:
        hist = ler_movimentos(con)
    hist["dt"] = para_data(hist["data"])

    f1, f2, f3 = st.columns(3)
    mats_h = ["Todos"] + sorted(hist["material"].dropna().unique().tolist(), key=ordem_alfabetica)
    escolha_valida("h_mat", mats_h)
    f_mat = f1.selectbox("Material", mats_h, key="h_mat")
    f_tipo = f2.radio("Tipo", ["Todos", "Entradas", "Saídas", "Ajustes"], horizontal=True, key="h_tipo")
    f_per = f3.radio("Período", ["Tudo", "Últimos 7 dias", "Últimos 30 dias"], horizontal=True, key="h_per")

    vis = hist
    if f_mat != "Todos":
        vis = vis[vis["material"] == f_mat]
    if f_tipo != "Todos":
        vis = vis[vis["movimento"] == {"Entradas": "Entrada", "Saídas": "Saída", "Ajustes": "Ajuste"}[f_tipo]]
    if f_per != "Tudo":
        vis = vis[vis["dt"] >= datetime.now() - timedelta(days=7 if "7" in f_per else 30)]
    vis = vis.iloc[::-1]

    if vis.empty:
        st.info("Nenhuma movimentação encontrada com esses filtros." if len(hist) else "Nenhuma movimentação registrada ainda.")
    else:
        linhas_h = ""
        for r in vis.head(100).itertuples():
            c_m = {"Entrada": "#10b981", "Saída": "#3b82f6"}.get(r.movimento, "#8b5cf6")
            cu = brl(r.custo_unitario) if r.custo_unitario > 0 else "—"
            sinal = "+" if r.movimento == "Ajuste" and r.qtd > 0 else ""
            marca_est = {"Sim": pill("Estornado", "#64748b"), "Estorno": pill("Estorno", "#f59e0b"),
                         "Exclusão": pill("Exclusão", "#ef4444")}.get(r.estornado, "")
            estilo = "opacity:.52;text-decoration:line-through" if r.estornado == "Sim" else ""
            linhas_h += (
                f"<tr style='{estilo}'><td>{data_br(r.data)}</td><td><b>{esc_linha(r.material)}</b></td>"
                f"<td>{pill(em_linha(r.movimento), c_m)}</td><td class='n'>{sinal}{fmt_qtd(r.qtd)}</td><td class='n'>{cu}</td>"
                f"<td class='n'>{fmt_qtd(r.saldo_apos)}</td><td>{esc_linha(r.pessoa)}</td><td>{esc_linha(r.os_setor)}</td>"
                f"<td>{esc_linha(r.obs)}</td><td>{esc_linha(r.registrado_por)}</td><td>{marca_est}</td></tr>"
            )
        st.markdown(
            '<div class="fd-card" style="overflow-x:auto"><table class="fd-tab"><thead><tr><th>Data</th>'
            '<th>Material</th><th>Tipo</th><th class="n">Qtd</th><th class="n">Custo un.</th><th class="n">Saldo após</th>'
            '<th>Pessoa</th><th>OS / setor</th><th>Observação</th><th>Registrado por</th><th></th></tr></thead>'
            f'<tbody>{linhas_h}</tbody></table>'
            f'<div class="fd-rodape">Mostrando os {min(len(vis), 100)} mais recentes de {len(vis)}.</div></div>',
            unsafe_allow_html=True,
        )

    with st.expander(":material/build: Corrigir ou estornar um lançamento errado"):
        validos = vis[(vis["estornado"] == "") & vis["movimento"].isin(["Entrada", "Saída", "Ajuste"])].head(200)
        if validos.empty:
            st.caption("Nenhum lançamento para corrigir com os filtros acima.")
        else:
            por_id = validos.set_index("id", drop=False)
            nomes_l = rotulos_unicos(por_id.index.tolist(), lambda i: resumo_mov(por_id.loc[i]))
            escolha_valida("est_idx", list(nomes_l), list(nomes_l.values()))
            id_e = st.selectbox("Lançamento", list(nomes_l), key="est_idx", index=None,
                                placeholder="Escolha o lançamento errado", format_func=lambda i: nomes_l.get(i, str(i)))
            st.caption("Não achou? Use os filtros de material, tipo e período acima.")
            if id_e is not None:
                r = por_id.loc[id_e]
                mat_c = r["material"]
                pode_corrigir = r["movimento"] != "Ajuste"
                modo = st.radio("O que fazer?", (["Corrigir"] if pode_corrigir else []) + ["Estornar"], horizontal=True,
                                key=f"modo_{id_e}",
                                captions=(["Acerta quantidade, custo, pessoa, OS ou observação"] if pode_corrigir else [])
                                + ["Cancela o lançamento e devolve o saldo"])
                ch_m = f"cor_motivo_{id_e}_{n_acao}"
                if modo == "Estornar":
                    st.text_input("Motivo*", placeholder="Ex.: lançado no material errado", max_chars=200, key=ch_m)
                    certeza = st.checkbox("Confirmo que quero estornar este lançamento", key=f"est_ok_{id_e}_{n_acao}")
                    st.button("Estornar lançamento", disabled=not certeza, on_click=estornar_mov, args=(n_acao, id_e, ch_m),
                              key=f"est_{n_acao}")
                else:
                    entrada_c = r["movimento"] == "Entrada"
                    vistos = {"qtd": round(num_ou_nada(r["qtd"]) or 0, 2)}
                    if entrada_c:
                        vistos["custo_unitario"] = round(num_ou_nada(r["custo_unitario"]) or 0, 2)
                    vistos |= {c: em_linha(r[c]) for c in ("pessoa", "os_setor", "obs")}
                    ch = {c: f"cor_{c}_{id_e}_{v}_{n_acao}" for c, v in vistos.items()}
                    ch["motivo"] = ch_m
                    c1, c2 = st.columns(2)
                    q_c = campo_qtd(c1, f"Quantidade certa ({unidade(mat_c)})", aceita_fracao(mat_c, vistos["qtd"]), vistos["qtd"],
                                    minimo=1, key=ch["qtd"])
                    p_c = None
                    if entrada_c:
                        p_c = c2.number_input("Custo unitário certo (R$)", min_value=0.0, max_value=MAX_CUSTO, step=1.0, format="%.2f",
                                              value=vistos["custo_unitario"], key=ch["custo_unitario"])
                    c1.text_input("Pessoa", value=vistos["pessoa"], max_chars=max(80, len(vistos["pessoa"])), key=ch["pessoa"])
                    c2.text_input("OS / setor", value=vistos["os_setor"], max_chars=max(80, len(vistos["os_setor"])), key=ch["os_setor"])
                    st.text_input("Observação", value=vistos["obs"], max_chars=max(300, len(vistos["obs"])), key=ch["obs"])
                    st.text_input("Motivo da correção*", placeholder="Ex.: digitei a quantidade errada", max_chars=200, key=ch_m)
                    ch["confirma"] = f"cor_conf_{id_e}_{q_c}_{p_c}_{n_acao}"
                    linha_c = est_m[est_m["material"] == mat_c]
                    mexe = q_c != vistos["qtd"] or (entrada_c and p_c != vistos["custo_unitario"])
                    if mexe and len(linha_c):
                        s_c, m_c, cm_c = (float(linha_c.iloc[0][c]) for c in ("saldo", "minimo", "custo_medio"))
                        meio, custo_meio = desfazer(r, s_c, cm_c)
                        st.info(f"O saldo de {sem_md(em_linha(mat_c))} vai de {fmt_qtd(s_c)} para "
                                f"**{com_un(meio + (q_c if entrada_c else -q_c), mat_c)}**. O lançamento errado fica riscado no histórico.")
                        avisos_c = avisos_mov(mat_c, entrada_c, q_c, p_c, meio, m_c, custo_meio)
                        if avisos_c:
                            st.warning(sem_md(" ".join(avisos_c)))
                            st.checkbox("Conferi, está certo", key=ch["confirma"])
                    st.caption("Material ou tipo errado? Escolha **Estornar** e lance de novo.")
                    st.button("Salvar correção", type="primary", on_click=corrigir_mov, args=(n_acao, id_e, vistos, ch), key=f"cor_{n_acao}")

elif pagina == "Lançar nota":
    st.title("Lançar nota fiscal")
    st.caption("Cadastre uma nova nota fiscal e, se quiser, anexe o arquivo (PDF/imagem)")
    k = versao("lancar")
    with st.container(border=True):
        dados = campos_nota(k, {})
        if user["perfil"] == "Administrador":
            status_n = st.selectbox("Status", STATUS, key=f"status_{k}")
        else:
            status_n = STATUS[0]
            st.caption("A nota entra como Aguardando aprovação. Quem aprova é o administrador.")
        arq = st.file_uploader(f"Anexar NF (opcional, até {LIMITE_MB} MB)", type=TIPOS_ARQUIVO, key=f"arq_{k}")
        avisos_nota(dados)
        outras = notas_iguais(notas, dados)
        outras = outras[outras["fornecedor"].map(normal) != normal(dados["fornecedor"])]
        if len(outras) and dados["fornecedor"]:
            st.info(f"A NF {md(dados['nf'])} também existe em {md(outras.iloc[0]['fornecedor'])}. "
                    "Confira se o fornecedor está certo.")
        if st.button("Salvar nota fiscal", type="primary", key=f"salvar_{k}") and tentar_uma_vez(
                "lancar", lambda: lancar_nota(dados, status_n, arq)):
            concluir("lancar", f"NF {md(dados['nf'])} de {md(dados['fornecedor'])} salva: {md(brl(dados['valor']))}.")

elif pagina == "Notas fiscais":
    st.title("Notas fiscais")
    st.caption("Consulte, filtre, corrija e atualize o status das notas fiscais")
    f1, f2, f3, f4 = st.columns(4)
    busca_nf = f1.text_input("Buscar NF ou fornecedor", placeholder="Ex.: 10000 ou Alfa")
    f_tipo = f2.selectbox("Tipo", ["Todos", "Entrada", "Saída"])
    f_status = f3.selectbox("Status", ["Todos"] + STATUS)
    f_cat = f4.selectbox("Categoria", ["Todos"] + CATEGORIAS)

    vis = notas.copy()
    if busca_nf.strip():
        q, q_nf = normal(busca_nf), chave_nf(busca_nf)
        vis = vis[[q in normal(f) or q in normal(n) or (bool(q_nf) and q_nf in chave_nf(n))
                   for n, f in zip(vis["nf"], vis["fornecedor"])]]
    if f_tipo != "Todos":
        vis = vis[vis["tipo"].map(normal) == normal(f_tipo)]
    if f_status != "Todos":
        vis = vis[vis["status"] == f_status]
    if f_cat != "Todos":
        vis = vis[vis["categoria"] == f_cat]

    validas = vis[vis["status"] != "Recusada"]
    abertas = validas[validas["status"] != "Paga"]
    m1, m2, m3 = st.columns(3)
    m1.metric("Quantidade", len(vis))
    m2.metric("Total de entradas", brl(validas[validas["tipo"].map(normal) == "entrada"]["valor"].sum()))
    m3.metric("Total de saídas", brl(validas[validas["tipo"].map(normal) == "saida"]["valor"].sum()))
    m1, m2, m3 = st.columns(3)
    m1.metric("Recusadas (fora dos totais)", len(vis) - len(validas))
    m2.metric("A pagar em aberto", brl(abertas[abertas["tipo"].map(normal) == "entrada"]["valor"].sum()))
    m3.metric("A receber em aberto", brl(abertas[abertas["tipo"].map(normal) == "saida"]["valor"].sum()))

    vis = vis.sort_values("vencimento", ascending=False)
    if vis.empty:
        st.info("Nenhuma nota encontrada." if len(notas) else "Nenhuma nota lançada ainda. Use Lançar nota.")
    else:
        st.dataframe(
            colorir(vis[COLUNAS[1:]], "status"), **LARGURA, hide_index=True,
            column_config={**ROTULOS_NOTA, **{c: st.column_config.DateColumn(ROTULOS_NOTA[c], format="DD/MM/YYYY") for c in DATAS}},
        )

        st.subheader("Abrir uma nota")
        por_id = {int(r["id"]): dados_nota(r) for _, r in vis.iterrows()}
        nid = escolher_id("Nota", list(por_id), "nota_aberta", lambda i: resumo_nota(por_id[i]),
                          "Escolha a nota para mudar o status, corrigir ou anexar arquivo")
        if nid is not None:
            nota, form = por_id[nid], f"nota_{nid}"
            k = abrir_ficha(form, nota)
            admin = user["perfil"] == "Administrador"
            abas = st.tabs(["Status", "Corrigir dados", "Arquivos"] + (["Excluir"] if admin else []))
            with abas[0]:
                st.markdown(f"Status atual: **{md(nota['status'] or 'vazio')}**")
                possiveis = status_possiveis(user["perfil"], nota["status"])
                if not possiveis:
                    st.info("Só o administrador aprova ou recusa. Depois de aprovada, você pode marcar como paga."
                            if nota["status"] == STATUS[0] else "Só o administrador pode mudar o status desta nota.")
                else:
                    novo_st = st.selectbox("Novo status", possiveis, index=None if len(possiveis) > 1 else 0,
                                           placeholder="Escolha o novo status", key=f"novo_st_{k}")
                    if st.button("Atualizar status", type="primary", disabled=novo_st is None, key=f"bt_st_{k}") \
                            and tentar_uma_vez(form, lambda: mudar_status(nid, nota, novo_st)):
                        concluir(form, f"Status da NF {md(nota['nf'])} atualizado para {novo_st}.")
            with abas[1]:
                if nota["status"] == "Paga" and not admin:
                    st.info("Esta nota já foi paga. Só o administrador pode corrigir.")
                else:
                    if nota["status"] in ("Aprovada", "Recusada") and not admin:
                        st.info("Ao salvar a correção, a nota volta para Aguardando aprovação.")
                    dados = campos_nota(k, nota)
                    if st.button("Salvar correção", type="primary", key=f"bt_cor_{k}") and tentar_uma_vez(
                            form, lambda: corrigir_nota(nid, nota, dados)):
                        concluir(form, f"NF {md(dados['nf'])} corrigida.")
            with abas[2]:
                arqs = carregar("arquivos", ARQ_VAZIO)
                dela = arqs[arquivos_da_nota(arqs, notas) == nid]
                for r in dela.itertuples():
                    st.caption(md(r.arquivo))
                    baixar_arquivo(PASTA, r.arquivo, f"bx_{r.id}")
                if dela.empty:
                    st.caption("Nenhum arquivo nesta nota.")
                arq = st.file_uploader(f"Arquivo da nota (até {LIMITE_MB} MB)", type=TIPOS_ARQUIVO, key=f"anexo_{k}")
                if st.button("Anexar arquivo", type="primary", disabled=arq is None, key=f"bt_anx_{k}") \
                        and tentar_uma_vez(form, lambda: anexar_depois(nid, arq)):
                    concluir(form, f"Arquivo anexado na NF {md(nota['nf'])}.")
            if admin:
                with abas[3]:
                    certeza = st.checkbox(f"Quero excluir a {md(resumo_nota(nota))}", key=f"certeza_{k}")
                    st.caption("Se foi só um erro de digitação, use Corrigir dados.")
                    if st.button("Excluir nota", disabled=not certeza, key=f"bt_exc_{k}") and tentar_uma_vez(
                            form, lambda: excluir_nota(nid, nota)):
                        concluir(form, f"NF {md(nota['nf'])} excluída.")

elif pagina == "Consultar fornecedor":
    st.title("Consultar fornecedor")
    grafias = {}
    for n in notas["fornecedor"]:
        if normal(n):
            grafias.setdefault(normal(n), n)
    if not grafias:
        st.info("Nenhum fornecedor cadastrado. Eles aparecem aqui depois da primeira nota lançada.")
    else:
        sel = st.selectbox("Fornecedor / cliente", sorted(grafias), format_func=grafias.get)
        sub = notas[notas["fornecedor"].map(normal) == sel].sort_values("vencimento", ascending=False)
        validas = sub[sub["status"] != "Recusada"]
        abertas = validas[validas["status"] != "Paga"]
        c1, c2, c3 = st.columns(3)
        c1.metric("Notas", len(sub))
        c2.metric("Total de entradas", brl(validas[validas["tipo"].map(normal) == "entrada"]["valor"].sum()))
        c3.metric("Total de saídas", brl(validas[validas["tipo"].map(normal) == "saida"]["valor"].sum()))
        c1, c2, c3 = st.columns(3)
        c1.metric("Recusadas (fora dos totais)", len(sub) - len(validas))
        c2.metric("A pagar em aberto", brl(abertas[abertas["tipo"].map(normal) == "entrada"]["valor"].sum()))
        c3.metric("A receber em aberto", brl(abertas[abertas["tipo"].map(normal) == "saida"]["valor"].sum()))
        st.dataframe(
            colorir(sub[["nf", "tipo", "categoria", "vencimento", "valor", "status"]], "status"),
            **LARGURA, hide_index=True,
            column_config={**ROTULOS_NOTA, "vencimento": st.column_config.DateColumn("Vencimento", format="DD/MM/YYYY")},
        )

elif pagina == "Arquivo de notas":
    st.title("Arquivo de notas")
    st.caption("Busque e baixe os arquivos anexados às notas")
    arqs = carregar("arquivos", ARQ_VAZIO)
    if arqs.empty:
        st.info("Nenhum arquivo de nota anexado até o momento.")
    else:
        nomes_forn = {int(i): f for i, f in zip(notas["id"], notas["fornecedor"])}
        arqs["fornecedor"] = [nomes_forn.get(i, "Sem nota ligada") for i in arquivos_da_nota(arqs, notas)]
        arqs["situacao"] = ["OK" if os.path.isfile(os.path.join(PASTA, os.path.basename(limpar(a)))) else "Não está na pasta"
                            for a in arqs["arquivo"]]
        arqs["recebimento"] = para_data(arqs["recebimento"])
        busca_a = st.text_input("Buscar NF ou fornecedor", placeholder="Ex.: 10000 ou Alfa")
        q, q_nf = normal(busca_a), chave_nf(busca_a)
        vis_a = arqs[[q in normal(f) or q in normal(n) or (bool(q_nf) and q_nf in chave_nf(n))
                      for n, f in zip(arqs["nf"], arqs["fornecedor"])]].iloc[::-1]
        if vis_a.empty:
            st.info("Nenhum arquivo encontrado com essa busca.")
        else:
            st.dataframe(
                vis_a[["nf", "fornecedor", "recebimento", "arquivo", "situacao"]], **LARGURA, hide_index=True,
                column_config={"nf": "NF", "fornecedor": "Fornecedor", "arquivo": "Arquivo", "situacao": "Situação",
                               "recebimento": st.column_config.DateColumn("Recebimento", format="DD/MM/YYYY")},
            )
            por_id = {int(r.id): r for r in vis_a.itertuples()}
            aid = escolher_id("Arquivo", list(por_id), "anexo_aberto",
                              lambda i: f"NF {limpar(por_id[i].nf)} · {por_id[i].fornecedor} · {limpar(por_id[i].arquivo)}",
                              "Escolha o arquivo para baixar")
            if aid is not None:
                baixar_arquivo(PASTA, por_id[aid].arquivo, f"bx_{aid}")
                if user["perfil"] in ("Administrador", "Manutenção"):
                    form = f"anexo_{aid}"
                    k = versao(form)
                    with st.expander("Excluir este arquivo"):
                        certeza = st.checkbox("Quero excluir este arquivo. A nota continua lançada.", key=f"certeza_{k}")
                        if st.button("Excluir arquivo", disabled=not certeza, key=f"bt_exc_{k}") and tentar_uma_vez(
                                form, lambda: excluir_anexo(aid)):
                            concluir(form, "Arquivo excluído.")

elif pagina == "Usuários":
    st.title("Usuários")
    if user["perfil"] != "Administrador":
        st.warning("Apenas administradores podem gerenciar usuários.")
    else:
        lista_u = usuarios.sort_values("nome", key=lambda c: c.map(normal))
        st.dataframe(lista_u[["usuario", "nome", "perfil"]], **LARGURA, hide_index=True,
                     column_config={"usuario": "Usuário (login)", "nome": "Nome", "perfil": "Perfil"})
        perfis = list(PERMISSOES)

        with st.expander(":material/person_add: Cadastrar usuário"):
            with st.form(f"form_novo_usuario_{versao('novo_usuario')}"):
                c1, c2 = st.columns(2)
                u_login = c1.text_input("Usuário (login)", max_chars=40, help="Sem espaços e sem acentos.")
                u_nome = c2.text_input("Nome completo", max_chars=80)
                u_perfil = st.selectbox("Perfil", perfis, index=None, placeholder="Escolha o perfil")
                p1, p2 = st.columns(2)
                u_senha = p1.text_input("Senha (mínimo 6 caracteres)", type="password")
                u_rep = p2.text_input("Repita a senha", type="password")

                def cadastrar():
                    if u_perfil is None:
                        raise Aviso("Escolha o perfil.")
                    if problema_senha(u_senha, u_rep):
                        raise Aviso(problema_senha(u_senha, u_rep))
                    salvar_usuario(u_login, u_nome, u_perfil, u_senha)
                if st.form_submit_button("Cadastrar usuário", type="primary") and tentar_uma_vez("novo_usuario", cadastrar):
                    concluir("novo_usuario", f"Usuário {md(normalizar_login(u_login))} cadastrado.")

        with st.expander(":material/manage_accounts: Alterar um usuário"):
            cad = {limpar(r["usuario"]): {"nome": limpar(r["nome"]), "perfil": limpar(r["perfil"])} for _, r in lista_u.iterrows()}
            alvo = escolher_id("Usuário", list(cad), "usuario_aberto",
                               lambda u: f"{cad[u]['nome']} ({u}) · {cad[u]['perfil']}", "Escolha o usuário")
            if alvo is not None:
                form = f"usuario_{alvo}"
                k = abrir_ficha(form, cad[alvo])
                aba1, aba2, aba3 = st.tabs(["Nome e perfil", "Nova senha", "Excluir"])
                with aba1, st.form(f"form_dados_{k}"):
                    e_nome = st.text_input("Nome completo", value=cad[alvo]["nome"], max_chars=80)
                    e_perfil = st.selectbox("Perfil", perfis, placeholder="Escolha o perfil",
                                            index=perfis.index(cad[alvo]["perfil"]) if cad[alvo]["perfil"] in perfis else None)
                    if st.form_submit_button("Salvar alteração", type="primary") and tentar_uma_vez(
                            form, lambda: alterar_usuario(alvo, e_nome, e_perfil)):
                        concluir(form, f"Cadastro de {md(alvo)} atualizado.")
                with aba2, st.form(f"form_senha_{k}"):
                    r_senha = st.text_input("Senha nova (mínimo 6 caracteres)", type="password")
                    r_rep = st.text_input("Repita a senha nova", type="password")
                    if st.form_submit_button("Redefinir senha", type="primary") and tentar_uma_vez(
                            form, lambda: trocar_senha(alvo, r_senha, r_rep)):
                        concluir(form, f"Senha de {md(alvo)} redefinida. Avise a pessoa.")
                with aba3:
                    if alvo == user["usuario"]:
                        st.caption("Você não pode excluir o seu próprio usuário.")
                    else:
                        certeza = st.checkbox(f"Quero excluir o acesso de {md(cad[alvo]['nome'])}", key=f"certeza_{k}")
                        st.caption("O que a pessoa já registrou continua no histórico.")
                        if st.button("Excluir usuário", disabled=not certeza, key=f"bt_exc_{k}") and tentar_uma_vez(
                                form, lambda: excluir_usuario(alvo)):
                            concluir(form, f"Usuário {md(alvo)} excluído.")

        with st.expander(":material/history: Alterações (quem mudou o quê)"):
            alt = carregar("alteracoes", ALT_VAZIO).iloc[::-1]
            busca_alt = normal(st.text_input("Buscar nas alterações", placeholder="Ex.: Maria, NF 10000 ou excluída"))
            if busca_alt:
                alt = alt[[busca_alt in normal(" ".join(limpar(v) for v in linha)) for linha in alt.itertuples(index=False)]]
            if alt.empty:
                st.caption("Nenhuma alteração encontrada.")
            else:
                st.dataframe(
                    alt.head(500).assign(data=lambda d: para_data(d["data"]))[["data", "usuario", "acao", "item", "detalhe"]],
                    **LARGURA, hide_index=True,
                    column_config={"data": st.column_config.DatetimeColumn("Data", format="DD/MM/YYYY HH:mm"),
                                   "usuario": "Quem", "acao": "Ação", "item": "Item", "detalhe": "Detalhe"},
                )
