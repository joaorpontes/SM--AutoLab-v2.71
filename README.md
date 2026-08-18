# SM AutoLab — Upgrades

Repositório do SM AutoLab.

## Editor de planilhas

O aplicativo possui um editor integrado para criar e revisar as senhas antes da
automação. A grade tem 3.000 linhas, mantém a numeração e os títulos fixos e
oferece navegação por mouse, setas, `Tab`, `Enter` e referência de célula (`A1`
até `C3000`). Também há suporte a copiar/colar, desfazer/refazer e validação
antes do salvamento.

A colagem reconhece tabelas com tabulações, texto separado por colunas, listas
de códigos e blocos verticais de `Qtd`, `Senha` e `Item`. Quando uma lista de
códigos é colada a partir da coluna `Qtd`, o editor coloca cada código em
`Senha`, usa quantidade `1` e mantém cada registro em sua própria linha. Quebras
visuais de descrições longas são unidas ao `Item` anterior, sem criar uma linha
incorreta.

Um clique em `Qtd`, `Senha` ou `Item` seleciona a coluna inteira. Um clique no
número à esquerda seleciona a linha completa. Copiar e apagar respeitam a linha
ou coluna selecionada.

As planilhas criadas pelo editor são salvas em `SM AutoLab/Planilhas` dentro da
pasta do usuário. A coluna oculta `Codigos` mantém compatibilidade com o fluxo
de automação existente, enquanto `Qtd`, `Senha` e `Item` continuam visíveis para
o usuário.

## Atualizações automáticas

A arquitetura de atualização foi preparada para usar GitHub Releases:

- `updater.py` consulta a última Release pública do repositório;
- o menu `Configurações > Verificar atualizações` permite consultar e iniciar a atualização sem sair do aplicativo;
- o executável principal pode solicitar o `SM AutoLab Updater.exe` para baixar e substituir a versão atual;
- o updater verifica o SHA-256 informado pela Release antes de substituir o executável;
- `.github/workflows/release.yml` compila o aplicativo e o updater e publica os dois arquivos quando uma tag `vX.YY` ou `vX.YY.Z` é enviada.

### Publicar uma nova versão

1. Atualize `VERSION` para a nova versão.
2. Gere a tag correspondente, por exemplo `v2.71`.
3. Envie a tag ao GitHub.
4. O workflow `Build and publish release` cria a Release e anexa o executável do SM AutoLab e o updater.

Os dados locais do usuário não fazem parte do executável e não são substituídos durante a atualização.
