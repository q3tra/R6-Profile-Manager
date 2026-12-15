; Installateur Windows de R6 Profile Manager (Inno Setup 6). Lancer via : python tools/build_installer.py
; Valeurs fournies à la compilation : AppVersion, SourceDir (dossier construit par tools/build_exe.py), OutputDir.
;
; Installation par utilisateur, sans droits administrateur, dans %LOCALAPPDATA%\Programs.
; Les données (%LOCALAPPDATA%\R6ProfileManager) ne sont jamais écrites ni supprimées par l'installateur.

#define AppName "R6 Profile Manager"
#define ExeName "R6ProfileManager.exe"
#ifndef AppVersion
  #error AppVersion manquant (ISCC /DAppVersion=x.y.z)
#endif
#ifndef SourceDir
  #error SourceDir manquant (ISCC /DSourceDir=...\dist\R6ProfileManager)
#endif
#ifndef OutputDir
  #define OutputDir "."
#endif

[Setup]
AppId={{8F3C2A71-5B4E-4D2A-9C61-2E7B5A0D4F19}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=Projet personnel (outil non officiel)
AppComments=Gestionnaire local de presets. Outil non officiel, sans lien avec l'éditeur du jeu.
VersionInfoVersion={#AppVersion}
VersionInfoDescription={#AppName} — installation
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
UsedUserAreasWarning=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir={#OutputDir}
OutputBaseFilename=R6ProfileManager-{#AppVersion}-setup
SetupIconFile=app.ico
UninstallDisplayIcon={app}\{#ExeName}
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
InfoBeforeFile=installer_notice_fr.txt
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"

[Messages]
fr.UninstalledAll=%1 a été désinstallé.%n%nTes données (presets, sauvegardes, images, journal) sont conservées dans %LOCALAPPDATA%\R6ProfileManager. Supprime ce dossier toi-même si tu n'en as plus besoin.

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[InstallDelete]
; Mise à jour : les bibliothèques de la version précédente sont retirées avant copie (dossier du programme
; uniquement, jamais les données).
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#ExeName}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#ExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#ExeName}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
