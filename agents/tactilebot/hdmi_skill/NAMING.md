# HDMI 命名規則

- Registry ID 採用 `<kind>.<task>_<what>.v<major>[.<minor>]`。HDMI 的 slot 以 `hdmi_` 開頭，後面寫明用途，例如 `skill.hdmi_insert.v5.1`。
- 通過准入的 `admitted` 節點才可設定 `use`（`collect` 或 `deploy`）。候選節點維持 `candidate`。
- 舊代碼用作別名。新文件和報告以描述性名稱為主，第一次提到時可在括號附舊代碼。
- 階段、門檻及指標使用 [naming.json](registry/naming.json) 的名稱。舊代碼和別名可查 [名稱對照表](GLOSSARY.md)。
- 新的執行目錄使用 `<YYYYMMDD>-<slot>-<purpose>`，slot 省略 `kind.`，例如 `20261207-hdmi_insert-collect`。凍結的 `var/` 路徑一律保留原名。
