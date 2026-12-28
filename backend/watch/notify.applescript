-- triptych の通知係。ファイルを渡して開くと、1 行目を題・残りを本文にして通知を出す。通知を押すとこのアプリが開くので、triptych を開く
on open theFiles
	set theLines to paragraphs of (read (item 1 of theFiles) as «class utf8»)
	set AppleScript's text item delimiters to linefeed
	display notification ((rest of theLines) as text) with title (item 1 of theLines)
	delay 1
end open

on run
	do shell script "open -a \"$HOME/Applications/Chrome Apps.localized/triptych.app\" || open __URL__"
end run
