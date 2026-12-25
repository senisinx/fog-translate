; Inno Setup script for Fog Translate (built in CI, .github/workflows/build.yml):
;     ISCC.exe /DAppVersion=<version> installer\fogtranslate.iss
; Per-user install without admin rights (%LOCALAPPDATA%\Programs\Fog Translate); settings and keys stay in
; %LOCALAPPDATA%\FogTranslate and are kept when uninstalling. Unsigned.
#ifndef AppVersion
  #define AppVersion "0.0"
#endif

[Setup]
AppId={{6B0C3E2A-5D0B-4C61-9E9A-2F7A6B1D4E77}
AppName=Fog Translate
AppVersion={#AppVersion}
AppPublisher=senisinx
AppPublisherURL=https://github.com/senisinx/fog-translate
DefaultDirName={localappdata}\Programs\Fog Translate
DefaultGroupName=Fog Translate
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=FogTranslate-Setup-{#AppVersion}
SetupIconFile=..\build\fogtranslate\fogtranslate.ico
UninstallDisplayIcon={app}\FogTranslate.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
VersionInfoVersion={#AppVersion}
VersionInfoCompany=senisinx
VersionInfoDescription=Fog Translate Setup
VersionInfoProductName=Fog Translate
VersionInfoProductTextVersion={#AppVersion}
VersionInfoCopyright=Copyright (c) 2026 senisinx
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

; the terms of use come in the language chosen at the start (UTF-8 with BOM; en/de are the two halves of LICENSE,
; the others translations that name the English text as the one that applies)
[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"; LicenseFile: "terms\terms_en.txt"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"; LicenseFile: "terms\terms_de.txt"
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"; LicenseFile: "terms\terms_it.txt"
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"; LicenseFile: "terms\terms_ru.txt"
Name: "zh"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"; LicenseFile: "terms\terms_zh.txt"
Name: "ja"; MessagesFile: "compiler:Languages\Japanese.isl"; LicenseFile: "terms\terms_ja.txt"
Name: "ko"; MessagesFile: "compiler:Languages\Korean.isl"; LicenseFile: "terms\terms_ko.txt"

[CustomMessages]
en.FileInUse=Another program is using a file of Fog Translate: %1. Nothing was changed. Please close the other program or restart Windows, then run the setup again.
de.FileInUse=Ein anderes Programm benutzt gerade eine Datei von Fog Translate: %1. Es wurde nichts verändert. Bitte das andere Programm schliessen oder Windows neu starten und das Setup erneut ausführen.
it.FileInUse=Un altro programma sta usando un file di Fog Translate: %1. Non è stato modificato nulla. Chiudi l'altro programma o riavvia Windows, poi esegui di nuovo il setup.
ru.FileInUse=Другая программа использует файл Fog Translate: %1. Ничего не изменено. Закройте другую программу или перезагрузите Windows и запустите установку ещё раз.
zh.FileInUse=另一个程序正在使用 Fog Translate 的文件：%1。未作任何更改。请关闭该程序或重新启动 Windows，然后重新运行安装程序。
ja.FileInUse=別のプログラムが Fog Translate のファイルを使用しています：%1。何も変更されていません。そのプログラムを閉じるか Windows を再起動してから、セットアップをもう一度実行してください。
ko.FileInUse=다른 프로그램이 Fog Translate 파일을 사용하고 있습니다: %1. 변경된 내용은 없습니다. 해당 프로그램을 닫거나 Windows를 다시 시작한 뒤 설치 프로그램을 다시 실행하세요.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\FogTranslate\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\Fog Translate"; Filename: "{app}\FogTranslate.exe"
Name: "{userdesktop}\Fog Translate"; Filename: "{app}\FogTranslate.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\FogTranslate.exe"; Description: "{cm:LaunchProgram,Fog Translate}"; Flags: nowait postinstall skipifsilent
; an update from the program (/update=1, fogtranslate/relupdate.py install_args) runs silently: start it again
Filename: "{app}\FogTranslate.exe"; Flags: nowait; Check: IsUpdate

[Code]
const
  MutexName = 'Local\FogTranslate.Running';   { fogtranslate/relupdate.py MUTEX_NAME }
  UpdateWaitMs = 60000;
  LockWaitMs = 10000;
  WriteAndDelete = $40010000;   { GENERIC_WRITE or DELETE }
  ShareAll = 7;
  OpenExisting = 3;
  SharingViolation = 32;

var
  Installed: Boolean;

function WinCreateFile(lpFileName: String; dwDesiredAccess, dwShareMode: DWORD; lpSecurityAttributes: INT_PTR;
  dwCreationDisposition, dwFlagsAndAttributes: DWORD; hTemplateFile: INT_PTR): INT_PTR;
  external 'CreateFileW@kernel32.dll stdcall';
function WinCloseHandle(hObject: INT_PTR): BOOL;
  external 'CloseHandle@kernel32.dll stdcall';

{ Somebody has File open in a way that keeps the setup from replacing it. Opened as replacing needs it, shared with
  everybody and closed again at once: nothing is written. Any other problem is left to the copying itself. }
function InUse(File: String): Boolean;
var
  Handle: INT_PTR;
begin
  Handle := WinCreateFile(File, WriteAndDelete, ShareAll, 0, OpenExisting, 0, 0);
  if Handle = -1 then
    Result := DLLGetLastError = SharingViolation
  else
  begin
    Result := False;
    WinCloseHandle(Handle);
  end;
end;

{ '' or the first file in use below Dir; links are not followed }
function FirstInUse(Dir: String): String;
var
  Rec: TFindRec;
  Path: String;
begin
  Result := '';
  if not FindFirst(AddBackslash(Dir) + '*', Rec) then
    Exit;
  try
    repeat
      Path := AddBackslash(Dir) + Rec.Name;
      if (Rec.Attributes and FILE_ATTRIBUTE_DIRECTORY) = 0 then
      begin
        if InUse(Path) then
          Result := Path;
      end
      else if (Rec.Name <> '.') and (Rec.Name <> '..') and
              ((Rec.Attributes and FILE_ATTRIBUTE_REPARSE_POINT) = 0) then
        Result := FirstInUse(Path);
    until (Result <> '') or (not FindNext(Rec));
  finally
    FindClose(Rec);
  end;
end;

{ Before the first file is replaced (0.16, as in Fog Scout): Inno Setup does not bring a replaced file back, an update
  broken off at a file in use left the new FogTranslate.exe with the libraries of before. Often a file is in use for a
  moment only (virus scanner): asked again for LockWaitMs. A silent setup ends with code 7. While the program itself
  runs (installation by hand) CloseApplications asks to close it. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Waited: Integer;
  Exe, Path: String;
begin
  Result := '';
  if CheckForMutexes(MutexName) then
    Exit;
  Exe := ExpandConstant('{app}\FogTranslate.exe');
  Waited := 0;
  while True do
  begin
    Path := '';
    if FileExists(Exe) and InUse(Exe) then
      Path := Exe
    else
      Path := FirstInUse(ExpandConstant('{app}\_internal'));
    if Path = '' then
      Exit;
    if Waited >= LockWaitMs then
      Break;
    Sleep(500);
    Waited := Waited + 500;
  end;
  Log('file in use, nothing changed: ' + Path);
  Result := FmtMessage(CustomMessage('FileInUse'), [Path]);
end;

function IsUpdate: Boolean;
begin
  Result := ExpandConstant('{param:update|0}') = '1';
end;

{ An update from the program: the program ends right after starting this setup - wait for it (at most a minute).
  An installation by hand is left to CloseApplications above. }
function InitializeSetup(): Boolean;
var
  Waited: Integer;
begin
  Installed := False;
  Result := True;
  if not IsUpdate then
    Exit;
  Waited := 0;
  while CheckForMutexes(MutexName) do
  begin
    if Waited >= UpdateWaitMs then
    begin
      Result := False;
      Exit;
    end;
    Sleep(250);
    Waited := Waited + 250;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    Installed := True;
end;

{ An update that did not finish starts the program that is still there again }
procedure DeinitializeSetup();
var
  Code: Integer;
  Dir: String;
begin
  if IsUpdate and (not Installed) then
  begin
    if not RegQueryStringValue(HKCU, 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{6B0C3E2A-5D0B-4C61-9E9A-2F7A6B1D4E77}_is1',
                               'Inno Setup: App Path', Dir) then
      Dir := ExpandConstant('{localappdata}\Programs\Fog Translate');
    if FileExists(Dir + '\FogTranslate.exe') then
      Exec(Dir + '\FogTranslate.exe', '', Dir, SW_SHOWNORMAL, ewNoWait, Code);
  end;
end;
