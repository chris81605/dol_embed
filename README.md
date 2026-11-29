# DoL Embed

Degrees of Lewdity 內嵌模組管理工具，可將外部 ZIP 模組直接整合至已包含 ModLoader 的遊戲 HTML 本體。

支援互動式終端介面（UI）及快速指令模式（CLI），可於 Termux 等 Python 環境中使用，無須安裝額外的 Python 套件。

## 主要功能

- 依照 `modList.json` 批次整合模組。
- 查看、搜尋及管理已內嵌模組。
- 更新、覆蓋及移除指定模組。
- 匯出全部或指定的內嵌模組，自動產生 `modList.json`。
- 依照 `modList.json` 反向移除同名內嵌模組。
- 檢查模組清單及 ZIP 基本有效性。
- 修改遊戲本體前自動備份，支援備份還原。
- 內建完整中文使用說明。

## 使用方式

請準備一個至少已整合 ModLoader 的遊戲 HTML 本體。

建議將工具、遊戲本體及 `modList.json` 放在同一個資料夾，並於該目錄下執行：

```bash
python dol_embed.py
```

腳本可自行重新命名，以下指令皆以 `dol_embed.py` 為例，請依實際檔名調整。

預設遊戲檔名為 `Degrees of Lewdity.html`，若檔名或存放位置不同，可於工具內自行設定。

### modList.json 格式範例

```json
[
  "./GameOriginalImagePack-0.5.12.13.mod.zip",
  "./ModI18N-0.5.12.13-chs-1.0.1a.mod.zip"
]
```

支援中文路徑、空格及多層子目錄。

請勿在模組清單中使用 `../`，以避免 ModLoader 無法正確解析路徑。

### 快速指令

查看指令及參數：

```bash
python dol_embed.py --help
```

查看完整使用說明：

```bash
python dol_embed.py help
```

## ⚠️ 重要注意事項

內嵌模組以 Base64 格式存放於遊戲 HTML 中，**編碼後的資料大小約為原始 ZIP 的 1.33 倍**，實際載入時可能占用更多記憶體。

**不建議將大量圖片資源、美化模組及服裝資源包全部內嵌。**

遊戲本體過大可能導致啟動緩慢、記憶體占用過高，甚至因瀏覽器記憶體不足而無法載入遊戲。

請依照裝置效能選擇需要內嵌的模組，其餘模組仍可透過 ModLoader 的其他載入方式使用。

## 其他說明

- 不修改 ModLoader 核心。
- 不修改原始 modList.json 及外部模組 ZIP。
- 不停用 ModLoader 原有的其他模組載入方式。
- 模組基本檢查通過不代表模組之間不存在相容性問題。

目前仍為實驗性工具，使用前請妥善保留原始遊戲本體。
