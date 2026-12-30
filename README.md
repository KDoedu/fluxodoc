# FluxoDoc

**Tudo registrado. Nada perdido.**

Sistema para controlar estoque de almoxarifado e notas fiscais. Roda no seu próprio computador, sem servidor e sem mensalidade.

![Painel do FluxoDoc](imagens/painel.png)

## O que ele faz

- **Avisa antes de faltar:** mostra o que está crítico, baixo ou quase no mínimo.
- **Entradas e saídas:** o saldo muda na hora e fica o histórico de quem mexeu.
- **Notas fiscais:** mostra as vencidas, há quantos dias venceram e o que vence na semana.
- **Peças em 3D:** a ficha do material tem um modelo que você gira com o mouse.
- **Usuários e perfis:** Administrador, Manutenção, Almoxarifado e Consulta.
- **Cópia de segurança:** guarda uma cópia do banco por dia.

| Aviso de estoque | Ficha com a peça em 3D |
|---|---|
| ![Quase no mínimo](imagens/aviso.png) | ![Ficha 3D](imagens/ficha_3d.png) |

## Como testar no Windows

1. Instale o [Python](https://www.python.org/downloads/) 3.10 ou mais novo e marque **Add python.exe to PATH**.
2. Nesta página, clique em **Code** e depois em **Download ZIP**.
3. Clique com o botão direito no ZIP e escolha **Extrair tudo**.
4. Abra a pasta e dê dois cliques em **abrir.bat**. Na primeira vez ele prepara tudo, leva alguns minutos e precisa de internet.
5. Digite **1** para testar com dados de exemplo. Entre com o usuário `demo` e a senha `demo123`.

Se o Windows mostrar um aviso azul (SmartScreen), clique em **Mais informações** e em **Executar assim mesmo**. Ele aparece porque o arquivo foi baixado da internet.

Para usar com os seus próprios dados, digite **2**. O sistema começa vazio e pede para criar o administrador.

## Linux e macOS

```sh
sh abrir.sh
```

## Seus dados

Tudo fica na pasta do programa, no arquivo `controle_pro.db`. Nada é enviado para a internet. Para recomeçar do zero, feche o programa e apague esse arquivo.

Os dados de exemplo são fictícios e os modelos 3D são ilustrativos. O FluxoDoc controla notas fiscais, mas não emite.

## Autor

Criado por **Eduardo Lopes**.

O código está aqui para demonstração e teste. Todos os direitos reservados: para usar na sua empresa, fale comigo.
