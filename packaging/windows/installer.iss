; PaperSplitter Windows 安装脚本（Inno Setup 6）
; 编译： iscc packaging\windows\installer.iss
; 前置： dist\PaperSplitter\ 已由 PyInstaller 产出；
;        packaging\windows\vendor\libreoffice\ 放好 LibreOffice Portable（含 program\soffice.exe）

#define AppName "PaperSplitter"
#define AppVersion "1.2.0"
#define AppExe "PaperSplitter.exe"
#ifndef AppDist
  #define AppDist "..\..\backend\dist\PaperSplitter"
#endif
#ifndef LibreOfficeDir
  #define LibreOfficeDir "vendor\libreoffice"
#endif
#ifndef NoticesDir
  #define NoticesDir "..\..\backend\build\release-notices"
#endif
#ifndef VCRuntimeDir
  #error VCRuntimeDir is required
#endif

[Setup]
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=PaperSplitter
DefaultDirName={autopf}\{#AppName}
DefaultGroupName={#AppName}
PrivilegesRequired=admin
PrivilegesRequiredOverridesAllowed=commandline
ArchitecturesAllowed=x64compatible
AllowNoIcons=yes
CloseApplications=yes
OutputDir=Output
OutputBaseFilename={#AppName}-Setup-v{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
; 安装器自身的图标 + 「添加/删除程序」里显示的图标
SetupIconFile=app.ico
UninstallDisplayIcon={app}\{#AppExe}

[Languages]
Name: "chs"; MessagesFile: "compiler:Languages\ChineseSimplified.isl"

[Files]
; 主程序（PyInstaller one-folder）
Source: "{#AppDist}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs
; 捆绑 LibreOffice —— 落到 {app}\libreoffice，与 launcher 的 PAPER_SPLITTER_SOFFICE 一致
Source: "{#LibreOfficeDir}\*"; DestDir: "{app}\libreoffice"; Flags: recursesubdirs createallsubdirs
; LibreOffice 是独立进程，从自身目录加载 C++ 运行库。冻结程序的副本位于 _internal。
Source: "{#VCRuntimeDir}\*.dll"; DestDir: "{app}\libreoffice\program"; Flags: ignoreversion
Source: "..\..\backend\tests\fixtures\papers\sample.docx"; DestDir: "{app}\examples"; Flags: ignoreversion
; 原版上游声明留在 LibreOffice 树；构建依赖的声明由 collect_notices.py 收集。
Source: "..\..\LICENSE"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\backend\paper_splitter\services\mtef_to_mathml\LICENSE_jure.md"; DestDir: "{app}\licenses"; Flags: ignoreversion
Source: "licenses\*"; DestDir: "{app}\licenses"; Flags: ignoreversion recursesubdirs
Source: "{#NoticesDir}\inventory.json"; DestDir: "{app}\licenses"; Flags: ignoreversion
Source: "{#NoticesDir}\*"; Excludes: "inventory.json"; DestDir: "{app}\licenses"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; GroupDescription: "附加图标:"

[Run]
Filename: "{app}\{#AppExe}"; Description: "立即启动 {#AppName}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; 卸载时若用户勾选删数据，由 [Code] 处理；默认不删 ~/.paper_splitter

[Code]
var
  DeleteDataCheckBox: TNewCheckBox;

procedure InitializeUninstallProgressForm();
begin
  // 复选框对齐进度条：同一 Parent、同 Left/Width，放到进度条下方一段间距处，
  // 避免用固定 Top=16 顶在窗口最上方与自带的「正在卸载…」状态文字、进度条重叠。
  DeleteDataCheckBox := TNewCheckBox.Create(UninstallProgressForm);
  DeleteDataCheckBox.Parent := UninstallProgressForm.ProgressBar.Parent;
  DeleteDataCheckBox.Left := UninstallProgressForm.ProgressBar.Left;
  DeleteDataCheckBox.Top := UninstallProgressForm.ProgressBar.Top
                            + UninstallProgressForm.ProgressBar.Height + ScaleY(20);
  DeleteDataCheckBox.Width := UninstallProgressForm.ProgressBar.Width;
  DeleteDataCheckBox.Caption := '同时删除我的数据（试卷、数据库）—— 谨慎勾选';
  DeleteDataCheckBox.Checked := False;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  DataDir: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    if DeleteDataCheckBox.Checked then
    begin
      // {userprofile} 不是 Inno 合法常量；从环境变量取用户目录，
      // 与后端 Path.home()/.paper_splitter 对齐。
      DataDir := AddBackslash(GetEnv('USERPROFILE')) + '.paper_splitter';
      if (GetEnv('USERPROFILE') <> '') and DirExists(DataDir) then
        DelTree(DataDir, True, True, True);
    end;
  end;
end;
