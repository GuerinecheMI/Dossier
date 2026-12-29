; The Windows installer. Build it with: python tools/build_installer.py

[Setup]
; Never change this: it's how Windows knows that a newer installer is an update.
AppId={{6E1B0C53-7B0E-4B0B-9C55-3D0C8B1F4A27}
AppName=Dossier
AppVersion={#Version}
AppVerName=Dossier {#Version}
VersionInfoVersion={#Number}
AppPublisher=The Dossier project
AppPublisherURL=https://github.com/GuerinecheMI/Dossier
AppSupportURL=https://github.com/GuerinecheMI/Dossier/issues
DefaultDirName={localappdata}\Programs\Dossier
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
DisableProgramGroupPage=yes
DisableDirPage=yes
DisableReadyPage=yes
WizardStyle=modern
SetupIconFile={#Folder}\static\dossier.ico
UninstallDisplayIcon={app}\static\dossier.ico
UninstallDisplayName=Dossier
Compression=lzma2
SolidCompression=yes
OutputDir={#Out}
OutputBaseFilename=Dossier-Setup

[Tasks]
Name: desktop; Description: "Add an icon to the desktop"
Name: startup; Description: "Start with Windows, to look for new jobs in the background"

[InstallDelete]
; Files that a newer version no longer has, and links that were unticked this time.
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\static"
Type: filesandordirs; Name: "{app}\extension"
Type: filesandordirs; Name: "{app}\python"
Type: files; Name: "{userdesktop}\Dossier.lnk"
Type: files; Name: "{userstartup}\Dossier.lnk"

[Files]
Source: "{#Folder}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{userprograms}\Dossier"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\dossier.py"""; WorkingDir: "{app}"; IconFilename: "{app}\static\dossier.ico"
Name: "{userdesktop}\Dossier"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\dossier.py"""; WorkingDir: "{app}"; IconFilename: "{app}\static\dossier.ico"; Tasks: desktop
Name: "{userstartup}\Dossier"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\dossier.py"" --no-browser"; WorkingDir: "{app}"; IconFilename: "{app}\static\dossier.ico"; Tasks: startup

[Run]
; --replace also stops an older copy that was started from its own folder.
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\dossier.py"" --replace"; WorkingDir: "{app}"; Description: "Open Dossier"; Flags: postinstall nowait skipifsilent

[UninstallDelete]
; What Python wrote beside the program's files.
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\python"
Type: dirifempty; Name: "{app}"

[Code]
function StopDossier: Boolean;
var
  Code: Integer;
begin
  Result := True;
  if FileExists(ExpandConstant('{app}\python\python.exe')) and FileExists(ExpandConstant('{app}\dossier.py')) then
    Result := Exec(ExpandConstant('{app}\python\python.exe'), '"' + ExpandConstant('{app}\dossier.py') + '" --stop', ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if not StopDossier then
    Result := 'Dossier is still running. Open it, press Stop Dossier in Settings, and try again.';
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Data: String;
begin
  if Step = usUninstall then
    StopDossier;
  Data := ExpandConstant('{localappdata}\Dossier');
  if (Step = usPostUninstall) and DirExists(Data) and not UninstallSilent then
    if MsgBox('Delete your profile, jobs and applications too?' + #13#10#13#10 + 'Press No to keep them for the next time you install Dossier.', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
      DelTree(Data, True, True, True);
end;
