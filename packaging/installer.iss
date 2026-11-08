; SiriusX Prism — per-user Windows installer (Inno Setup 6).
; Build: ISCC.exe /DAppVersion=1.0.0 packaging\installer.iss   (after PyInstaller)
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define AppName "SiriusX Prism"
#define AppExe "SiriusXPrism.exe"

[Setup]
AppId={{6F1E3C52-9A7B-4D7E-8C21-5B0F2E9A4D13}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=SiriusXAI
AppPublisherURL=https://siriusxai.com/prism
AppSupportURL=https://siriusxai.com/prism
AppUpdatesURL=https://siriusxai.com/prism
DefaultDirName={localappdata}\Programs\SiriusX Prism
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
AppMutex=Local\SiriusXPrismSingleInstance
CloseApplications=yes
LicenseFile=..\LICENSE.txt
OutputDir=..\dist\installer
OutputBaseFilename=SiriusX-Prism-{#AppVersion}-Windows-x64-Setup
SetupIconFile=assets\SiriusXPrism.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
VersionInfoVersion={#AppVersion}
VersionInfoCompany=SiriusXAI
VersionInfoProductName={#AppName}

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "..\dist\SiriusXPrism\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "..\build\MicrosoftEdgeWebview2Setup.exe"; DestDir: "{tmp}"; Flags: deleteafterinstall; Check: NeedsWebView2

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{tmp}\MicrosoftEdgeWebview2Setup.exe"; Parameters: "/silent /install"; StatusMsg: "Installing Microsoft Edge WebView2 Runtime…"; Check: NeedsWebView2; Flags: waituntilterminated
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[Code]
const
  WebView2Key = 'SOFTWARE\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  WebView2Key32 = 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

function HasVersion(Root: Integer; Key: String): Boolean;
var
  Value: String;
begin
  Result := RegQueryStringValue(Root, Key, 'pv', Value) and (Value <> '') and (Value <> '0.0.0.0');
end;

function NeedsWebView2(): Boolean;
begin
  Result := not (HasVersion(HKLM, WebView2Key32) or HasVersion(HKLM, WebView2Key) or HasVersion(HKCU, WebView2Key));
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and not UninstallSilent then
    MsgBox('SiriusX Prism was removed. Your history and settings are kept in ' +
      ExpandConstant('{localappdata}') + '\SiriusX Prism, and any remembered API keys stay in ' +
      'Windows Credential Manager under "SiriusX Prism". Delete them there if you no longer need them.',
      mbInformation, MB_OK);
end;
