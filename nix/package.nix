{
  lib,
  python3Packages,
  wl-clipboard,
  ydotool,
}:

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

  dependencies = with python3Packages; [
    dbus-fast
    huggingface-hub
    numpy
    onnx-asr
    onnxruntime
    pillow
    sounddevice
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
    description = "Offline voice dictation powered by the open-weight Parakeet model";
    license = lib.licenses.gpl3Plus;
    mainProgram = "jargon";
    platforms = lib.platforms.linux;
  };
}
