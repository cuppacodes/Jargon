{
  lib,
  python3Packages,
  wl-clipboard,
  ydotool,
}:

let
  # faster-whisper needs onnxruntime only for Silero VAD, which Jargon doesn't use.
  faster-whisper = python3Packages.faster-whisper.overridePythonAttrs (old: {
    dependencies = lib.filter (dep: (dep.pname or "") != "onnxruntime") old.dependencies;
    pythonRemoveDeps = (old.pythonRemoveDeps or [ ]) ++ [ "onnxruntime" ];
    doCheck = false; # its test suite exercises the VAD
  });
in
python3Packages.buildPythonApplication {
  pname = "jargon";
  version = "0.1.0";
  pyproject = true;

  src = lib.fileset.toSource {
    root = ../.;
    fileset = lib.fileset.unions [
      ../pyproject.toml
      ../README.md
      ../LICENSE
      ../src
      ../tests
    ];
  };

  build-system = [ python3Packages.hatchling ];

  dependencies = [
    faster-whisper
    python3Packages.numpy
    python3Packages.sounddevice
  ];

  nativeCheckInputs = [ python3Packages.pytestCheckHook ];
  pythonImportsCheck = [ "jargon" ];

  # Clipboard and typing helpers, found at runtime via PATH.
  makeWrapperArgs = [
    "--prefix"
    "PATH"
    ":"
    (lib.makeBinPath [
      wl-clipboard
      ydotool
    ])
  ];

  meta = {
    description = "Offline voice dictation powered by open-weight Whisper models";
    license = lib.licenses.gpl3Plus;
    mainProgram = "jargon";
    platforms = lib.platforms.linux;
  };
}
