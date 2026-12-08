# The default speech model, pinned by Hugging Face commit and file hashes.
# Point JARGON_MODELS_DIR at this derivation; `jargon download` is not needed on NixOS.
{ linkFarm, fetchurl }:

let
  repo = "Systran/faster-distil-whisper-small.en";
  rev = "ef77d90526ccd62cde3808ee70626a01e5cf83e4";
  files = {
    "config.json" = "b571ae8022a34c1df50876a65b5f813a5c22e5ee3b87bc0e4db5662dfc9c2c3d";
    "model.bin" = "1187de3982cdcf962a2fb8f797e429fb4651b875b18fe9ce50b58b52fc9072b7";
    "preprocessor_config.json" = "a6a76d28c93edb273669eb9e0b0636a2bddbb1272c3261e47b7ca6dfdbac1b8d";
    "tokenizer.json" = "c9c77688528c0509abbd41873edab16384b8f041531b1d3092ab4d1d83a02a50";
    "vocabulary.json" = "4dadfee7c4a871665f65c06037f5f5ec893fb2d7f5eb4cf11063618e31dbe11a";
  };
in
linkFarm "jargon-models" (
  builtins.attrValues (
    builtins.mapAttrs (name: sha256: {
      name = "distil-small.en/${name}";
      path = fetchurl {
        url = "https://huggingface.co/${repo}/resolve/${rev}/${name}";
        inherit sha256;
      };
    }) files
  )
)
