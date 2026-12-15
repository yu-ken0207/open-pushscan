# open-pushscan

[English](README.md) | **繁體中文**

open-pushscan 會在你 commit 和推送前，找出不該公開的東西：你的身分、電腦名稱、公司內部資料、密碼和金鑰。找到就擋下來，並告訴你怎麼改。

你電腦的名稱和網路位址，它會自己找出來，不用另外設定。

![差點把付款金鑰 commit 進去，open-pushscan 擋下來並說明怎麼改；改好後 commit 和推送都順利完成](docs/demo.zh-TW.gif)

## 開始使用

```
pip install open-pushscan
open-pushscan setup
```

這樣就好了。之後照常 commit、push，只有找到問題時它才會出聲。

`setup` 會：

- 讓這台電腦上的每個 repo 都會被檢查，之後 clone 的也算
- 找出會透露你身分的名稱和網路位址（下面稱為「指紋」），列給你看
- 問你有沒有團隊規則要用，沒有就按 Enter
- 有裝 Claude Code 或 Codex 的話，讓它們沒辦法跳過檢查

> 輸入 `open-pushscan` 卻顯示找不到指令？Windows 常遇到這種情況，因為 pip 把它裝在 PATH 以外的資料夾。改用
> `python -m open_pushscan` 就行，例如 `python -m open_pushscan setup`。open-pushscan 的提示也會直接用你電腦上能執行的寫法。

## 找到問題時

```
open-pushscan 擋下了這次推送（目的地是公開的 repo）

1. src/app.py 第 12 行｜你的電腦帳號資料夾
   /home/you/
   為什麼：路徑裡有你的帳號名稱和資料夾結構，別人看得到
   怎麼改：改成相對路徑，或用 ~ 代替家目錄

2. photo.jpg 裡藏的資訊｜照片裡的 GPS 位置
   25.04, 121.55
   為什麼：照片裡記著拍攝地點，可能是你家或公司
   怎麼改：用相簿的「移除位置資訊」或修圖軟體另存一份不含位置的照片

改好後重新 commit 再推。
確定第 1 項沒問題：open-pushscan allow 1
```

- **照報告改**：改完再 commit 一次。
- **確定沒問題**：`open-pushscan allow 1`（照報告上的編號）。執行時會再問你一次，而且只能在你自己開的終端機執行，AI 助手沒辦法替你放行。也可以在那一行最後面加上 `open-pushscan: allow`；加了這個的行，每次 commit 都會被列出來，萬一是別人加的，你也會發現。
- **推到私人 repo**：一樣會擋。私人 repo 常常哪天就改成公開了，從第一天就照公開的標準檢查，到時候直接改成公開就好，歷史不用砍掉重來。確定永遠不會公開的 repo，跑一次 `open-pushscan mark private-only`，之後只提醒、不擋。

## 檢查什麼

| | 例子 |
|---|---|
| 你的電腦 | 主機名稱、帳號、家目錄、網路和 Tailscale 位址、ssh 設定的主機、git 設定的 email，全部自動找出來 |
| 團隊規則 | 單位、專案、客戶名稱、內部網域（用私人 repo 分享給團隊） |
| 內部網路 | 內網 IP、內部主機名稱、MAC 位址 |
| 本機路徑 | `/home/你/…`、`C:\Users\你\…` |
| 個人資料 | email、身分證或居留證號碼、手機號碼 |
| 密碼與金鑰 | GitHub、AWS、Google、OpenAI、Anthropic、Slack 等金鑰、私鑰、寫死的密碼、Webhook 網址；電腦上有 [gitleaks](https://github.com/gitleaks/gitleaks) 的話也會一起用 |
| 敏感檔案 | `.env`、`id_rsa`、`*.pem`、`credentials.json`、kubeconfig、AI 對話紀錄、超過 50 MB 的檔案 |
| commit 資訊 | 作者名字和 email、commit 訊息、標籤名稱 |
| 檔案裡藏的資訊 | 照片的 GPS、擁有者和機型（JPEG、PNG、WebP、TIFF、HEIC）；PNG 夾帶的文字；PDF、Word、Excel、PowerPoint 的作者和公司 |
| AI 工具的痕跡 | `CLAUDE.md`、`AGENTS.md`、`.cursor/` 這類寫給 AI 工具的筆記；commit 訊息裡的 AI 署名；作者是 AI 工具的帳號；註明「由某個 AI 工具產生」的檔案；把作者寫成「使用者」、像 AI 在回報的句子 |

## 什麼時候檢查

| | 公開 repo | 私人 repo | 標成永遠不公開的 repo |
|---|---|---|---|
| `git commit` | 擋 | 擋 | 提醒 |
| `git push` | 擋 | 擋 | 提醒 |
| `open-pushscan check` | 全部列出來 | 全部列出來 | 全部列出來 |
| GitHub Action | 擋 | 擋 | 擋 |

查不到 repo 是公開還是私人時（沒有網路、不在 GitHub、還沒設定遠端），一律當作公開。推到這台電腦上的資料夾，或推到設定裡 `private_hosts` 列出的公司內部主機，只會提醒。

## 指令

| 指令 | 做什麼 |
|---|---|
| `open-pushscan setup` | 第一次使用：安裝、找出指紋、設定團隊規則 |
| `open-pushscan check` | 馬上檢查這個 repo（還沒 commit 的修改，和還沒推上去的 commit） |
| `open-pushscan check --history` | 檢查整段歷史 |
| `open-pushscan publish-check` | 私人 repo 改公開前，該看的全部看一遍 |
| `open-pushscan allow 編號` | 上一份報告的第幾項以後不再提醒（會請你確認） |
| `open-pushscan mark private-only` | 把這個 repo 標成永遠不會公開，之後只提醒、不擋（會請你確認）；在後面加 `擁有者/名稱` 可以一次標好幾個，`mark normal` 改回來，`mark --list` 看清單 |
| `open-pushscan status` | 看裝好了沒、在檢查什麼 |
| `open-pushscan uninstall` | 移除（git、Claude Code、Codex 裡的都會拿掉） |

## 常見情況

**私人 repo 要改公開。** 跑 `open-pushscan publish-check`。它會檢查整段歷史、告訴你怎麼清，也會看 GitHub 上的 Release、issue、PR 和 wiki。要特別注意：改寫過歷史的 repo，GitHub 還是會留著舊的 commit，知道 commit 編號的人就讀得到。清好的歷史請推到一個全新的 repo，不要直接把舊的改成公開。

**永遠不會公開的 repo。** 例如個人筆記、公司的專案，跑一次 `open-pushscan mark private-only`，之後 commit 和 push 都只提醒。這個標記記在這台電腦上，不會放進 repo；換一台電腦要再標一次。跟放行一樣，只能在你自己開的終端機執行，AI 助手沒辦法替你標。

**commit 訊息一律用英文。** 在設定資料夾的 `config.ini` 加上下面這行，commit 訊息有中文、日文或韓文時就會擋下來。預設是關的；設定資料夾在哪裡，跑 `open-pushscan status` 就會顯示。

```ini
[open-pushscan]
commit_language = en
```

**commit 標題不要太長。** 同樣在 `config.ini` 加上 `commit_subject_max = 72`，標題（commit 訊息的第一行）超過 72 個字元就會擋下來，細節請寫在空一行之後的內文。預設是關的。

**團隊規則。** 在一個私人 GitHub repo 裡放 `.txt` 檔，一行一個名稱，再開讀取權限給團隊成員。每個人跑一次 `open-pushscan setup --team <網址>`，之後每天自動更新。

```
# 一般的字：當成完整的詞來比對，不分大小寫
Example Corp
project-falcon
# 正規表示式
re:\bEXC-\d{4}\b
```

**在 GitHub 上也檢查。** 在 repo 裡跑 `open-pushscan setup --github-action`，把它建好的檔案 commit 並推上去。之後 GitHub 每次收到推送或 PR 都會檢查，連在網頁上直接改的內容也擋得到。也可以自己加進 workflow：

```yaml
on: [push, pull_request]
permissions:
  contents: read
jobs:
  open-pushscan:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0  # 讓它看得到這次推送的每個 commit
      - uses: yu-ken0207/open-pushscan@v0
        with:
          team-rules: ${{ secrets.OPEN_PUSHSCAN_RULES }}  # 可以不加
```

在 GitHub 上它看不到你電腦的名稱和位址，所以只查其他項目：金鑰、內網 IP、本機路徑、個人資料、AI 工具檔案；把團隊規則存成名為 `OPEN_PUSHSCAN_RULES` 的 repo secret，也會一起查。

**用 pre-commit 框架的專案。** 如果專案用 [pre-commit](https://pre-commit.com) 管理 hook，就不要跑 `setup`（`setup` 裝好後，pre-commit 不會安裝它自己的 hook），改在專案的 `.pre-commit-config.yaml` 加上：

```yaml
repos:
  - repo: https://github.com/yu-ken0207/open-pushscan
    rev: v0.5.0
    hooks:
      - id: open-pushscan
      - id: open-pushscan-commit-msg
      - id: open-pushscan-pre-push
```

再執行 `pre-commit install -t pre-commit -t commit-msg -t pre-push`。

**repo 自己設了 hooks 資料夾。** 有些專案自己設了 `core.hooksPath`，會讓 open-pushscan 在那裡不起作用。`open-pushscan status` 會告訴你，也會教你怎麼接上。

**讓 AI 助手寫程式（Claude Code、Codex）。** `setup` 會在 Claude Code 和 Codex 的設定裡加一道檢查，擋下常見的繞過做法：`--no-verify`、改 `core.hooksPath`、改設定資料夾，以及執行 `open-pushscan allow` 或 `uninstall`。也會在它們的說明檔（`CLAUDE.md`、`AGENTS.md`）加一小段：照報告修改，覺得是誤判就來問你。Codex 要再做一步：打開 Codex 輸入 `/hooks`，信任 open-pushscan 的檢查。`open-pushscan status` 會顯示它們有沒有受到保護。

**這一次先跳過檢查。** `git push --no-verify` 會跳過所有檢查，請確定沒問題再用。

## 你的設定

全部放在你的電腦上（Linux 和 macOS 是 `~/.config/open-pushscan`，Windows 是 `%APPDATA%\open-pushscan`），不會放進任何 repo：

- `fingerprints.txt`：你的指紋，也就是會透露你身分的名稱和網路位址。想多查一個就加一行；不想查的，在那一行最前面加 `-`。
- `rules.txt`：你自己要查的詞或規則，格式跟團隊規則一樣。
- `allowed.json`：用 `open-pushscan allow` 放行的項目。

它只有一件事會連網：去問 GitHub 這個 repo 是不是公開的，而且不會用你的帳號登入。

## 需要什麼

Python 3.9 以上和 git。已經在 Linux 和 Windows 上測過，macOS 應該也能用。不用另外裝任何套件。

## 授權

Apache-2.0
