# ryanhsieh.xyz

Ryan Hsieh 的個人網站。

- 作品內容：`content/works/*.json`，用 Pages CMS（app.pagescms.org）編輯，設定在 `.pages.yml`。
- 圖片：`assets/works/`。
- 發布：每次推送到 main，GitHub Actions 會執行 `tools/build.py`，重新產生作品資料、每件作品的網址頁和 sitemap，再發布到 GitHub Pages。
- 根目錄的 `assets/works-data.js`、`assets/works-content.js`、作品資料夾與 `sitemap.xml` 都由 build 產生，內容請改 `content/works/`。
