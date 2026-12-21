# PDF 图文修复工具

为需要在 Adobe Illustrator 中继续编辑的科研图制作副本。图稿在本机处理，原件保留。

[下载 macOS 应用压缩包](macos/PDF-Illustrator-RGB-Fix.zip) · [Agent 调用指南](AGENTS.md) · [Agent Skill](SKILL.md) · [文字恢复源码](text_repair.py) · [图片修复源码](repair.py)

| 遇到的情况 | 选择 | 输入 | 输出 |
| --- | --- | --- | --- |
| 阅读器的颜色正常，Illustrator 里多个分区变为同色 | 图片变色 | 原始 PDF，可多选 | 同目录的 `*_AI_RGB.pdf` |
| 字母被选中后出现路径锚点，文字工具无法插入光标 | 文字转曲 | 单页 PDF 或兼容 PDF 的单画板 AI | 独立目录里的 AI、PDF 和核对报告 |

**若两种问题同时出现，先修复图片，再用 RGB 副本恢复文字。** 如果图片已经以错误颜色保存，请从颜色正常的版本开始。已锁定的实时文字请先解锁。扫描件、照片里的文字需另做 OCR。

## 让 AI Agent 直接使用

下载仓库源码后，进入仓库目录。已具备下方 Python 运行环境时，执行以下命令即可给 Codex 安装技能，也可以跳过安装直接使用命令行。

```bash
python3 install_skill.py
./pdf-illustrator doctor
./pdf-illustrator inspect "figure.pdf"
./pdf-illustrator repair --mode auto --output-dir "fixed" "figure.pdf"
```

在新的 Codex 会话中可以直接说「用 $pdf-illustrator-rgb-fix 修复这份图，保留原件，把可编辑副本和需核对的内容给我」。工具返回 JSON，调用时无需点击 Mac 应用的菜单。第一次控制 Illustrator 时，系统仍可能请求自动化权限。

支持 MCP 的客户端可按 [本地 stdio 配置](AGENTS.md#本地-mcp) 接入。CLI 和技能不依赖 MCP。

## macOS 快速上手

下载 ZIP 时在 GitHub 文件页面选择 **Download raw file**。解压并双击「PDF 图文修复」，也可以把待处理文件拖到图标上。首次使用前请确认下方的运行环境。

### 恢复转曲文字

1. 选 **文字转曲**，选择要继续编辑的图稿。一次处理一份，先保存当前编辑进度。
2. 如果有转曲前且能选中文字的同一张图，点 **选择参照 PDF**。只有整段轮廓与目标吻合时才会采用参照原文。其他对象仍会尝试本机字形匹配。
3. 没有参照文件时点 **直接识别**。工具会通过 Illustrator 尝试本机字体，按字形和间距重建文字。处理期间请等待 Illustrator 完成操作。
4. 打开与原件同目录的 `图稿名_editable` 文件夹。在 `review.txt` 查看匹配方式、位置、字体和待核对的文字。打开 `editable.ai`，按 **T** 点击文字继续编辑。`editable.pdf` 也保留了 Illustrator 编辑数据。

重复处理时结果目录自动编号。没有匹配项时只生成报告。未能确定的轮廓保留原样，报告仅列出通过初筛的对象。校验失败时不交付未验证的图稿。建议逐项核对负号、数字、单位、上下标和字体，尤其是形状相同但编码不同的符号，如 `µ` 与 `μ`。无参照模式对这两个同形符号使用 `µ`。

### 修复分区图颜色

选 **图片变色**，选择在 PDF 阅读器里颜色正常的文件。工具将低位深 RGB 索引色图像按调色板展开成每通道 8 位的 RGB。不会将整页转换成位图。生成副本后请对照原图检查分区、边界、图例与比例尺。已有同名副本时自动编号，未检测到目标图像时不生成新文件。

## 运行环境

文字模式需要 **macOS、桌面版 Adobe Illustrator 和本机字体**。已用 Illustrator 2024 (28.2) 验证。首次运行时，macOS 可能询问是否允许自动化控制 Illustrator。工具使用临时副本，调用 Illustrator 读取轮廓、保存和重开文件。请使用可信文件。

应用包含脚本，使用外部 Python。它优先读取 `~/.venvs/pdf-illustrator-rgb-fix/bin/python3`，其次尝试 Codex 本地运行环境的 `~/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3`。若没有可用环境，下载仓库源码，在仓库目录执行以下安装步骤，建议使用 Python 3.12。

```bash
python3 -m venv ~/.venvs/pdf-illustrator-rgb-fix
~/.venvs/pdf-illustrator-rgb-fix/bin/python3 -m pip install -r requirements.txt
```

应用为本地临时签名，未经 Apple 公证。如果系统阻止启动，可在审阅源码后使用命令行版本。图片模式只依赖 Python、pypdf 和 Pillow，也适用于其他平台。

## 命令行

在仓库目录执行，文件名换成实际路径。通过 `--font` 可优先尝试指定字体，参数是字体的 PostScript 名称。

```bash
source ~/.venvs/pdf-illustrator-rgb-fix/bin/activate
python repair.py "figure.pdf" "another.pdf"
python text_repair.py "outlined.pdf"
python text_repair.py "revised.ai" --reference "earlier.pdf" --font ArialMT
```

## 匹配与校验范围

- **文字** 支持部分水平、单行、单一字体的实色复合路径或字形组。直接识别尝试英文、数字、常见标点和部分科研符号，至少需两个字符且含字母或数字。参照模式还可尝试原稿中能提取的其他文本。最多尝试 10 种字体和 800 个参照片段。缺失字体、变形、旋转、特殊字距、逐字拆散和复杂混排都可能无法匹配。
- **校验** 比对轮廓锚点、曲线控制点、绕向与位置。重开 AI 和 PDF，核对新增文字的内容、字体、可编辑状态、重建后的轮廓及页面对象数量。图形相同不能保证字符语义完全一致。另存时 Illustrator 也会重新解释原稿中的其他对象，请对照原稿复核。
- **图片** 处理页面与嵌套 Form 中 1、2、4 位 Indexed / DeviceRGB 图像。支持未压缩和常见 Flate / PNG 预测器。写入前校验页面绘制指令、图像尺寸、透明软蒙版和像素。8 位索引色保持原样。含 Illustrator 私有编辑数据的 PDF 请用最初导出的文件做图片修复。
- 请先嵌入外链素材。加密、多画板、带表单或需要保留数字签名的文档不适合文字恢复。请保留原始可编辑文件。

## 测试与打包

```bash
python -m unittest discover -s tests -v
python macos/build.py
```

单元测试只使用合成数据，不需要 Illustrator。第二条命令需要 macOS，会重新编译启动器并更新仓库里的 ZIP。应用中的 Python 和 JSX 源码应与仓库一致。
