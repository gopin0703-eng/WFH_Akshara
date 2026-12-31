!macro customInstall
  ; Register akshara-agent:// custom protocol in HKCU for per-user and per-machine installs
  WriteRegStr HKCU "Software\Classes\akshara-agent" "" "URL:Akshara Work Intelligence Agent Protocol"
  WriteRegStr HKCU "Software\Classes\akshara-agent" "URL Protocol" ""
  WriteRegStr HKCU "Software\Classes\akshara-agent\DefaultIcon" "" "$INSTDIR\${APP_EXECUTABLE_FILENAME},0"
  WriteRegStr HKCU "Software\Classes\akshara-agent\shell\open\command" "" '"$INSTDIR\${APP_EXECUTABLE_FILENAME}" "%1"'
!macroend

!macro customUnInstall
  DeleteRegKey HKCU "Software\Classes\akshara-agent"
!macroend
