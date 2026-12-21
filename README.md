# PDF 分区图修复工具

当科研图在 PDF 阅读器中显示正常，但用 Illustrator 打开后多个分区变成同一种颜色时，可以先用这个工具生成 RGB 副本，再打开副本编辑。

工具在本机读取 PDF 中的调色板，将符合条件的索引色像素展开成每通道 8 位的 RGB，保留图像尺寸、透明软蒙版和页面绘制指令。文字和矢量图形不会被整页栅格化。文件无需上传。

**请使用在阅读器里颜色正常的原始 PDF。** 如果错误的分区已经被保存进图像，工具无法根据错误颜色推断原始分区。

## macOS 应用

[下载应用压缩包](macos/PDF-Illustrator-RGB-Fix.zip) · [查看启动脚本](macos/launcher.applescript)

1. 在 GitHub 文件页点击 **Download raw file**，下载并解压 ZIP。
2. 双击「PDF 分区图修复」，选择一个或多个 PDF。也可以把文件拖到应用图标上。
3. 在原目录找到带 `_AI_RGB.pdf` 后缀的副本，用 Illustrator 打开。对照原图检查分区颜色、边界、图例和比例尺。

应用使用下列路径中的本机 Python 环境，需要装有 pypdf 和 Pillow。压缩包没有附带 Python 解释器。应用仅作本地临时签名，未经 Apple 公证。如果 macOS 阻止打开或电脑上没有该环境，可使用下方的 Python 版本。

```text
~/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3
```

## Python 版本

在仓库目录执行以下命令。示例使用 Python 3.12，安装依赖后可离线运行。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python repair.py "figure.pdf" "other figure.pdf"
```

Windows 可将以上示例中的 `python3` 换成 `py`，将 `.venv/bin/python` 换成 `.venv\Scripts\python.exe`。

## 处理范围

- 支持页面与嵌套 Form XObject 中的 1、2、4 位 Indexed / DeviceRGB 图像。可处理未压缩图像及常见的 Flate 压缩和 PNG 预测器组合。
- 文件按原路径另存。若已有 `figure_AI_RGB.pdf`，下一份会命名为 `figure_AI_RGB_2.pdf`。没有匹配图像时不生成文件。
- 8 位索引色图像不在转换范围内。加密、表单、部分签名或带 Illustrator 私有编辑数据的 PDF 会被跳过。请勿用此工具处理需要保留数字签名的文档。
- 遇到不支持的调色板、特殊掩模或解码参数时会停止处理该文件。批量处理时请逐个查看返回信息。
- 写入副本前会检查页数、绘制指令、图像尺寸、软蒙版和转换后像素。不同软件的导入效果仍需在目标版本中核对。

## 测试

```bash
.venv/bin/python -m unittest discover -s tests -v
```

测试在临时目录创建合成 PDF，覆盖奇数宽度的 1、2、4 位图像、透明软蒙版、绘制指令、跳过 8 位图像、同名文件保护和异常输入。另有测试核对应用压缩包中的 Python 脚本与仓库源码是否一致。
