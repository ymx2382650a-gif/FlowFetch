Unicode true
ManifestDPIAware true
RequestExecutionLevel user
!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "x64.nsh"
!include "FileFunc.nsh"
!include "Sections.nsh"

!define APP "拾流 FlowFetch"
!define VER "1.0.1"
!define BRIDGE "app.flowfetch.desktop"
!define ROOT "..\.work\dist\FlowFetch"
!define REG_UN "Software\Microsoft\Windows\CurrentVersion\Uninstall\FlowFetch"
!define HOST_CHROME "Software\Google\Chrome\NativeMessagingHosts\app.flowfetch.desktop"
!define HOST_EDGE "Software\Microsoft\Edge\NativeMessagingHosts\app.flowfetch.desktop"
!define VERIFY "Software\FlowFetch-Test\Install"
!define MUI_ICON "..\assets\flow.ico"
!define MUI_UNICON "..\assets\flow.ico"
Name "${APP}"
BrandingText "拾流   ·   FlowFetch  ${VER}"
OutFile "..\.work\FlowFetch-Setup-x64.exe"
InstallDir "$LOCALAPPDATA\Programs\FlowFetch"
InstallDirRegKey HKCU "${REG_UN}" "InstallLocation"
ShowInstDetails show
ShowUninstDetails show
SetCompressor /SOLID lzma
SetCompressorDictSize 32
SetDatablockOptimize on
SetOverwrite on
VIProductVersion "1.0.1.0"
VIAddVersionKey /LANG=2052 "ProductName" "${APP}"
VIAddVersionKey /LANG=2052 "CompanyName" "FlowFetch"
VIAddVersionKey /LANG=2052 "FileDescription" "拾流 Windows 64 位安装程序"
VIAddVersionKey /LANG=2052 "LegalCopyright" "FlowFetch contributors"
VIAddVersionKey /LANG=2052 "FileVersion" "${VER}"
VIAddVersionKey /LANG=2052 "ProductVersion" "${VER}"
Var Testing

!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TITLE "安装拾流 FlowFetch"
!define MUI_WELCOMEPAGE_TEXT "在这台电脑上下载、转换、转写和剪辑媒体。离线模型已包含在安装包中。$\r$\n$\r$\n本程序仅为当前 Windows 用户安装。安装前请关闭正在运行的拾流。"
!define MUI_FINISHPAGE_RUN "$INSTDIR\FlowFetch.exe"
!define MUI_FINISHPAGE_RUN_TEXT "启动拾流"
!define MUI_FINISHPAGE_SHOWREADME "$INSTDIR\docs\使用手册.html"
!define MUI_FINISHPAGE_SHOWREADME_TEXT "打开使用手册"
!define MUI_FINISHPAGE_SHOWREADME_NOTCHECKED
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!define MUI_UNCONFIRMPAGE_TEXT_TOP "卸载拾流将移除安装文件、快捷方式和本版本的浏览器通信注册。已下载的文件、用户设置和工作记录将保留。请另行从浏览器的扩展管理页移除已手动加载的插件。"
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_UNPAGE_FINISH
!insertmacro MUI_LANGUAGE "SimpChinese"

Function .onInit
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "拾流需要 64 位 Windows 系统。" /SD IDOK
    SetErrorLevel 11
    Abort
  ${EndIf}
  SetShellVarContext current
  StrCpy $Testing 0
  ${GetParameters} $0
  ClearErrors
  ${GetOptions} $0 "/FLOWFETCH_TEST" $1
  IfErrors +2
    StrCpy $Testing 1
  ClearErrors
FunctionEnd

!macro VerifyClosed
  ${If} ${FileExists} "$INSTDIR\FlowFetch.exe"
    ClearErrors
    FileOpen $7 "$INSTDIR\FlowFetch.exe" a
    ${If} ${Errors}
      MessageBox MB_ICONSTOP "无法写入拾流主程序。请先退出拾流，再重新运行。" /SD IDOK
      SetErrorLevel 12
      Abort
    ${Else}
      FileClose $7
    ${EndIf}
  ${EndIf}
  ClearErrors
!macroend

Section "拾流主程序、媒体工具和离线模型（必选）" SecMain
  SectionIn RO
  ; Refuse a non-empty foreign folder instead of replacing unrelated files.
  ${If} ${FileExists} "$INSTDIR\*.*"
  ${AndIfNot} ${FileExists} "$INSTDIR\FlowFetch.version"
    FindFirst $0 $1 "$INSTDIR\*"
    test_dir:
      StrCmp $1 "" dir_ok
      StrCmp $1 "." check_next
      StrCmp $1 ".." check_next
      FindClose $0
      MessageBox MB_ICONSTOP "所选文件夹已包含其他文件，请选择空文件夹或现有的拾流安装目录。" /SD IDOK
      SetErrorLevel 13
      Abort
    check_next:
      FindNext $0 $1
      Goto test_dir
    dir_ok:
      FindClose $0
  ${EndIf}
  !insertmacro VerifyClosed
  SetOutPath "$INSTDIR"
  File /r "${ROOT}\*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  ${If} $Testing == 1
    FileOpen $0 "$INSTDIR\FlowFetch.test-install" w
    FileWrite $0 "Local test only"
    FileClose $0
    WriteRegStr HKCU "${VERIFY}" "InstallLocation" "$INSTDIR"
  ${Else}
    SetRegView 64
    WriteRegStr HKCU "${REG_UN}" "DisplayName" "${APP}"
    WriteRegStr HKCU "${REG_UN}" "DisplayVersion" "${VER}"
    WriteRegStr HKCU "${REG_UN}" "Publisher" "FlowFetch"
    WriteRegStr HKCU "${REG_UN}" "InstallLocation" "$INSTDIR"
    WriteRegStr HKCU "${REG_UN}" "UninstallString" '$\"$INSTDIR\Uninstall.exe$\"'
    WriteRegStr HKCU "${REG_UN}" "QuietUninstallString" '$\"$INSTDIR\Uninstall.exe$\" /S'
    WriteRegStr HKCU "${REG_UN}" "DisplayIcon" "$INSTDIR\FlowFetch.exe"
    WriteRegDWORD HKCU "${REG_UN}" "EstimatedSize" ${SIZEKB}
    WriteRegDWORD HKCU "${REG_UN}" "NoRepair" 1
    WriteRegDWORD HKCU "${REG_UN}" "NoModify" 1
    CreateDirectory "$SMPROGRAMS\拾流 FlowFetch"
    CreateShortCut "$SMPROGRAMS\拾流 FlowFetch\拾流.lnk" "$INSTDIR\FlowFetch.exe"
    CreateShortCut "$SMPROGRAMS\拾流 FlowFetch\使用手册.lnk" "$INSTDIR\docs\使用手册.html"
    CreateShortCut "$SMPROGRAMS\拾流 FlowFetch\卸载拾流.lnk" "$INSTDIR\Uninstall.exe"
  ${EndIf}
SectionEnd

Section "在桌面创建快捷方式" SecDesktop
  ${If} $Testing != 1
    CreateShortCut "$DESKTOP\拾流 FlowFetch.lnk" "$INSTDIR\FlowFetch.exe"
  ${EndIf}
SectionEnd

Section "注册 Chrome 和 Edge 本机通信" SecHost
  ${If} $Testing != 1
    SetRegView 64
    WriteRegStr HKCU "${HOST_CHROME}" "" "$INSTDIR\native-host.json"
    WriteRegStr HKCU "${HOST_EDGE}" "" "$INSTDIR\native-host.json"
    SetRegView 32
    WriteRegStr HKCU "${HOST_CHROME}" "" "$INSTDIR\native-host.json"
    WriteRegStr HKCU "${HOST_EDGE}" "" "$INSTDIR\native-host.json"
  ${EndIf}
SectionEnd

!insertmacro MUI_FUNCTION_DESCRIPTION_BEGIN
  !insertmacro MUI_DESCRIPTION_TEXT ${SecMain} "包含独立运行所需的程序、模型、扩展文件和本地帮助。无需另装 Python。"
  !insertmacro MUI_DESCRIPTION_TEXT ${SecDesktop} "创建当前用户的桌面快捷方式。"
  !insertmacro MUI_DESCRIPTION_TEXT ${SecHost} "允许本机浏览器将选中的资源发送给拾流。插件需要在浏览器中手动加载。"
!insertmacro MUI_FUNCTION_DESCRIPTION_END

!macro ClearHost KEY
  ReadRegStr $0 HKCU "${KEY}" ""
  ${If} $0 == "$INSTDIR\native-host.json"
    DeleteRegKey HKCU "${KEY}"
  ${EndIf}
!macroend

Section "Uninstall"
  SetShellVarContext current
  ${IfNot} ${FileExists} "$INSTDIR\FlowFetch.version"
    MessageBox MB_ICONSTOP "找不到本安装的版本标记，未删除任何文件。" /SD IDOK
    SetErrorLevel 14
    Abort
  ${EndIf}
  !insertmacro VerifyClosed
  SetOutPath "$TEMP"
  ${If} ${FileExists} "$INSTDIR\FlowFetch.test-install"
    ReadRegStr $1 HKCU "${VERIFY}" "InstallLocation"
    ${If} $1 == "$INSTDIR"
      DeleteRegKey HKCU "${VERIFY}"
      DeleteRegKey /ifempty HKCU "Software\FlowFetch-Test"
    ${EndIf}
    Delete "$INSTDIR\FlowFetch.test-install"
  ${Else}
    SetRegView 64
    ReadRegStr $1 HKCU "${REG_UN}" "InstallLocation"
    ${If} $1 == "$INSTDIR"
      !insertmacro ClearHost "${HOST_CHROME}"
      !insertmacro ClearHost "${HOST_EDGE}"
      SetRegView 32
      !insertmacro ClearHost "${HOST_CHROME}"
      !insertmacro ClearHost "${HOST_EDGE}"
      SetRegView 64
      DeleteRegKey HKCU "${REG_UN}"
      Delete "$DESKTOP\拾流 FlowFetch.lnk"
      Delete "$SMPROGRAMS\拾流 FlowFetch\拾流.lnk"
      Delete "$SMPROGRAMS\拾流 FlowFetch\使用手册.lnk"
      Delete "$SMPROGRAMS\拾流 FlowFetch\卸载拾流.lnk"
      RMDir "$SMPROGRAMS\拾流 FlowFetch"
    ${EndIf}
  ${EndIf}
  ; Exact allowlist generated from this build. Never remove an arbitrary folder tree.
  !include "..\.work\installed-files.nsh"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
