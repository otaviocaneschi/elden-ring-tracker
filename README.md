# ✦ Elden Ring — Rastreador Automático Steam → Discord

Atualiza automaticamente o canal `🕯・diario-de-jornada` do Discord a cada 15 minutos (24h por dia na nuvem, grátis via GitHub Actions) sem precisar instalar nenhum mod.

## O que ele faz
1. **Painel ao Vivo:** edita sempre a mesma mensagem no Discord com o placar dos 3 amigos (barra de progresso `X/42`, horas jogadas, checklist de chefes principais `✅/⬜` e finais conquistados).
2. **Anúncio de Boss/Conquista:** envia automaticamente um embed dourado com o ícone oficial da conquista sempre que alguém derrotar um chefe novo.

## Como ativar no GitHub (2 minutos)
1. Edite `players.json` colocando o nome e o link do perfil da Steam (ou SteamID64) de vocês 3.
   - **Importante:** na Steam, cada um precisa deixar **Perfil** e **Detalhes de jogos** como **Público** (*Editar Perfil → Configurações de Privacidade*).
2. Crie um repositório no GitHub (ex: `elden-ring-tracker`) e suba essa pasta.
3. No repositório no GitHub, vá em **Settings → Secrets and variables → Actions → New repository secret** e adicione 2 segredos:
   - `STEAM_API_KEY` → sua chave gratuita de https://steamcommunity.com/dev/apikey
   - `DISCORD_WEBHOOK_URL` → a URL do Webhook do canal `🕯・diario-de-jornada`
4. Vá na aba **Actions**, clique em **Elden Ring Steam -> Discord Tracker** → **Run workflow** para testar na hora!
