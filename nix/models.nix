# The speech models, pinned by Hugging Face commit and file hashes.
# Point JARGON_MODELS_DIR at this derivation; `jargon download` is not needed on NixOS.
{ lib, linkFarm, fetchurl }:

let
  models = {
    # Default engine: NVIDIA Parakeet TDT 0.6B v2, int8 (CC-BY-4.0).
    "parakeet-tdt-0.6b-v2" = {
      repo = "istupakov/parakeet-tdt-0.6b-v2-onnx";
      rev = "0bbb45a3365852604aef28b538a8f066f4ccaa85";
      files = {
        "config.json" = "666903c76b9798caf2c210afd4f6cd60b08a8dbf9800ec8d7a3bc0d2148ac466";
        "vocab.txt" = "ec182b70dd42113aff6c5372c75cac58c952443eb22322f57bbd7f53977d497d";
        "encoder-model.int8.onnx" = "3e0581fda6ab843888b51e56d7ee78b6d5bc3237ec113af1f732d1d5286aa155";
        "decoder_joint-model.int8.onnx" = "a449f49acd68979d418651dd2dcb737cc0f1bf0225e009e29ee326354edbf7d3";
      };
    };
    # engine = "whisper"
    "distil-small.en" = {
      repo = "Systran/faster-distil-whisper-small.en";
      rev = "ef77d90526ccd62cde3808ee70626a01e5cf83e4";
      files = {
        "config.json" = "b571ae8022a34c1df50876a65b5f813a5c22e5ee3b87bc0e4db5662dfc9c2c3d";
        "model.bin" = "1187de3982cdcf962a2fb8f797e429fb4651b875b18fe9ce50b58b52fc9072b7";
        "preprocessor_config.json" = "a6a76d28c93edb273669eb9e0b0636a2bddbb1272c3261e47b7ca6dfdbac1b8d";
        "tokenizer.json" = "c9c77688528c0509abbd41873edab16384b8f041531b1d3092ab4d1d83a02a50";
        "vocabulary.json" = "4dadfee7c4a871665f65c06037f5f5ec893fb2d7f5eb4cf11063618e31dbe11a";
      };
    };
  };

  entries =
    dir:
    { repo, rev, files }:
    lib.mapAttrsToList (name: sha256: {
      name = "${dir}/${name}";
      path = fetchurl {
        url = "https://huggingface.co/${repo}/resolve/${rev}/${name}";
        inherit sha256;
      };
    }) files;
in
linkFarm "jargon-models" (lib.concatLists (lib.mapAttrsToList entries models))
