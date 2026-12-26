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
; uma sessão em "slate wait" não tem janela para fechar com educação, e seguraria o arquivo
CloseApplications=force
LicenseFile=..\LICENSE
OutputDir=..
OutputBaseFilename=slate-windows-x86_64-experimental-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
SetupIconFile=..\icones\slate.ico
UninstallDisplayIcon={app}\slate.exe
WizardImageFile=instalador-1x.bmp,instalador-2x.bmp
WizardSmallImageFile=instalador-canto-1x.bmp,instalador-canto-2x.bmp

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

[UninstallRun]
; aberto, ou esperando pedidos numa sessão, ele não deixaria apagar o próprio arquivo
Filename: "{sys}\taskkill.exe"; Parameters: "/F /T /IM slate.exe"; Flags: runhidden; RunOnceId: "Close"

[Code]
const
  Key = 'Environment';
  LINK = $400;

function GetFileAttributes(Name: string): DWORD; external 'GetFileAttributesW@kernel32.dll stdcall';

{ Sem o programa, a skill mandaria o Claude Code usar um comando que não existe. Se a pasta é um atalho, é de quem mexe
  no Slate, e fica como está. }
procedure ForgetSkill;
var Folder: string;
begin
  Folder := ExpandConstant('{%USERPROFILE}\.claude\skills\slate');
  if DirExists(Folder) and ((GetFileAttributes(Folder) and LINK) = 0) then begin
    DeleteFile(Folder + '\SKILL.md');
    DeleteFile(Folder + '\advanced.md');
    RemoveDir(Folder);
  end;
end;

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
  if CurUninstallStep = usPostUninstall then begin
    SetPath(False);
    ForgetSkill;
  end;
end;
