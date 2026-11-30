# Controle de Vencimentos

Lê a planilha de motoristas (ex.: `BASE COMPLETA OPERAÇÕES.xlsx`) e lista quem tem
documento **vencido**, **vencendo hoje** ou **a vencer** dentro do prazo escolhido (padrão: 15 dias).

Documentos verificados: ASO, Seguradora do motorista, Exame toxicológico, CNH,
Seguradora do veículo, CRLV, Opacidade e ruído e Cronotacógrafo (CRONO).

## Para quem usa
- Rode `ControleVencimentos.exe`, clique em **Abrir planilha…** e escolha o arquivo.
  Da próxima vez, o app já abre a mesma planilha.
- Se a planilha for salva de novo, o app recarrega sozinho (verifica a cada 30 s).
  **Atualizar** (F5) força a leitura.
- Filtros: busca por nome, placa ou base (Ctrl+F), operação (aba), documento, situação e prazo.
- **WhatsApp…** (selecione um motorista na lista): abre a conversa no WhatsApp com uma
  mensagem pronta listando os documentos pendentes. Dá para escolher entre o celular do
  **motorista** e o do **proprietário** (o "CONTATO" ao lado de PROPRIETÁRIO, que na aba
  TOYOTA é a coluna J). A mensagem pode ser editada antes de enviar.
- **Renovar…** (ou duplo clique num documento): informe a data da renovação e o novo
  vencimento. O app sugere a validade de cada documento, mas confira sempre:
  ASO, seguradoras, CRLV e opacidade, 1 ano; toxicológico, 2 anos e 6 meses; crono, 2 anos;
  CNH, 10 anos. Nos documentos do veículo, a renovação pode valer também para os outros
  motoristas da mesma placa.
- **Notas** (última coluna da tabela): cada documento tem a sua. Selecione a linha do
  documento (ex.: Exame toxicológico, embaixo do nome do motorista) e clique em
  **Nota do documento…**, tecle F2 ou dê duplo clique na coluna Notas. Digite, por exemplo,
  "vai renovar semana que vem", e tecle Enter. Na linha do motorista aparece quantas
  notas ele tem. As notas ficam guardadas no computador e também entram na busca.
  Na planilha baixada, cada nota vira uma anotação do Excel (o "post-it" que aparece ao
  passar o cursor) na célula da data daquele documento. Se a célula já tiver uma anotação
  da equipe, o texto novo entra embaixo, sem apagar o que já existia.
- A coluna **CPF** fica entre o motorista e a placa, e a busca também encontra pelo CPF,
  com ou sem pontos.
- **Baixar planilha atualizada…**: gera uma cópia da planilha original com as novas datas e as notas.
  Só mudam as células renovadas; logos, comentários, caixas de seleção, formatação e
  fórmulas ("DIAS P/ VENCER", "STATUS") continuam iguais.
- **Renovações**: lista as renovações registradas, com a opção de desfazer. Elas ficam
  guardadas no computador (`%APPDATA%\ControleVencimentos`) até a planilha aberta no app
  ter as novas datas. Aí são encerradas sozinhas.
- **Baixar relatório…** (Ctrl+E) gera a lista filtrada de vencimentos, com uma linha por documento.
- **Detalhes da leitura** mostra quais colunas foram reconhecidas em cada aba e as datas
  com problema na planilha: dias que não existem, como 31/09, ou textos como "09/09/208".
- Também dá para arrastar a planilha até o ícone do .exe.

## Como a planilha é lida
- Todas as abas visíveis são lidas. As abas sem colunas de vencimento (resumos, kit ambiental)
  são ignoradas.
- O cabeçalho é reconhecido pelos nomes das colunas (ASO, CNH, CRLV, CRONO…). Cada seção
  (ITU, SOROCABA, AGREGADOS…) pode repetir o próprio cabeçalho.
- Uma coluna chamada só "SEGURADORA" é atribuída ao motorista ou ao veículo conforme
  o bloco acima dela (DOCUMENTOS MOTORISTA / DOCUMENTOS VEÍCULO) ou o tipo da aba.
- Placa em célula mesclada vale para os dois motoristas do veículo.
- Textos como "-", "APTO", "TERCEIRO" são ignorados. Uma data que não existe (31/09)
  é tratada como o último dia do mês e aparece com uma observação.

## Para gerar o .exe
Com Python 3.10+ instalado, dê dois cliques em `build.bat` (ou rode `.\build.ps1`).
O script cria um ambiente isolado, roda os testes e gera `dist\ControleVencimentos.exe`
(arquivo único, ~13 MB). As estações não precisam de Python.

## Para desenvolver
```
pip install -r requirements.txt
python main.py [planilha.xlsx]
python -m unittest discover tests
```
