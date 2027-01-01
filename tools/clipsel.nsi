; Installationsprogramm für Windows. Aufruf über tools/windows_paket.py:
; makensis -INPUTCHARSET UTF8 -DVERSION=0.1.0 -DKENNUNG=Clipsel.Programm -DORDNER=<fertiger Ordner> -DSYMBOL=<clipsel.ico> -DNSISTEXT=<NSIS.txt> -DZIEL=<Clipsel-Setup.exe> clipsel.nsi
; Installiert nur für das eigene Benutzerkonto, ohne Administratorrechte.
Unicode true
Target x86-unicode ; nur das bringt NSIS überall mit: amd64 haben die Pakete von Linux, das für Windows nicht. Was installiert wird, ist 64 Bit
!include MUI2.nsh
!include LogicLib.nsh
!include WinVer.nsh
!include x64.nsh
!include FileFunc.nsh
!include Sections.nsh
!include WordFunc.nsh
!include Win\COM.nsh
!include Win\Propkey.nsh

Name "Clipsel"
OutFile "${ZIEL}"
RequestExecutionLevel user
InstallDir "$LOCALAPPDATA\Programs\Clipsel"
SetCompressor /SOLID lzma
AllowSkipFiles off ; sonst überginge „File“ mit /S, was es nicht schreiben kann, und das Setup meldete trotz halber Fassung Erfolg
BrandingText "Clipsel ${VERSION}"

!define DEINSTALLATION "Software\Microsoft\Windows\CurrentVersion\Uninstall\Clipsel"
!define AUTOSTART "Software\Microsoft\Windows\CurrentVersion\Run"
!define FREIGABE "Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
!define STARTZEILE '"$INSTDIR\python\pythonw.exe" -m clipping --leise'

VIProductVersion "${VERSION}.0"
VIAddVersionKey ProductName "Clipsel"
VIAddVersionKey FileDescription "Clipsel installieren"
VIAddVersionKey FileVersion "${VERSION}"
VIAddVersionKey ProductVersion "${VERSION}"
VIAddVersionKey LegalCopyright "GPL-3.0"

!define MUI_ICON "${SYMBOL}"
!define MUI_UNICON "${SYMBOL}"
!define MUI_ABORTWARNING
!define MUI_COMPONENTSPAGE_NODESC
!define MUI_FINISHPAGE_RUN
!define MUI_FINISHPAGE_RUN_FUNCTION starte
!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!define MUI_UNCONFIRMPAGE_TEXT_TOP "$(BLEIBT)"
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "German"
!insertmacro MUI_LANGUAGE "English"

LangString LAEUFT ${LANG_GERMAN} "Clipsel läuft noch, vielleicht speichert es gerade eine Aufnahme. Warte einen Moment und versuche es dann noch einmal. Hilft das nicht, beende Clipsel in den Einstellungen."
LangString LAEUFT ${LANG_ENGLISH} "Clipsel is still running and may be saving a recording. Wait a moment, then try again. If that doesn’t help, quit Clipsel in its settings."
LangString BESETZT ${LANG_GERMAN} "Diese Datei ist noch in Benutzung:$\r$\n$0$\r$\n$\r$\nSchließe das Programm, das sie offen hat, und versuche es dann noch einmal. Bisher ist nichts ersetzt."
LangString BESETZT ${LANG_ENGLISH} "This file is still in use:$\r$\n$0$\r$\n$\r$\nClose the program that has it open, then try again. Nothing has been replaced yet."
LangString ZU_ALT ${LANG_GERMAN} "Clipsel braucht Windows 10 oder 11 mit 64 Bit. Auf diesem Computer läuft es nicht."
LangString ZU_ALT ${LANG_ENGLISH} "Clipsel needs 64-bit Windows 10 or 11. It can’t run on this computer."
LangString DESKTOP ${LANG_GERMAN} "Symbol auf dem Desktop"
LangString DESKTOP ${LANG_ENGLISH} "Desktop icon"
LangString MITSTART ${LANG_GERMAN} "Mit Windows starten"
LangString MITSTART ${LANG_ENGLISH} "Start with Windows"
LangString BLEIBT ${LANG_GERMAN} "Clipsel wird entfernt. Deine Clips, Einstellungen und Zwischendaten bleiben."
LangString BLEIBT ${LANG_ENGLISH} "Clipsel will be removed. Your clips, settings and temporary data stay."

; Bittet ein laufendes Clipsel, sich zu beenden, und wartet, bis eine offene Aufnahme gespeichert ist.
!macro BEENDE_CLIPSEL un
Function ${un}beendeClipsel
  nochmal:
  FindWindow $0 "ClipselSchleife"
  ${If} $0 != 0
    System::Call 'user32::PostMessageW(p r0, i 0x10, p 0, p 0)'
    ${For} $1 1 60
      Sleep 250
      FindWindow $0 "ClipselSchleife"
      ${If} $0 = 0
        ${ExitFor}
      ${EndIf}
    ${Next}
    ${If} $0 != 0
      MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "$(LAEUFT)" /SD IDCANCEL IDRETRY nochmal
      SetErrorLevel 2
      Abort
    ${EndIf}
    Sleep 1000 ; der Prozess gibt seine Dateien erst kurz nach dem Fenster frei
  ${EndIf}
FunctionEnd
!macroend
!insertmacro BEENDE_CLIPSEL ""
!insertmacro BEENDE_CLIPSEL "un."

; Löscht einen Ordner samt Inhalt. „RMDir /r“ ginge durch einen Verweis (Junction, symbolische Verknüpfung) hindurch und löschte, was
; dahinter liegt. Hier verschwindet nur der Verweis selbst.
!macro LOESCHE un
Function ${un}loesche
  Exch $0 ; Ordner
  Push $1
  Push $2
  System::Call 'kernel32::GetFileAttributesW(w r0) i.r1'
  ${If} $1 != -1
    IntOp $1 $1 & 0x400 ; FILE_ATTRIBUTE_REPARSE_POINT
    ${If} $1 = 0
      FindFirst $1 $2 "$0\*.*"
      ${DoWhile} $2 != ""
        ${If} $2 != "."
        ${AndIf} $2 != ".."
          ${If} ${FileExists} "$0\$2\*.*"
            Push "$0\$2"
            Call ${un}loesche
          ${Else}
            Delete "$0\$2"
          ${EndIf}
        ${EndIf}
        FindNext $1 $2
      ${Loop}
      FindClose $1
    ${EndIf}
    RMDir "$0"
  ${EndIf}
  Pop $2
  Pop $1
  Pop $0
FunctionEnd

; „programm“ zuletzt: Daran erkennt das Entfernen, dass es im richtigen Ordner ist
Function ${un}loescheTeile
  Push "$INSTDIR\python"
  Call ${un}loesche
  Push "$INSTDIR\lizenzen"
  Call ${un}loesche
  Push "$INSTDIR\programm"
  Call ${un}loesche
FunctionEnd
!macroend
!insertmacro LOESCHE ""
!insertmacro LOESCHE "un."

; Erwartet auf dem Stapel eine Datei oder einen Ordner und legt dafür die erste Datei darin hin, die sich gerade nicht ersetzen lässt, sonst "".
Function findeBesetzte
  Exch $0
  Push $1
  Push $2
  Push $3
  StrCpy $3 ""
  System::Call 'kernel32::GetFileAttributesW(w r0) i.r1'
  ${If} $1 <> -1
    IntOp $2 $1 & 0x400 ; FILE_ATTRIBUTE_REPARSE_POINT: Was hinter einem Verweis liegt, bleibt ohnehin
    IntOp $1 $1 & 0x10 ; FILE_ATTRIBUTE_DIRECTORY
    ${If} $2 <> 0
    ${ElseIf} $1 = 0
      ; Schreiben und Löschen (GENERIC_WRITE | DELETE), ohne andere auszusperren. Das scheitert auch bei einem laufenden Programm.
      System::Call 'kernel32::CreateFileW(w r0, i 0x40010000, i 7, p 0, i 3, i 0, p 0) p.r1 ?e'
      Pop $2 ; GetLastError
      ${If} $1 <> -1
        System::Call 'kernel32::CloseHandle(p r1)'
      ${ElseIf} $2 = 32 ; ERROR_SHARING_VIOLATION. Ein Schreibschutz etwa stört nicht, den nimmt NSIS weg
        StrCpy $3 $0
      ${EndIf}
    ${Else}
      FindFirst $1 $2 "$0\*.*"
      ${DoWhile} $2 != ""
        ${If} $2 != "."
        ${AndIf} $2 != ".."
          Push "$0\$2"
          Call findeBesetzte
          Pop $3
          ${If} $3 != ""
            ${ExitDo}
          ${EndIf}
        ${EndIf}
        FindNext $1 $2
      ${Loop}
      FindClose $1
    ${EndIf}
  ${EndIf}
  StrCpy $0 $3
  Pop $3
  Pop $2
  Pop $1
  Exch $0
FunctionEnd

!macro BESETZT NAME
  ${If} $0 == ""
    Push "$INSTDIR\${NAME}"
    Call findeBesetzte
    Pop $0
  ${EndIf}
!macroend

; Hält jemand eine Datei der alten Fassung fest, bliebe beim Ersetzen von beiden nur die Hälfte. Deshalb sieht das Setup nach, bevor es
; etwas löscht. Ein Virenscanner oder ein endender Prozess lässt meist gleich wieder los, darum erst nach fünf Sekunden eine Meldung.
Function warteAufDateien
  nochmal:
  ${For} $1 1 20
    StrCpy $0 ""
    !insertmacro BESETZT python
    !insertmacro BESETZT programm
    !insertmacro BESETZT lizenzen
    !insertmacro BESETZT LIES-MICH.txt
    !insertmacro BESETZT "Clipsel starten.cmd"
    !insertmacro BESETZT Selbsttest.cmd
    !insertmacro BESETZT Deinstallieren.exe
    ${If} $0 == ""
      Return
    ${EndIf}
    Sleep 250
  ${Next}
  MessageBox MB_RETRYCANCEL|MB_ICONEXCLAMATION "$(BESETZT)" /SD IDCANCEL IDRETRY nochmal
  SetErrorLevel 2
  Abort
FunctionEnd

; Legt eine Verknüpfung an und gibt ihr die Kennung, unter der auch das Fenster in der Taskleiste steht. Ohne sie wäre ein
; angeheftetes Clipsel ein zweites Symbol neben dem laufenden. Scheitert das, bleibt die Verknüpfung ohne Kennung brauchbar.
!macro VERKNUEPFE DATEI
  CreateShortcut "${DATEI}" "$INSTDIR\python\pythonw.exe" "-m clipping" "$INSTDIR\programm\clipping\ui\clipsel.ico"
  Push "${DATEI}"
  Call kennzeichne
!macroend

Function kennzeichne
  Exch $0 ; Pfad der Verknüpfung
  Push $1 ; IShellLink
  Push $2 ; IPersistFile
  Push $3 ; IPropertyStore
  Push $4 ; PROPERTYKEY
  Push $5 ; Text
  Push $6 ; PROPVARIANT
  Push $7
  !insertmacro ComHlpr_CreateInProcInstance ${CLSID_ShellLink} ${IID_IShellLink} r1 ""
  ${If} $1 P<> 0
    ${IUnknown::QueryInterface} $1 '("${IID_IPersistFile}",.r2)'
    ${If} $2 P<> 0
      ${IPersistFile::Load} $2 '("$0",${STGM_READWRITE}).r7'
      ${If} $7 = 0
        ${IUnknown::QueryInterface} $1 '("${IID_IPropertyStore}",.r3)'
        ${If} $3 P<> 0
          System::Call '*${SYSSTRUCT_PROPERTYKEY}(${PKEY_AppUserModel_ID})p.r4'
          System::Call '*(&w64 "${KENNUNG}")p.r5'
          System::Call '*${SYSSTRUCT_PROPVARIANT}(${VT_LPWSTR},,p r5)p.r6'
          ${IPropertyStore::SetValue} $3 '($4,$6).r7'
          ${If} $7 = 0
            ${IPropertyStore::Commit} $3 ""
            ${IPersistFile::Save} $2 '("$0",1)'
          ${EndIf}
          System::Free $6
          System::Free $5
          System::Free $4
          ${IUnknown::Release} $3 ""
        ${EndIf}
      ${EndIf}
      ${IUnknown::Release} $2 ""
    ${EndIf}
    ${IUnknown::Release} $1 ""
  ${EndIf}
  Pop $7
  Pop $6
  Pop $5
  Pop $4
  Pop $3
  Pop $2
  Pop $1
  Pop $0
FunctionEnd

Function starte
  SetOutPath "$INSTDIR"
  Exec '"$INSTDIR\python\pythonw.exe" -m clipping'
FunctionEnd

Section "Clipsel"
  SectionIn RO
  Call beendeClipsel
  Call warteAufDateien
  ; Nur die eigenen Unterordner ersetzen, damit keine Reste einer früheren Fassung bleiben
  Call loescheTeile
  SetOutPath "$INSTDIR"
  File /r "${ORDNER}\*"
  SetOutPath "$INSTDIR\lizenzen"
  File "/oname=NSIS.txt" "${NSISTEXT}"
  SetOutPath "$INSTDIR" ; auch der Arbeitsordner der Verknüpfungen
  WriteUninstaller "$INSTDIR\Deinstallieren.exe"
  !insertmacro VERKNUEPFE "$SMPROGRAMS\Clipsel.lnk"
  ; Der Programmordner liegt versteckt unter AppData: Ohne diesen Eintrag fände niemand den Selbsttest. Ohne Kennung, er ist nicht Clipsel.
  CreateShortcut "$SMPROGRAMS\Clipsel Selbsttest.lnk" "$INSTDIR\Selbsttest.cmd" "" "$INSTDIR\programm\clipping\ui\clipsel.ico"
  ; Wer Clipsel mit Windows startet, meint ab jetzt diese Fassung, auch wenn bisher eine andere eingetragen war, etwa aus der ZIP-Datei.
  ; Ob der Eintrag im Task-Manager abgeschaltet ist, bleibt dabei, wie es war.
  ReadRegStr $0 HKCU "${AUTOSTART}" "Clipsel"
  ${If} $0 != ""
    WriteRegStr HKCU "${AUTOSTART}" "Clipsel" '${STARTZEILE}'
  ${EndIf}
  WriteRegStr HKCU "${DEINSTALLATION}" "DisplayName" "Clipsel"
  WriteRegStr HKCU "${DEINSTALLATION}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${DEINSTALLATION}" "DisplayIcon" "$INSTDIR\programm\clipping\ui\clipsel.ico"
  WriteRegStr HKCU "${DEINSTALLATION}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${DEINSTALLATION}" "UninstallString" '"$INSTDIR\Deinstallieren.exe"'
  WriteRegStr HKCU "${DEINSTALLATION}" "QuietUninstallString" '"$INSTDIR\Deinstallieren.exe" /S'
  WriteRegDWORD HKCU "${DEINSTALLATION}" "NoModify" 1
  WriteRegDWORD HKCU "${DEINSTALLATION}" "NoRepair" 1
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  WriteRegDWORD HKCU "${DEINSTALLATION}" "EstimatedSize" $0
SectionEnd

Section "$(DESKTOP)" desktopsymbol
  SetOutPath "$INSTDIR"
  !insertmacro VERKNUEPFE "$DESKTOP\Clipsel.lnk"
SectionEnd

Section /o "$(MITSTART)"
  WriteRegStr HKCU "${AUTOSTART}" "Clipsel" '${STARTZEILE}'
  DeleteRegValue HKCU "${FREIGABE}" "Clipsel" ; war er im Task-Manager abgeschaltet, gilt jetzt die neue Wahl
SectionEnd

; Das Setup selbst liefe auch auf 32-Bit-Windows, das mitgelieferte Python (x64) nicht. ARM führt x64 erst ab Windows 11 aus.
Function pruefeWindows
  StrCpy $0 1
  ${IfNot} ${RunningX64}
  ${OrIfNot} ${AtLeastWin10}
    StrCpy $0 0
  ${ElseIf} ${IsNativeARM64}
  ${AndIfNot} ${AtLeastBuild} 22000
    StrCpy $0 0
  ${EndIf}
  ${If} $0 = 0
    MessageBox MB_OK|MB_ICONSTOP "$(ZU_ALT)" /SD IDOK
    SetErrorLevel 2
    Quit
  ${EndIf}
FunctionEnd

Function .onInit
  Call pruefeWindows
  ReadRegStr $1 HKCU "${DEINSTALLATION}" "InstallLocation"
  ${If} $1 != ""
  ${AndIf} ${FileExists} "$1\Deinstallieren.exe" ; schon installiert, auch nach einem abgebrochenen Setup
    ${If} $INSTDIR == "$LOCALAPPDATA\Programs\Clipsel" ; ohne /D dorthin, wo es ist: Sonst bliebe die alte Fassung daneben liegen
      StrCpy $INSTDIR $1
    ${EndIf}
    ${IfNot} ${FileExists} "$DESKTOP\Clipsel.lnk" ; abgewählt oder gelöscht: Es kommt nicht bei jeder neuen Fassung wieder
      !insertmacro UnselectSection ${desktopsymbol}
    ${EndIf}
  ${EndIf}
  ; Beim Installieren und Entfernen verschwinden Unterordner wie „python“. Ein mit /D gewählter Ordner, in dem schon etwas anderes liegt,
  ; bekommt deshalb einen eigenen Unterordner.
  ${If} $INSTDIR != "$LOCALAPPDATA\Programs\Clipsel"
  ${AndIf} $INSTDIR != $1
  ${AndIfNot} ${FileExists} "$INSTDIR\programm\clipping\*.*"
    ${DirState} "$INSTDIR" $0
    ${If} $0 = 1
      StrCpy $INSTDIR "$INSTDIR\Clipsel"
    ${EndIf}
  ${EndIf}
FunctionEnd

Section "Uninstall"
  Call un.beendeClipsel
  ; Clips und Einstellungen bleiben liegen
  SetOutPath "$TEMP"
  ${If} ${FileExists} "$INSTDIR\programm\clipping\*.*" ; sonst hat jemand Deinstallieren.exe verschoben, und „python“ oder „LIES-MICH.txt“ daneben gehören ihm
    Call un.loescheTeile
    Delete "$INSTDIR\LIES-MICH.txt"
    Delete "$INSTDIR\Clipsel starten.cmd"
    Delete "$INSTDIR\Selbsttest.cmd"
    Delete "$INSTDIR\Selbsttest-Bericht.txt"
  ${EndIf}
  Delete "$INSTDIR\Deinstallieren.exe"
  RMDir "$INSTDIR"
  Delete "$SMPROGRAMS\Clipsel.lnk"
  Delete "$SMPROGRAMS\Clipsel Selbsttest.lnk"
  Delete "$DESKTOP\Clipsel.lnk"
  ReadRegStr $0 HKCU "${AUTOSTART}" "Clipsel"
  ${WordFind} '$0' '"' "+1" $0
  ${IfNot} ${FileExists} "$0" ; sonst startet Windows damit eine andere Fassung, etwa aus der ZIP-Datei
    DeleteRegValue HKCU "${AUTOSTART}" "Clipsel"
    DeleteRegValue HKCU "${FREIGABE}" "Clipsel"
  ${EndIf}
  DeleteRegKey HKCU "${DEINSTALLATION}"
SectionEnd
