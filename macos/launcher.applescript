use scripting additions

on run
	try
		set pdfs to choose file with prompt "选择在预览中颜色正常的原始 PDF，可多选。副本会存入同一文件夹。" of type {"com.adobe.pdf"} with multiple selections allowed
		my processFiles(pdfs)
	on error errMsg number errNo
		if errNo is not -128 then display alert "未能选择文件" message errMsg
	end try
end run

on open pdfs
	my processFiles(pdfs)
end open

on convertPDFs(pdfs, rootPath)
	set py to (POSIX path of (path to home folder)) & ".cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3"
	set helper to rootPath & "Contents/Resources/repair.py"
	set commandLine to (quoted form of py) & " -I -B " & (quoted form of helper)
	repeat with pdfFile in pdfs
		set commandLine to commandLine & " " & quoted form of (POSIX path of (contents of pdfFile))
	end repeat
	return do shell script commandLine
end convertPDFs

on processFiles(pdfs)
	try
		set reportText to my convertPDFs(pdfs, POSIX path of (path to me))
		display dialog reportText & return & return & "原文件未改动。请用 Illustrator 打开同目录中带 _AI_RGB 的新 PDF，核对分区和图例。" with title "PDF 分区图修复" buttons {"好"} default button "好" with icon note
	on error errMsg number errNo
		if errNo is not -128 then display alert "未能完成处理" message ("请确认这台 Mac 上的 Codex Python 环境仍可使用，且选定的文件夹可写。" & return & errMsg)
	end try
end processFiles
