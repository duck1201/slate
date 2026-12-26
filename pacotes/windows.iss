; O instalador do Windows (Inno Setup 6): só para a pessoa que instala, sem pedir administrador.
;   iscc /DVersion=1.0.1 /DProgram=caminho\slate.exe pacotes\windows.iss
[Setup]
AppId={{6E0B8C1D-54B1-4B0C-9B57-2B1E6B0F7A41}
AppName=Slate
AppVersion={#Version}
AppPublisher=Duck
AppPublisherURL=https://github.com/duck1201/slate
DefaultDirName={localappdata}\Programs\Slate
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
ChangesEnvironment=yes
LicenseFile=..\LICENSE
OutputDir=..
OutputBaseFilename=slate-windows-x86_64-experimental-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Files]
Source: "{#Program}"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"
Source: "..\fontes\OFL.txt"; DestDir: "{app}"; DestName: "LICENSE-DM-Sans.txt"

[Icons]
Name: "{userprograms}\Slate"; Filename: "{app}\slate.exe"; Parameters: "open"; Flags: runminimized

[Run]
; ensina o Claude Code a usar o Slate
Filename: "{app}\slate.exe"; Parameters: "install"; Flags: runhidden

[Code]
const Key = 'Environment';

{ O PATH da pessoa sem a nossa pasta. }
function Others(Path: string): string;
begin
  Result := ';' + Path + ';';
  StringChangeEx(Result, ';' + ExpandConstant('{app}') + ';', ';', True);
  while (Result <> '') and (Result[1] = ';') do Delete(Result, 1, 1);
  while (Result <> '') and (Result[Length(Result)] = ';') do Delete(Result, Length(Result), 1);
end;

procedure SetPath(Ours: Boolean);
var Path: string;
begin
  if not RegQueryStringValue(HKCU, Key, 'Path', Path) then Path := '';
  Path := Others(Path);
  if Ours then begin
    if Path <> '' then Path := Path + ';';
    Path := Path + ExpandConstant('{app}');
  end;
  RegWriteExpandStringValue(HKCU, Key, 'Path', Path);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then SetPath(True);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then SetPath(False);
end;
