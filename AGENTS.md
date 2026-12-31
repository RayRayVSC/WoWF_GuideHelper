# 給 AI Agent 的說明

這個專案讀取《魔獸世界》的畫面、送出按鍵，讓角色跑到選定的暴風城 NPC 身邊，也能搭地鐵到鐵爐堡。環境需求和安裝步驟在 [README.md](README.md)。

這一頁說明每個指令會做什麼、有什麼風險、怎麼確認結果，以及程式怎麼分工。要不要做，由你和使用者決定。

## 風險

| 動作 | 會發生什麼 | 可能的後果 |
|---|---|---|
| 執行「會操作角色的指令」 | 程式把按鍵送進遊戲視窗，角色馬上移動 | 使用者正在玩的話，控制權會被搶走。角色可能撞牆、落水、被攻擊或死亡。自動操作可能違反遊戲的使用條款，帳號可能受到處分 |
| 走路中直接結束程序 | 程式來不及放開按鍵 | 按鍵可能卡在按下的狀態，角色一直往前跑。送一次 Ctrl+C 時，程式會先放開按鍵再結束 |
| 同時執行兩趟 | 第二趟會被互斥鎖擋下：`Local\WoWF_NavMenuWalk`、`Local\WoWF_NavDriveLive`、`Local\WowHelperDriver` | 繞過互斥鎖，兩個程式會同時送按鍵，角色往哪裡走無法預期 |
| 刪除停止旗標或安全鎖 | 下一趟可以出發 | 旗標代表上一趟停在不確定的地方，例如水裡或高處邊緣。沒看畫面就繼續，角色可能落水或摔死 |
| 前往王座廳，或去找達舍爾·石拳 | 那裡有精英或敵對的 NPC | 角色可能死亡，已經發生過。選單會多要求一次確認 |
| 滑鼠停在遊戲視窗上 | 提示框可能遮住小地圖 | 程式分不清提示框和水面，會停下來 |
| 走路後提交 git | 走路會改寫 `data\nav\` 裡受版本控制的檔案 | 使用者的角色編號和走路紀錄可能一起提交，見「個人資料在哪裡」 |

## 安裝與檢查

```powershell
.\setup.bat --json                                   # 安裝，結果用 JSON 回報，不會停下來問
python -B wowhelper\check_env.py --json              # 環境測試缺什麼
python -B wowhelper\check_env.py --for walk --json   # 實際走路缺什麼
```

三個指令的退出碼相同：0 是齊全，1 是有缺，2 是用法錯誤。`check_env.py` 只讀不寫，也不送按鍵。

**`setup.bat`**：可以重複執行，已完成的步驟會略過。沒有遊戲也能裝到能做環境測試的程度，這時退出碼是 1。

- `ready` 有 `dry`（環境測試）和 `walk`（實際走路）兩欄，`true` 代表可以用了。
- `steps` 是每一步的狀態。`needs_yes` 代表要先同意，`argument` 欄是表示同意的參數。
- `next` 是還要處理的事，`text` 欄寫了做法。

| 參數 | 作用 |
|---|---|
| `--only 步驟名[,步驟名]` | 只做這幾步。步驟名在 `steps` 的 `name` 欄 |
| `--game 資料夾` | 指定遊戲的位置 |
| `--addon`、`--no-addon` | 同意或略過把 NavHud 複製到遊戲的插件資料夾 |
| `--window` | 同意把遊戲視窗調成 2370×1333。遊戲要開著 |
| `--character` | 同意記住目前登入的角色。遊戲要開著，角色要在遊戲世界裡 |

## 離線指令

先執行過 `setup.bat`，套件才會裝在專案自己的 `.venv` 裡。指令在專案根目錄執行，都不送按鍵。產生立體地圖需要裝好的遊戲，其餘不需要。全部通過代表安裝、選單和資料正常，不代表角色走得到。

| 目的 | 指令 | 正常結果 |
|---|---|---|
| 選單自測 | `.venv\Scripts\python.exe -B -X utf8 wowhelper\navmenu.py --selftest` | 最後一行 `selftest: 0 failed` |
| 測試 | `.venv\Scripts\python.exe -B -X utf8 -m pytest -q wowhelper\tests` | 沒有 failed，約 5 到 10 分鐘。工具會自動逾時的話，放背景執行 |
| 選單的完整測試 | `.venv\Scripts\python.exe -B -X utf8 wowhelper\navmenu_test.py` | 最後一行 `0 failed`，約 1 分鐘。skipped 是需要原開發電腦資料的項目 |
| 開選單，不走路 | `wowhelper\navmenu_dry.bat`，或 `.venv\Scripts\python.exe -B -X utf8 wowhelper\navmenu.py --lines` | 畫面標示〔環境測試〕 |
| 編譯執行器 | `.venv\Scripts\python.exe -B wowhelper\build_nav.py` | 產生 `config.json` 的 `exe` 指定的檔案 |
| 產生立體地圖 | `.venv\Scripts\python.exe -B wowhelper_dev\mesh3d\build_mesh3d.py` | 最後一行「立體地圖完成」，約 2 分鐘。遊戲更新後加 `--force` 重做 |

`--lines` 只收打字的編號，適合用程式操作。把每一步寫成一行，從標準輸入送進去：`1` 選暴風城、`/名字` 搜尋、`b` 返回、`q` 離開。

## 會操作角色的指令

以下指令會送按鍵，角色會動：

- `wowhelper\navmenu.bat`，以及 `navmenu.py --live`
- `nav_supervisor.py`、`navgo.sh`、`navgo_wait.sh`、`menu_round_batch.sh`
- `navdrive.py` 的 `go`、`visit`、`campaign`、`verify`、`survey`、`corpserun`
- `hand_1126\` 和 `tram_hand\` 裡的 `.sh`
- 執行器 `nav_*.exe` 的 `walk2`、`interact2`、`key`、`click` 等步驟

執行器的 `hud` 和 `hudlog` 只讀畫面，不送按鍵。

### 啟動程式的退出碼

`nav_supervisor.py` 和 `navgo.sh` 共用：

| 代碼 | 意思 |
|---|---|
| 0 | 走路程式有執行。真正的結果在紀錄檔的 `exit=` 那一行 |
| 2 | 讀不到色塊、角色或地圖不對、角色在移動，或正在打字 |
| 3 | 安全鎖或停止旗標還在，遊戲畫面會顯示角色停在哪裡 |
| 4、6 | 另一個程式沒有結束（只有 `navgo.sh`） |
| 5 | 遊戲畫面張數太低 |
| 9 | 用法錯誤 |
| 130 | 使用者取消 |
| 131 | 已經取消，但沒能確認走路程式結束。停止旗標會留著，角色可能還在動 |

## 程式地圖

| 檔案（`wowhelper\`） | 職責 |
|---|---|
| `navmenu.py`、`navmenu_report.py` | 選單、走法選擇、出發前檢查 |
| `nav_supervisor.py` | 出發前關卡、啟動與取消走路程式 |
| `navdrive.py` | 走路流程：規劃、走每一段、與 NPC 對話、安全停止 |
| `nav_planner_v2.py`、`corridor_map.py`、`corridor_smooth.py` | 路網和路線規劃 |
| `navgap.py` | 路網接不上時改排可用的路線 |
| `navmap.py` | 地圖資料的讀寫與舊路網引擎 |
| `navlock.py`、`safety_latch.py`、`navmenustop.py` | 互斥鎖、安全鎖、停止 |
| `WowHelper.cs`、`WowHelperNav.cs` | 執行器：抓畫面、解碼色塊、送按鍵 |
| `addon\NavHud\` | 遊戲插件，把座標和狀態畫成色塊 |
| `hand_1126\` | 特殊走法：室內路線、法師塔、找會走動的 NPC |
| `tram_hand\` | 搭地鐵到鐵爐堡 |
| `check_env.py`、`setup_all.py`、`build_nav.py`、`navhome.py` | 環境檢查、安裝、編譯執行器、找出專案和遊戲的位置 |

`wowhelper_dev\mesh3d\code\` 是立體地圖的規劃器，`wowhelper_dev\water_margin\` 判斷路線離水和落差多遠。立體地圖取自使用者自己的遊戲檔案，內容的版權屬於遊戲公司，公開散布可能侵權。

| 設定與資料 | 內容 |
|---|---|
| `data\nav\config.json` | 執行器檔名、角色編號（`navchar:`）、走路參數 |
| `data\npcmenu\menu_config.json` | 選單設定 |
| `data\npcmenu\ui_text.tsv` | 選單顯示的文字 |
| `data\npcmenu\npcs.tsv`、`quests.tsv` | NPC 和任務，由 `npcmenu_build.py` 產生。手動修改的內容，下次產生時會被蓋掉 |
| `data\nav\1453\` | 暴風城的路網、目標清單和要避開的區域。走路後會加進使用者自己的紀錄 |

地圖編號 1453 是暴風城，1455 是鐵爐堡。座標是地圖百分比，暴風城的 x 差 1 等於 17.7 碼，y 差 1 等於 11.8 碼。

## 改程式前值得知道的事

- **執行器的紀錄**：編譯後，執行檔和兩個 `.cs` 的指紋會寫進 `nav_build.json`（不進 git）。改了 `.cs` 之後，`navmenu.bat` 開啟時會問要不要重新編譯。直接執行 `navmenu.py` 不會問，用的還是舊的執行檔。去法師塔的傳送門時，指紋不符就不讓角色出發。
- **看起來像註解的指令**：路線檔裡的 `# portalend x y` 會被執行器讀取，代表走進傳送門後在哪裡落地。刪掉的話，角色過了傳送門就會停住。
- **編碼**：`.py`、`.cs`、`.sh` 是純 ASCII、LF 換行、沒有 Tab，測試會檢查。中文文字都在 `ui_text.tsv`。
- **C# 版本**：Windows 內建的編譯器只認得 C# 5 語法。
- **按鍵保護**：每次送按鍵前都會重讀畫面，並限制次數。少了這兩項，畫面卡住時會重複送出同一個鍵。
- **測試用的鎖**：測試都用 `Local\WoWF_TEST_` 開頭的名稱。用正式名稱的話，會擋住使用者正在走的那一趟。
- **離線測試的範圍**：測試通過只代表計算正確。站位、水邊、落差和 NPC 的位置，要在遊戲裡走過才知道。

現有路線依下列條件設計，偏離時容易撞牆、超出互動距離或在途中停住：

- 全程用跑的，離 NPC 3 碼以內才會用走的。
- 左轉和右轉之間至少隔 0.5 秒。
- 途中停頓不超過 0.3 秒。
- 站在離 NPC 2.0 到 3.5 碼的位置，按一次互動鍵就能開視窗。

## 個人資料在哪裡

| 位置 | 內容 | git 會不會包含 |
|---|---|---|
| `data\nav\config.json` 的 `navchar:` | 角色編號 | 會，這個檔案受版本控制 |
| `data\nav\` 底下的 `.tsv` | 走過的路、時間和場次 | 會，部分檔案受版本控制 |
| `logs\`、截圖、`data\npcmenu\menu_runs.tsv` | 每一趟的紀錄和畫面，可能出現角色名、伺服器名和聊天內容 | 不會，`.gitignore` 已排除 |
| `wowhelper_dev\mesh3d\raw`、`out` | 取自遊戲檔案的地圖 | 不會，`.gitignore` 已排除 |

安裝程式會讓 git 略過前兩項的變動。解除之後，或在另一份副本裡，這些內容就可能跟著提交出去。`git diff --cached` 可以看到即將提交的內容。
