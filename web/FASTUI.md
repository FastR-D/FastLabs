# FastUI 0.5.0

代码任务台、科研工作台和共享账号界面使用 [FastUI](https://github.com/FastR-D/FastUI) 的 [`@fastrd/ui-foundation@0.5.0`](https://www.npmjs.com/package/@fastrd/ui-foundation/v/0.5.0) 原生 HTML 组件。已提交浏览器所需的静态文件，运行时无需 npm、CDN 或前端构建。

## 页面接入

- 两个入口依次加载 `tokens.css`、`controls.css`，在正文前运行 `color-mode.js`。共享 `fastlabs-theme` 设置，默认跟随系统。业务样式负责页面布局、信息层级和窄屏换行，颜色、间距、字体与圆角引用共享变量。保留 FastUI 自身的焦点、触控和减少动画规则。
- 按钮、表单、分段选择、列表行、状态标记、进度、表格、空状态及反馈直接使用 `fastui-*` 类。选择器保留原生 `select` 与表单值，渲染后用 `enhanceSelect` 增强，替换节点前调用 `disposeSelect`。为下拉框显式设置可访问名称，避免弹层把所有候选项读成标题。
- 科研页签保留可分享的 URL。用 `tabNavigationIndex` 处理左右键、Home 和 End，同步选中态、焦点和对应面板。科研表单用 `syncDialog` 控制原生 `dialog`。账号与代码任务的确认窗直接调用原生 `showModal()`，共用 `fastui-dialog` 样式。按 Esc 先关闭展开的选项，再按一次退出对话框。

## 校验和升级

从仓库根目录执行以下命令。第一条读取固定的 npm 发布包，与已提交文件逐字节比对。离线时可在命令末尾添加 `--artifact /path/to/ui-foundation-0.5.0.tgz`。

```sh
python web/supply_fastui.py --check
python -m pytest -q tests/test_fastui.py
python -m pytest -q tests/fastui_browser_contract.py tests/research_browser_contract.py
```

升级时核对 npm 的版本、下载地址与发布包完整性，更新 `supply_fastui.py` 的版本和 SHA-256，执行 `python web/supply_fastui.py` 重新生成整个供应目录。保留许可证和声明，随版本复查组件契约与测试预期。请勿手改 `web/fastui/`。

常规测试核对清单、文件摘要和实际 HTTP 响应。浏览器用例另需 Playwright 和 Chromium，可设置 `FASTLAB_TEST_CHROMIUM` 指向本机可执行文件。CI 同时验证浏览器交互及解压后资源与源码一致。
