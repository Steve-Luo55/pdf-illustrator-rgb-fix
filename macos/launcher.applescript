use scripting additions

on run
    my dispatch({})
end run

on open selectedFiles
    my dispatch(selectedFiles)
end open

on dispatch(selectedFiles)
    try
        set action to button returned of (display dialog "请选择要修复的问题。" & return & return & "图片变色    批量转换低位深索引色 PDF" & return & "文字转曲    用 Illustrator 恢复单页上的文字轮廓" with title "PDF 图文修复" buttons {"取消", "图片变色", "文字转曲"} cancel button "取消" default button "文字转曲")
        set rootPath to POSIX path of (path to me)
        if action is "图片变色" then
            if (count selectedFiles) is 0 then set selectedFiles to choose file with prompt "选择原始 PDF，可多选。请使用预览中颜色正常的版本。" of type {"com.adobe.pdf"} with multiple selections allowed
            set summary to my runTool("repair.py", selectedFiles, missing value, rootPath)
            set guidanceText to "用 Illustrator 打开同目录中带 _AI_RGB 的副本，核对图片和图例。"
        else
            if (count selectedFiles) is 0 then set selectedFiles to {choose file with prompt "选择含转曲文字的单页 PDF 或兼容 PDF 的 AI 文件"}
            if (count selectedFiles) is not 1 then
                display alert "文字转曲模式每次处理一份图稿" message "请先选择待修复文件，下一步可再选一份早期 PDF 作为参照。"
                return
            end if
            set refFile to missing value
            set modeChoice to button returned of (display dialog "有同一张图转曲前的 PDF 吗？" & return & return & "有参照时优先使用与轮廓匹配的原文。直接识别会尝试本机字体，无法确认的轮廓保持不变。" with title "恢复转曲文字" buttons {"取消", "直接识别", "选择参照 PDF"} cancel button "取消" default button "直接识别")
            if modeChoice is "选择参照 PDF" then set refFile to choose file with prompt "选择含可编辑文字的早期单页 PDF" of type {"com.adobe.pdf"}
            set summary to my runTool("text_repair.py", selectedFiles, refFile, rootPath)
            set guidanceText to "请先阅读结果目录中的 review.txt，核对单位、负号和字形。"
        end if
        display dialog summary & return & return & guidanceText with title "PDF 图文修复" buttons {"好"} default button "好" with icon note
    on error errMsg number errNo
        if errNo is not -128 then display alert "未能完成处理" message errMsg
    end try
end dispatch

on runTool(toolName, inputs, refFile, rootPath)
    set homeDir to POSIX path of (path to home folder)
    set candidates to {homeDir & ".venvs/pdf-illustrator-rgb-fix/bin/python3", homeDir & ".cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3"}
    set py to ""
    repeat with candidate in candidates
        try
            do shell script "test -x " & quoted form of (contents of candidate)
            set py to contents of candidate
            exit repeat
        end try
    end repeat
    if py is "" then error "未找到 Python 环境，请按仓库 README 的安装步骤配置依赖。"
    set helper to rootPath & "Contents/Resources/" & toolName
    set commandLine to (quoted form of py) & " -I -B " & (quoted form of helper)
    repeat with inputFile in inputs
        set commandLine to commandLine & " " & quoted form of (POSIX path of (contents of inputFile))
    end repeat
    if refFile is not missing value then set commandLine to commandLine & " --reference " & quoted form of (POSIX path of refFile)
    return do shell script commandLine
end runTool
