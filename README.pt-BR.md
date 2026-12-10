# melobuds_taskbar_widget

[English](README.md) | **Português (Brasil)**

Widget de bandeja do sistema (taskbar) e CLI leves, sem dependências externas, para acompanhar o nível de bateria e controlar ANC / Modo Jogo dos fones **QCY Melobuds ANC (HT05)** diretamente via BlueZ D-Bus no Linux.

## Prévia

![Indicador na barra de tarefas](assets/tray-indicator.png)

![Menu do widget](assets/tray-menu.png)

## Requisitos

- Linux com BlueZ + suporte a AppIndicator/StatusNotifier na barra (testado no Ubuntu 24.04.5 LTS, GNOME Shell 46 + `ubuntu-appindicators`, BlueZ 5.72)
- Python 3 do sistema com `python3-dbus` (apenas CLI) e `python3-gi` (`/usr/bin/python3`)

## Estrutura do Projeto

```text
melobuds/
  i18n.py    # Traduções EN / PT-BR e persistência de idioma em XDG config
  proto.py   # Codec de anúncios BLE e quadros TLV GATT 0xA001 do HT05 + cache de MAC
  ble.py     # Cliente GATT BlueZ D-Bus de curta duração para a CLI
  cli.py     # Interface de linha de comando (`python3 -m melobuds.cli`)
  tray.py    # Daemon de bandeja StatusNotifierItem + DBusMenu em Gio puro (`python3 -m melobuds.tray`)
tests/
  test_proto.py
  test_tray.py
assets/
  tray-indicator.png
  tray-menu.png
README.md
```

## Widget da Bandeja

Execute em segundo plano a partir da raiz do repositório:

```bash
nohup /usr/bin/python3 -m melobuds.tray --replace >/dev/null 2>&1 &
```

Instale a entrada de inicialização automática (`~/.config/autostart/qcy-tray.desktop`, ou `$XDG_CONFIG_HOME/autostart/qcy-tray.desktop`) apontando para este repositório:

```bash
/usr/bin/python3 -m melobuds.tray --install-autostart
```

Recursos:
- Exibe a porcentagem de bateria e o modo ANC / Modo Jogo (`G`) ativos na barra de tarefas (`E` / `D` na dica e no menu).
- Mantém conexão BLE GATT persistente (conectando automaticamente quando os fones pareiam) para alternâncias instantâneas e atualização em tempo real ao tocar nos fones.
- Controles no menu para `ANC`, `Transparência`, `Desligado (Normal)`, `Modo e Nível de ANC` (`Ruidoso` / `Trânsito` / `Interno` 1–3, `Transparência` 0–6), `Modo Jogo` e `Acordar BLE`.
- Seletor de idioma (`English` / `Português (Brasil)`) salvo em `~/.config/qcy-ctl/config.json`, além de atalhos para `Sobre` (repositório) e `Reportar um Bug` (issues no GitHub).

## Uso via CLI

```bash
# Buscar anúncios BLE da QCY
/usr/bin/python3 -m melobuds.cli scan

# Exibir status Classic BT + BLE GATT (bateria, ANC, modo jogo)
/usr/bin/python3 -m melobuds.cli status

# Definir modo ANC / Transparência
/usr/bin/python3 -m melobuds.cli anc off
/usr/bin/python3 -m melobuds.cli anc noisy 3        # indoor | commuting | noisy (níveis 1-3)
/usr/bin/python3 -m melobuds.cli anc transparency 4 # níveis 0-6

# Ativar, desativar ou alternar o Modo Jogo
/usr/bin/python3 -m melobuds.cli game on
/usr/bin/python3 -m melobuds.cli game off
/usr/bin/python3 -m melobuds.cli game toggle
```

> **Nota:** Os fones QCY interrompem o anúncio BLE após um tempo ocioso ou enquanto outro aplicativo (como o app QCY do celular) ocupa o canal de controle BLE. Se o BLE estiver dormindo, feche o app no celular e use **Acordar BLE** no menu ou coloque rapidamente os fones no estojo e retire-os.

## Testes

```bash
/usr/bin/python3 -m unittest discover -s tests -v
```

## Licença

[MIT](LICENSE)
