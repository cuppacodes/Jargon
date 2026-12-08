# The speech model, pinned by Hugging Face commit and file hashes.
# Point JARGON_MODELS_DIR at this derivation; `jargon download` is not needed on NixOS.
{ lib, linkFarm, fetchurl }:

let
  models = {
    # NVIDIA Parakeet TDT 0.6B v2, int8 (CC-BY-4.0).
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
